import json
import textwrap
import re
from typing import Any

from openai import OpenAI

from app.core.config import get_settings
from app.core.faq_loader import FAQStore
from app.db.mysql_client import mysql_manager


class OpenAIService:
    def __init__(self, faq_store: FAQStore):
        settings = get_settings()
        self.client = OpenAI(api_key=settings.openai_api_key)
        self.model = settings.openai_model
        self.faq_store = faq_store

    @staticmethod
    def _usage_to_dict(response: Any) -> dict:
        usage = getattr(response, "usage", None)
        if not usage:
            return {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
        return {
            "prompt_tokens": int(getattr(usage, "prompt_tokens", 0) or 0),
            "completion_tokens": int(getattr(usage, "completion_tokens", 0) or 0),
            "total_tokens": int(getattr(usage, "total_tokens", 0) or 0),
        }

    @staticmethod
    def _safe_parse_json_object(text: str) -> dict:
        cleaned = (text or "").strip().replace("```json", "").replace("```", "").strip()
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return parsed
        return {}

    def _schema_context(self) -> str:
        schema_lines = mysql_manager.database_schema_text()
        return textwrap.dedent(
            f"""
            You are querying a MySQL database.
            Use ONLY these tables and columns/types:
            {schema_lines}

            FAQ examples are hints only, not constraints.
            You must answer any question that can be answered from these tables.
            """
        ).strip()

    def assess_schema_fit(self, question: str, recent_messages: list[str]) -> tuple[dict, dict]:
        history_text = "\n".join(recent_messages[-6:])
        prompt = f"""
Question:
{question}

Recent session context:
{history_text}

Decide whether the question can be answered from ONLY the provided tables and their available column types.
Return strict JSON with keys:
- can_answer: boolean
- reason: short reason
- referenced_columns: array of column names you would use

If unanswerable, clearly mention what information is missing.
""".strip()

        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are a schema validator. "
                        "Judge answerability only from the provided MySQL schema and column data types.\n\n"
                        f"{self._schema_context()}"
                    ),
                },
                {"role": "user", "content": prompt},
            ],
            temperature=0,
            response_format={"type": "json_object"},
        )
        parsed = self._safe_parse_json_object(response.choices[0].message.content or "{}")
        return {
            "can_answer": bool(parsed.get("can_answer", False)),
            "reason": str(parsed.get("reason", "")) or "No reason provided",
            "referenced_columns": parsed.get("referenced_columns", []),
        }, self._usage_to_dict(response)

    def classify_message_intent(self, question: str, recent_messages: list[str]) -> tuple[dict, dict]:
        history_text = "\n".join(recent_messages[-6:])
        prompt = f"""
Question:
{question}

Recent session context:
{history_text}

Classify user intent for a procurement chat assistant.
Return strict JSON with keys:
- intent: one of ["faq", "data", "general"]
- requires_query: boolean
- reason: short reason

Rules:
- "general" is for greetings, thanks, acknowledgements, introductions, or conversational messages that do not need DB retrieval.
- "faq" is for repeated/common procurement questions that still require checking current data.
- "data" is for analytic/filter/list/detail questions that require SQL query execution.
""".strip()

        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You classify user intent for routing in a procurement assistant. "
                        "Always return valid JSON only, with no markdown."
                    ),
                },
                {"role": "user", "content": prompt},
            ],
            temperature=0,
            response_format={"type": "json_object"},
        )
        parsed = self._safe_parse_json_object(response.choices[0].message.content or "{}")

        intent = str(parsed.get("intent", "general")).strip().lower()
        if intent not in {"faq", "data", "general"}:
            intent = "general"

        return {
            "intent": intent,
            "requires_query": bool(parsed.get("requires_query", intent in {"faq", "data"})),
            "reason": str(parsed.get("reason", "")).strip(),
        }, self._usage_to_dict(response)

    @staticmethod
    def verify_sql_alignment(question: str, sql_query: str) -> tuple[bool, str]:
        query = (sql_query or "").strip()
        if not query:
            return False, "SQL is empty"

        question_lower = (question or "").lower()
        query_lower = query.lower()

        status_filter_pattern = re.compile(r"released_status_name\s*=\s*'([^']+)'", re.IGNORECASE)
        status_filters = status_filter_pattern.findall(query)
        if status_filters:
            status_mentioned = "status" in question_lower or "released" in question_lower
            for status_value in status_filters:
                status_value_lower = status_value.strip().lower()
                if status_value_lower and status_value_lower not in question_lower and not status_mentioned:
                    return (
                        False,
                        (
                            "SQL adds a released_status_name filter that the user did not request. "
                            "Do not hard-code status values unless explicitly asked."
                        ),
                    )

        if "released_status_name" in query_lower and "approved" in query_lower and "approved" not in question_lower:
            return (
                False,
                "SQL hard-codes approved status, but the user did not request an approved-only filter.",
            )

        return True, "aligned"

    def _generate_sql_core(self, question: str, recent_messages: list[str], strict_constraints: str | None = None) -> tuple[str, dict]:
        examples = self.faq_store.top_matches(question, limit=5)
        examples_text = "\n".join(
            [f"Q: {ex.question}\nSQL: {ex.sql_query}" for ex in examples]
        )
        history_text = "\n".join(recent_messages[-6:])
        strict_text = strict_constraints.strip() if strict_constraints else ""

        system_prompt = (
            "You generate ONLY safe MySQL SELECT queries based on the provided schema. "
            "Use only columns and tables that exist in the schema. "
            "Never generate INSERT, UPDATE, DELETE, DROP, TRUNCATE, ALTER, CREATE. "
            "Never ask for external system details. Stay inside this database context. "
            "If unsure, still provide the best possible SELECT query. "
            "FAQ is reference only: never copy IDs or literals from FAQ unless they are in the user question.\n\n"
            f"{self._schema_context()}"
        )
        user_prompt = f"""
Question:
{question}

Recent session context:
{history_text}

FAQ examples:
{examples_text}

Output requirements:
- Return only SQL.
- Use LIMIT 500 unless aggregation naturally returns few rows.
- FAQ examples are guidance only; do not restrict output to FAQ scope.
- Never change user-provided IDs, numbers, names, or date ranges.
- Do not add restrictive status filters (for example released_status_name = 'Approved') unless the user explicitly asks for that status.
{f'- Additional strict constraint: {strict_text}' if strict_text else ''}
""".strip()

        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0,
        )
        sql_query = (response.choices[0].message.content or "").strip()
        sql_query = sql_query.replace("```sql", "").replace("```", "").strip()
        return sql_query, self._usage_to_dict(response)

    def generate_sql(self, question: str, recent_messages: list[str]) -> tuple[str, dict]:
        return self._generate_sql_core(question, recent_messages, strict_constraints=None)

    def generate_sql_strict(self, question: str, recent_messages: list[str], reason: str) -> tuple[str, dict]:
        return self._generate_sql_core(question, recent_messages, strict_constraints=reason)

    def repair_sql(
        self,
        question: str,
        recent_messages: list[str],
        attempted_sql: str,
        error_message: str,
    ) -> tuple[str, dict]:
        history_text = "\n".join(recent_messages[-6:])
        prompt = f"""
Question:
{question}

Recent session context:
{history_text}

Attempted SQL:
{attempted_sql}

Execution/validation error:
{error_message}

Repair instructions:
- Return ONLY corrected MySQL SQL.
- Must query valid valid tables only.
- Keep all user-provided IDs and filters from the question.
- Fix the error while preserving intent.
""".strip()

        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You repair broken SQL for MySQL. "
                        "Return a single safe SELECT query only.\n\n"
                        f"{self._schema_context()}"
                    ),
                },
                {"role": "user", "content": prompt},
            ],
            temperature=0,
        )
        sql_query = (response.choices[0].message.content or "").strip()
        sql_query = sql_query.replace("```sql", "").replace("```", "").strip()
        return sql_query, self._usage_to_dict(response)

    def generate_general_reply(self, question: str) -> tuple[str, dict]:
        settings = get_settings()
        assistant_name = settings.assistant_name.strip() or "ChainIQ Assistant"
        scope = settings.assistant_service_scope.strip() or "procurement and supply chain services"
        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {
                    "role": "system",
                    "content": (
                        f"You are {assistant_name}, a warm, human, professional assistant. "
                        f"You help users with {scope}. "
                        "For general conversation, reply naturally in 1-2 short sentences (max 40 words). "
                        "If users ask how you can help, clearly summarize the kinds of procurement/supply-chain questions you can answer. "
                        "Avoid robotic wording and avoid long lists unless the user asks for detail."
                    ),
                },
                {"role": "user", "content": question},
            ],
            temperature=0.3,
            max_completion_tokens=120,
        )
        answer = (response.choices[0].message.content or "").strip()
        return answer, self._usage_to_dict(response)

    def generate_data_answer(self, question: str, sql_query: str, rows: list[dict]) -> tuple[str, dict]:
        sample = rows[:100]
        result_json = json.dumps(sample, default=str, ensure_ascii=False)
        prompt = f"""
User question: {question}
Executed SQL: {sql_query}
Rows returned: {len(rows)}
Query result sample (JSON): {result_json}

Instructions:
- Answer only from the SQL result.
- If no rows, say no matching data was found.
- Keep answer concise, accurate, and user-friendly.
- Use natural conversational language for business users.
- Do not mention SQL, query execution, JSON, samples, or technical internals.
- Mention key values clearly (for example status, counts, dates).
- Avoid repetitive fixed openings.
- Do not begin responses with templates like "From the table, I can see" or "From the data, I can see".
- For tabular or multi-row outputs, render a clean Markdown table with one header row and one row per record.
- Always place each markdown table row on its own line (never inline all rows in one paragraph).
- Keep column names short and readable, and preserve exact values from the data.
- Do not use hashes, raw separators, or malformed table syntax.
- For long lists:
    - If user asks for all values/list all, include the full list recognized from rows.
    - Start with total count, then provide the complete values.
    - Do not include phrases like "and X more".
""".strip()

        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You answer strictly from database evidence and in a user-friendly business tone. "
                        "Never expose technical execution details. "
                        "When results are tabular, return valid markdown tables with proper line breaks and no malformed separators."
                    ),
                },
                {"role": "user", "content": prompt},
            ],
            temperature=0.2,
        )
        answer = (response.choices[0].message.content or "").strip()
        return answer, self._usage_to_dict(response)

    def generate_recovery_reply(self, question: str, failure_reason: str) -> tuple[str, dict]:
        settings = get_settings()
        scope = settings.assistant_service_scope.strip() or "procurement and supply chain services"
        prompt = f"""
User question: {question}
Internal failure reason: {failure_reason}

Write a short, professional recovery response for the user.
Requirements:
- Do not expose technical internals, stack traces, or SQL details.
- Keep it to 1-2 sentences.
- Clearly acknowledge you could not complete the request right now.
- Ask the user to rephrase with specific fields, filters, IDs, or dates.
- Keep tone calm and helpful.
""".strip()

        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are a professional assistant for "
                        f"{scope}. "
                        "Create natural recovery replies for failed data requests."
                    ),
                },
                {"role": "user", "content": prompt},
            ],
            temperature=0.3,
            max_completion_tokens=120,
        )
        answer = (response.choices[0].message.content or "").strip()
        return answer, self._usage_to_dict(response)

    def suggest_title(self, seed_text: str) -> tuple[str, dict]:
        prompt = f"Create a short meaningful session title (max 6 words) for: {seed_text}"
        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": "You create concise conversation titles."},
                {"role": "user", "content": prompt},
            ],
            temperature=0.2,
        )
        title = (response.choices[0].message.content or "").strip().strip('"')
        return title or "New ChainIQ Session", self._usage_to_dict(response)

    def faq_sql_fallback(self, question: str, threshold: float = 0.80) -> str | None:
        best, score = self.faq_store.best_match(question)
        if not best:
            return None
        if score >= threshold:
            return best.sql_query
        return None
