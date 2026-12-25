"""Public request and response models for the chat API."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.security.input_validation import AgentTurnRequest


class ChatRequest(AgentTurnRequest):
    """Chat input; a missing conversation_id starts a new conversation."""

    conversation_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=128,
        pattern=r"^[A-Za-z0-9_-]+$",
    )


class ConversationSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conversation_id: str
    title: str
    created_at: datetime
    updated_at: datetime


class ConversationListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conversations: list[ConversationSummary] = Field(default_factory=list)


class ConversationMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int
    role: Literal["user", "assistant"]
    content: str
    tools: list[dict] = Field(default_factory=list)


class ConversationTranscript(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conversation_id: str
    title: str
    messages: list[ConversationMessage] = Field(default_factory=list)


__all__ = [
    "ChatRequest",
    "ConversationListResponse",
    "ConversationMessage",
    "ConversationSummary",
    "ConversationTranscript",
]
