"""Pydantic v2 schemas for Phase 4 Ask AI conversations and messages."""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.discovery import DiscoveryShortlistItem


class ChatSendRequest(BaseModel):
    """Request payload to send a message in an existing or new Ask AI conversation."""

    conversation_id: uuid.UUID | None = None
    message: str = Field(min_length=1, max_length=2000)
    mode: Literal["discovery", "comparison"] = "discovery"
    comparison_session_id: uuid.UUID | None = None


class ChatMessageSchema(BaseModel):
    """Single message in an Ask AI conversation."""

    id: uuid.UUID
    role: Literal["user", "assistant"]
    content: str
    shortlist: list[DiscoveryShortlistItem] = Field(default_factory=list)
    created_at: datetime


class ChatConversationSummary(BaseModel):
    """Conversation metadata shown in the 3-thread history list."""

    id: uuid.UUID
    mode: Literal["discovery", "comparison"]
    title: str
    comparison_session_id: uuid.UUID | None = None
    context_label: str | None = None
    last_activity_at: datetime
    created_at: datetime


class ChatConversationDetail(ChatConversationSummary):
    """Full conversation with context snapshot and ordered messages."""

    context_snapshot: dict[str, Any] = Field(default_factory=dict)
    messages: list[ChatMessageSchema] = Field(default_factory=list)


class ChatSendResponse(BaseModel):
    """Response after sending a message to Ask AI."""

    conversation: ChatConversationDetail
    assistant_message: ChatMessageSchema
    evicted_conversation_ids: list[uuid.UUID] = Field(default_factory=list)

