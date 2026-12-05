"""Phase 4 Ask AI conversation endpoints with per-account ownership and 3-thread retention."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.auth import AuthenticatedUser, require_permissions
from app.core.permissions import Permission
from app.core.rate_limit import recommendation_limiter
from app.db.dependencies import get_db
from app.schemas.chat import (
    ChatConversationDetail,
    ChatConversationSummary,
    ChatSendRequest,
    ChatSendResponse,
)
from app.services.chat_service import ChatService

router = APIRouter(
    prefix="/chat",
    tags=["Ask AI"],
    dependencies=[Depends(recommendation_limiter)],
)


@router.get(
    "/conversations",
    response_model=list[ChatConversationSummary],
    status_code=status.HTTP_200_OK,
    summary="List up to 3 most recent Ask AI conversations",
)
def list_conversations(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[
        AuthenticatedUser, Depends(require_permissions(Permission.COMPARISON_READ))
    ],
) -> list[ChatConversationSummary]:
    return ChatService(db).list_conversations(current_user)


@router.get(
    "/conversations/{conversation_id}",
    response_model=ChatConversationDetail,
    status_code=status.HTTP_200_OK,
    summary="Get a single Ask AI conversation",
)
def get_conversation(
    conversation_id: uuid.UUID,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[
        AuthenticatedUser, Depends(require_permissions(Permission.COMPARISON_READ))
    ],
) -> ChatConversationDetail:
    return ChatService(db).get_conversation(conversation_id, current_user)


@router.post(
    "/messages",
    response_model=ChatSendResponse,
    status_code=status.HTTP_200_OK,
    summary="Send a message to Ask AI (discovery or comparison)",
)
async def send_chat_message(
    payload: ChatSendRequest,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[
        AuthenticatedUser, Depends(require_permissions(Permission.COMPARISON_READ))
    ],
) -> ChatSendResponse:
    return await ChatService(db).send_message(payload, current_user)


@router.delete(
    "/conversations/{conversation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an Ask AI conversation",
)
def delete_conversation(
    conversation_id: uuid.UUID,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[
        AuthenticatedUser, Depends(require_permissions(Permission.COMPARISON_READ))
    ],
) -> None:
    ChatService(db).delete_conversation(conversation_id, current_user)

