from datetime import datetime, timezone
import logging
import uuid
import re

from fastapi.concurrency import run_in_threadpool

from app.core.config import get_settings
from app.db.mysql_client import mysql_manager
from app.db.stores import message_store, session_store
from app.services.openai_service import OpenAIService


logger = logging.getLogger(__name__)


class ChatService:
    def __init__(self, openai_service: OpenAIService):
        self.openai_service = openai_service
        self.settings = get_settings()

    @staticmethod
    def _combine_usage(*usages: dict) -> dict:
        total = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
        for usage in usages:
            total["prompt_tokens"] += usage.get("prompt_tokens", 0)
            total["completion_tokens"] += usage.get("completion_tokens", 0)
            total["total_tokens"] += usage.get("total_tokens", 0)
        return total

    @staticmethod
    def _normalize_user_question(message: str) -> str:
        text = (message or "").strip()
        text = re.sub(r"^\s*\d+\s*[\)\]\.:\-]+\s*", "", text)
        return text.strip()

    @staticmethod
    def _clean_text_answer(answer: str) -> str:
        cleaned = (answer or "").strip()
        return cleaned

    @staticmethod
    def _compact_sql(sql_query: str | None) -> str | None:
        if not sql_query:
            return None
        return " ".join(sql_query.split())

    def _finalize_data_answer(self, user_message: str, rows: list[dict], llm_answer: str) -> str:
        return self._clean_text_answer(llm_answer)

    async def process_message(self, session_id: str | None, user_message: str) -> dict:
        normalized_message = self._normalize_user_question(user_message)
        effective_session_id = session_id.strip() if session_id and session_id.strip() else str(uuid.uuid4())
        session = await session_store.get(effective_session_id)
        if not session:
            session = await session_store.create("New ChainIQ Session", effective_session_id)
            logger.info("Session auto-created | session_id=%s", effective_session_id)

        logger.info("Chat received | session_id=%s | message=%s", effective_session_id, user_message)

        title_usage = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
        if not session.get("title_generated_by_ai", False):
            title, title_usage = await run_in_threadpool(self.openai_service.suggest_title, user_message)
            session = await session_store.set_ai_title(effective_session_id, title)
            logger.info("AI session title assigned | session_id=%s | title=%s", effective_session_id, session["title"])

        recent_messages = await message_store.recent_context(effective_session_id)
        intent_result, usage_intent = await run_in_threadpool(
            self.openai_service.classify_message_intent,
            normalized_message,
            recent_messages,
        )
        inferred_intent = str(intent_result.get("intent", "general")).lower()
        requires_query = bool(intent_result.get("requires_query", inferred_intent in {"data", "faq"}))

        if not requires_query:
            answer, usage_general = await run_in_threadpool(
                self.openai_service.generate_general_reply,
                normalized_message,
            )
            query_run = None
            query_result_count = 0
            category = "general"
            message_usage = self._combine_usage(usage_intent, usage_general)
            logger.info(
                "General response generated | session_id=%s | intent=%s | total_tokens=%s",
                effective_session_id,
                inferred_intent,
                message_usage["total_tokens"],
            )
        else:
            try:
                fit_result, usage_fit = await run_in_threadpool(
                    self.openai_service.assess_schema_fit,
                    normalized_message,
                    recent_messages,
                )

                sql_query, usage_sql = await run_in_threadpool(
                    self.openai_service.generate_sql,
                    normalized_message,
                    recent_messages,
                )

                final_query = None
                rows = None
                max_attempts = 3
                last_error = ""
                for attempt in range(max_attempts):
                    is_aligned, alignment_reason = self.openai_service.verify_sql_alignment(normalized_message, sql_query)
                    if not is_aligned:
                        sql_query_retry, usage_sql_retry = await run_in_threadpool(
                            self.openai_service.generate_sql_strict,
                            normalized_message,
                            recent_messages,
                            alignment_reason,
                        )
                        usage_sql = self._combine_usage(usage_sql, usage_sql_retry)
                        sql_query = sql_query_retry
                        last_error = alignment_reason
                        continue

                    try:
                        rows, final_query = await run_in_threadpool(
                            mysql_manager.execute_select,
                            sql_query,
                            self.settings.max_query_rows,
                        )
                        break
                    except Exception as exec_error:
                        last_error = str(exec_error)
                        sql_query_repair, usage_sql_repair = await run_in_threadpool(
                            self.openai_service.repair_sql,
                            normalized_message,
                            recent_messages,
                            sql_query,
                            last_error,
                        )
                        usage_sql = self._combine_usage(usage_sql, usage_sql_repair)
                        sql_query = sql_query_repair

                if rows is None or final_query is None:
                    raise ValueError(f"Could not execute valid SQL after retries: {last_error}")

                if not fit_result.get("can_answer", False):
                    logger.warning(
                        "Schema fit uncertain, but SQL succeeded | session_id=%s | reason=%s",
                        effective_session_id,
                        fit_result.get("reason", ""),
                    )

                logger.info(
                    "Data query executed | session_id=%s | sql=%s | rows=%s",
                    effective_session_id,
                    final_query,
                    len(rows),
                )
                answer, usage_answer = await run_in_threadpool(
                    self.openai_service.generate_data_answer,
                    normalized_message,
                    final_query,
                    rows,
                )
                answer = self._finalize_data_answer(normalized_message, rows, answer)
                query_run = self._compact_sql(final_query)
                query_result_count = len(rows)
                category = "data"
                message_usage = self._combine_usage(usage_intent, usage_fit, usage_sql, usage_answer)
                logger.info(
                    "Data answer generated | session_id=%s | intent=%s | total_tokens=%s",
                    effective_session_id,
                    inferred_intent,
                    message_usage["total_tokens"],
                )
            except Exception as exc:
                logger.warning(
                    "Data path failed | session_id=%s | reason=%s",
                    effective_session_id,
                    str(exc),
                )
                answer, usage_recovery = await run_in_threadpool(
                    self.openai_service.generate_recovery_reply,
                    normalized_message,
                    str(exc),
                )
                query_run = None
                query_result_count = 0
                category = "data"
                message_usage = self._combine_usage(usage_intent, usage_recovery)

        message_usage = self._combine_usage(title_usage, message_usage)

        interaction = await message_store.add_interaction(
            session_id=effective_session_id,
            user_message=user_message,
            assistant_answer=answer,
            category=category,
            query_run=query_run,
            query_result_count=query_result_count,
            token_usage=message_usage,
        )

        updated_session = await session_store.add_tokens(
            effective_session_id,
            message_usage["prompt_tokens"],
            message_usage["completion_tokens"],
            message_usage["total_tokens"],
        )

        logger.info(
            "Session token totals updated | session_id=%s | prompt=%s | completion=%s | total=%s",
            effective_session_id,
            updated_session["token_usage"]["prompt_tokens"],
            updated_session["token_usage"]["completion_tokens"],
            updated_session["token_usage"]["total_tokens"],
        )

        if category == "general":
            result_state = "general_response"
        elif query_result_count > 0:
            result_state = "data_found"
        else:
            result_state = "no_data"

        return {
            "status_code": 200,
            "success": True,
            "result_state": result_state,
            "session_id": effective_session_id,
            "session_title": updated_session["title"],
            "category": category,
            "query_run": query_run,
            "query_result_count": query_result_count,
            "answer": answer,
            "token_usage_message": message_usage,
            "token_usage_session_total": updated_session["token_usage"],
            "created_at": interaction.get("created_at", datetime.now(timezone.utc)),
        }


chat_service = None
