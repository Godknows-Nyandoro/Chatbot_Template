from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

class ChatRequest(BaseModel):
    session_id: str | None = None
    message: str = Field(min_length=1)


class TokenUsage(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


class ChatResponse(BaseModel):
    status_code: int = 200
    success: bool = True
    result_state: Literal["general_response", "data_found", "no_data"]
    session_id: str
    session_title: str
    category: Literal["general", "data"]
    query_run: str | None
    query_result_count: int
    answer: str
    token_usage_message: TokenUsage
    token_usage_session_total: TokenUsage
    created_at: datetime


class DeleteSessionResponse(BaseModel):
    session_id: str
    deleted: bool


class SessionListItem(BaseModel):
    session_id: str
    title: str
    created_at: datetime
    updated_at: datetime
    message_count: int = 0


class SessionMessageItem(BaseModel):
    user_message: str
    assistant_answer: str
    category: Literal["general", "data"]
    query_run: str | None
    query_result_count: int
    token_usage: TokenUsage
    created_at: datetime


class SessionMessagesResponse(BaseModel):
    session_id: str
    session_title: str
    total_messages: int
    messages: list[SessionMessageItem]
