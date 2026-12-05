"""Repository for per-account Ask AI conversations with 3-thread activity retention."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.db.base import utc_now
from app.models.chat import ChatConversation, ChatMessage


class ChatRepository:
    """Manages persistent Ask AI conversations and enforces the 3-thread cap per user."""

    MAX_CONVERSATIONS_PER_USER = 3

    @staticmethod
    def list_for_user(db: Session, user_id: uuid.UUID) -> list[ChatConversation]:
        stmt = (
            select(ChatConversation)
            .where(ChatConversation.user_id == user_id)
            .order_by(ChatConversation.last_activity_at.desc(), ChatConversation.created_at.desc())
            .limit(ChatRepository.MAX_CONVERSATIONS_PER_USER)
        )
        return list(db.execute(stmt).scalars().all())

    @staticmethod
    def get_by_id(db: Session, conversation_id: uuid.UUID) -> ChatConversation | None:
        stmt = (
            select(ChatConversation)
            .where(ChatConversation.id == conversation_id)
            .options(selectinload(ChatConversation.messages))
        )
        return db.execute(stmt).scalar_one_or_none()

    @classmethod
    def create_and_enforce_cap(
        cls,
        db: Session,
        *,
        user_id: uuid.UUID,
        mode: str,
        title: str,
        comparison_session_id: uuid.UUID | None = None,
        context_snapshot: dict[str, Any] | None = None,
        now: datetime | None = None,
    ) -> tuple[ChatConversation, list[uuid.UUID]]:
        ts = now or utc_now()
        conv = ChatConversation(
            user_id=user_id,
            mode=mode,
            comparison_session_id=comparison_session_id,
            title=title[:255],
            context_snapshot=context_snapshot or {},
            last_activity_at=ts,
        )
        db.add(conv)
        db.flush()

        # Enforce 3-conversation cap by least-recently active
        all_stmt = (
            select(ChatConversation)
            .where(ChatConversation.user_id == user_id)
            .order_by(ChatConversation.last_activity_at.desc(), ChatConversation.created_at.desc())
        )
        all_convs = list(db.execute(all_stmt).scalars().all())
        evicted_ids: list[uuid.UUID] = []
        for old_conv in all_convs[cls.MAX_CONVERSATIONS_PER_USER :]:
            evicted_ids.append(old_conv.id)
            db.delete(old_conv)
        db.flush()

        return conv, evicted_ids

    @staticmethod
    def add_message(
        db: Session,
        *,
        conversation: ChatConversation,
        role: str,
        content: str,
        metadata_json: dict[str, Any] | None = None,
        now: datetime | None = None,
    ) -> ChatMessage:
        ts = now or utc_now()
        msg = ChatMessage(
            conversation_id=conversation.id,
            role=role,
            content=content,
            metadata_json=metadata_json or {},
            created_at=ts,
        )
        db.add(msg)
        conversation.last_activity_at = ts
        db.flush()
        return msg

    @staticmethod
    def delete_conversation(db: Session, conversation: ChatConversation) -> None:
        db.delete(conversation)
        db.flush()

