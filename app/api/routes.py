from fastapi import APIRouter, HTTPException
import logging

from app.db.stores import message_store, session_store
from app.models.schemas import (
    ChatRequest,
    ChatResponse,
    DeleteSessionResponse,
    SessionListItem,
    SessionMessagesResponse,
    SessionMessageItem,
)
from app.services.chat_service import chat_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/ews-chainiq-procurement", tags=["ChainIQ"])


@router.delete("/session/delete/{session_id}", response_model=DeleteSessionResponse)
async def delete_session(session_id: str):
    deleted = await session_store.delete(session_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Session not found")
    logger.info("API delete session success | session_id=%s", session_id)
    return DeleteSessionResponse(session_id=session_id, deleted=True)


@router.get("/session/list", response_model=list[SessionListItem])
async def list_sessions():
    sessions = await session_store.list_sessions(limit=200)
    response: list[SessionListItem] = []
    for session in sessions:
        message_count = await message_store.count_messages(session["session_id"])
        response.append(
            SessionListItem(
                session_id=session["session_id"],
                title=session["title"],
                created_at=session["created_at"],
                updated_at=session["updated_at"],
                message_count=message_count,
            )
        )
    return response


@router.get("/session/{session_id}/messages", response_model=SessionMessagesResponse)
async def get_session_messages(session_id: str):
    session = await session_store.get(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    messages = await message_store.get_messages(session_id, limit=500)
    payload = [
        SessionMessageItem(
            user_message=message.get("user_message", ""),
            assistant_answer=message.get("assistant_answer", ""),
            category=message.get("category", "general"),
            query_run=message.get("query_run"),
            query_result_count=message.get("query_result_count", 0),
            token_usage=message.get("token_usage", {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}),
            created_at=message.get("created_at"),
        )
        for message in messages
    ]
    return SessionMessagesResponse(
        session_id=session_id,
        session_title=session["title"],
        total_messages=len(payload),
        messages=payload,
    )


@router.post("/chat/send", response_model=ChatResponse, status_code=200)
async def chat_send(payload: ChatRequest):
    try:
        result = await chat_service.process_message(payload.session_id, payload.message)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Chat processing failed: {exc}") from exc

    logger.info("API chat success | session_id=%s | category=%s", result["session_id"], result["category"])
    return ChatResponse(**result)


@router.get("/system/health")
async def ping():
    return {"status": "ok", "service": "ChainIQ"}
