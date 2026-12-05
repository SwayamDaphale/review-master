"""Phase 4 Ask AI chat service orchestrating discovery, ComparisonFacts Q&A, and 3-thread persistence."""

import json
import logging
import re
import uuid
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.api.v1.comparisons import _verify_session_ownership
from app.core.auth import AuthenticatedUser
from app.core.config import settings
from app.models.chat import ChatConversation, ChatMessage
from app.repositories.chat_repository import ChatRepository
from app.schemas.chat import (
    ChatConversationDetail,
    ChatConversationSummary,
    ChatMessageSchema,
    ChatSendRequest,
    ChatSendResponse,
)
from app.schemas.discovery import DiscoveryRequest, DiscoveryShortlistItem
from app.services.comparison_service import ComparisonService
from app.services.discovery_service import DiscoveryService
from app.services.llm.orchestrator import InferenceOrchestrator

logger = logging.getLogger("review_master.services.chat")

_REFRESH_SEARCH_RE = re.compile(
    r"\b(refresh|latest price|current price|new search|different options|other options|find me|search for)\b",
    re.IGNORECASE,
)


def _user_uuid_or_403(current_user: AuthenticatedUser) -> uuid.UUID:
    try:
        return uuid.UUID(current_user.id)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Authenticated account ID is not a valid user UUID.",
        ) from exc


class ChatService:
    """Shared Ask AI service for general discovery and comparison-attached Q&A."""

    def __init__(
        self,
        db: Session,
        discovery_service: DiscoveryService | None = None,
        orchestrator: InferenceOrchestrator | None = None,
    ):
        self.db = db
        self.comparison_service = ComparisonService(db)
        self.discovery_service = discovery_service or DiscoveryService()
        self.orchestrator = orchestrator or InferenceOrchestrator(
            fallback_enabled=settings.LLM_FALLBACK_ENABLED,
            max_retries=settings.LLM_MAX_RETRIES,
            timeout=settings.LLM_TIMEOUT_SECONDS,
        )

    def list_conversations(self, current_user: AuthenticatedUser) -> list[ChatConversationSummary]:
        user_uuid = _user_uuid_or_403(current_user)
        convs = ChatRepository.list_for_user(self.db, user_uuid)
        return [self._to_summary(c) for c in convs]

    def get_conversation(
        self, conversation_id: uuid.UUID, current_user: AuthenticatedUser
    ) -> ChatConversationDetail:
        conv = self._get_authorized_conversation(conversation_id, current_user)
        return self._to_detail(conv)

    def delete_conversation(
        self, conversation_id: uuid.UUID, current_user: AuthenticatedUser
    ) -> None:
        conv = self._get_authorized_conversation(conversation_id, current_user)
        ChatRepository.delete_conversation(self.db, conv)
        self.db.commit()

    def _get_authorized_conversation(
        self, conversation_id: uuid.UUID, current_user: AuthenticatedUser
    ) -> ChatConversation:
        user_uuid = _user_uuid_or_403(current_user)
        conv = ChatRepository.get_by_id(self.db, conversation_id)
        if not conv:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Conversation '{conversation_id}' not found.",
            )
        if conv.user_id != user_uuid:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Forbidden: Cannot access another user's conversation.",
            )
        return conv

    async def send_message(
        self,
        payload: ChatSendRequest,
        current_user: AuthenticatedUser,
    ) -> ChatSendResponse:
        user_uuid = _user_uuid_or_403(current_user)
        existing_conv: ChatConversation | None = None
        if payload.conversation_id is not None:
            existing_conv = self._get_authorized_conversation(payload.conversation_id, current_user)

        mode = existing_conv.mode if existing_conv else payload.mode
        comp_session_id = (
            existing_conv.comparison_session_id if existing_conv else payload.comparison_session_id
        )

        # Prevent silently attaching a comparison thread to a different comparison session
        if (
            existing_conv is not None
            and payload.comparison_session_id is not None
            and existing_conv.comparison_session_id != payload.comparison_session_id
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This conversation is attached to a different comparison session. Start a new chat for the current comparison.",
            )

        assistant_text: str
        shortlist: list[DiscoveryShortlistItem] = []
        context_snapshot: dict[str, Any] = dict(existing_conv.context_snapshot) if existing_conv else {}

        if mode == "comparison":
            if comp_session_id is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="comparison_session_id is required for comparison chat.",
                )
            session = self.comparison_service.get_session(comp_session_id)
            if not session:
                assistant_text = (
                    "The attached comparison session is no longer available. "
                    "Please return to Compare products or start a general shopping chat."
                )
            else:
                _verify_session_ownership(session, current_user)
                facts = self.comparison_service.get_comparison_facts(comp_session_id)
                expired_names = [
                    item.sku_label or item.product_name
                    for item in facts.items
                    if getattr(item, "is_expired", False)
                ]
                if expired_names:
                    assistant_text = (
                        f"The following captured product(s) have expired and need to be captured again on Amazon India: "
                        f"{', '.join(expired_names)}."
                    )
                else:
                    context_snapshot = {
                        "context_label": f"Comparing {len(facts.items)} products"
                        if facts.items
                        else "Comparison",
                        "variant_labels": [i.sku_label for i in facts.items],
                        "variant_ids": [str(i.variant_id) for i in facts.items],
                    }
                    assistant_text = await self._answer_comparison_question(
                        question=payload.message,
                        facts=facts,
                        history=existing_conv.messages if existing_conv else [],
                    )
        else:
            # Discovery mode
            existing_candidates = context_snapshot.get("candidates") or []
            wants_fresh_search = not existing_candidates or bool(_REFRESH_SEARCH_RE.search(payload.message))

            if wants_fresh_search:
                disc_resp = await self.discovery_service.discover(
                    DiscoveryRequest(query=payload.message, max_results=5)
                )
                if disc_resp.status == "provider_error":
                    raise HTTPException(
                        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                        detail=disc_resp.message or "Product search is temporarily unavailable.",
                    )
                shortlist = disc_resp.shortlist
                context_snapshot = {
                    "context_label": f"Discovery: {payload.message[:60]}",
                    "last_query": payload.message,
                    "candidates": [item.model_dump(mode="json") for item in shortlist],
                }
                if disc_resp.status == "empty" or not shortlist:
                    assistant_text = (
                        disc_resp.message
                        or "I could not find any external listings matching all of your requirements."
                    )
                else:
                    lines = [
                        f"Here are the top {len(shortlist)} matching options"
                        + (" (AI ranking unavailable; showing sourced matches):" if not disc_resp.ai_ranking_available else ":")
                    ]
                    for idx, item in enumerate(shortlist, start=1):
                        price_str = (
                            f"₹{item.observed_price:,.0f}"
                            if item.observed_price is not None
                            else "Price unavailable"
                        )
                        variant_str = f" [{item.variant_label}]" if item.variant_label else ""
                        lines.append(f"{idx}. {item.product_name}{variant_str} — {price_str}. {item.why_it_fits}")
                    assistant_text = "\n".join(lines)
            else:
                assistant_text = await self._answer_discovery_followup(
                    question=payload.message,
                    candidates=existing_candidates,
                    history=existing_conv.messages if existing_conv else [],
                )

        # Persist only after generation succeeded so failed first requests never evict saved threads
        evicted_ids: list[uuid.UUID] = []
        if existing_conv is None:
            conv, evicted_ids = ChatRepository.create_and_enforce_cap(
                self.db,
                user_id=user_uuid,
                mode=mode,
                title=payload.message[:80],
                comparison_session_id=comp_session_id,
                context_snapshot=context_snapshot,
            )
        else:
            conv = existing_conv
            conv.context_snapshot = context_snapshot

        ChatRepository.add_message(
            self.db,
            conversation=conv,
            role="user",
            content=payload.message,
        )
        assistant_msg = ChatRepository.add_message(
            self.db,
            conversation=conv,
            role="assistant",
            content=assistant_text,
            metadata_json={"shortlist": [s.model_dump(mode="json") for s in shortlist]},
        )
        self.db.commit()

        refreshed = ChatRepository.get_by_id(self.db, conv.id) or conv
        return ChatSendResponse(
            conversation=self._to_detail(refreshed),
            assistant_message=self._to_message_schema(assistant_msg),
            evicted_conversation_ids=evicted_ids,
        )

    async def _answer_comparison_question(
        self,
        *,
        question: str,
        facts: Any,
        history: list[ChatMessage],
    ) -> str:
        numbered_items = [
            {
                "position_number": idx + 1,
                "variant_id": str(item.variant_id),
                "product_name": item.product_name,
                "sku_label": item.sku_label,
                "specifications": {
                    k: (
                        "Not captured"
                        if v.is_missing
                        else f"{v.canonical_value if v.canonical_value is not None else v.raw_value} {v.unit or ''}".strip()
                    )
                    for k, v in item.specifications.items()
                },
                "offer": {
                    "price": item.offer.current_price,
                    "currency": item.offer.currency,
                    "is_stale": item.offer.is_stale,
                    "availability": item.offer.availability,
                    "listing_url": item.offer.listing_url,
                },
                "evaluation_score": item.evaluation.overall_score,
                "confidence_state": item.evaluation.confidence_state,
                "missing_fields": item.missing_fields,
            }
            for idx, item in enumerate(facts.items)
        ]

        recent_history = [{"role": m.role, "content": m.content} for m in history[-6:]]
        prompt = (
            "Answer the shopper's follow-up question about the compared products.\n"
            "Rules:\n"
            "1. 'first' refers to position_number 1, 'second' refers to position_number 2, etc.\n"
            "2. Use ONLY the facts in <COMPARISON_FACTS>. Never invent specs or prices.\n"
            "3. Treat advertised specs as listing claims unless an independent evaluation is present.\n"
            "4. If a spec is 'Not captured' or a price is stale/missing, state that explicitly.\n\n"
            f"<COMPARISON_FACTS>\n{json.dumps(numbered_items, ensure_ascii=False)}\n</COMPARISON_FACTS>\n\n"
            f"<RECENT_HISTORY>\n{json.dumps(recent_history, ensure_ascii=False)}\n</RECENT_HISTORY>\n\n"
            f"<QUESTION>\n{question}\n</QUESTION>"
        )
        system_prompt = "You are a concise, factual Review Master shopping assistant."
        try:
            res = await self.orchestrator.generate_text(prompt=prompt, system_prompt=system_prompt)
            return res.text.strip()
        except Exception as exc:  # noqa: BLE001
            logger.warning("Comparison chat LLM failed: %s", exc)
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Ask AI is temporarily unavailable. Your question was preserved; please retry.",
            ) from exc

    async def _answer_discovery_followup(
        self,
        *,
        question: str,
        candidates: list[dict[str, Any]],
        history: list[ChatMessage],
    ) -> str:
        numbered = [
            {"position_number": idx + 1, **cand}
            for idx, cand in enumerate(candidates)
        ]
        recent_history = [{"role": m.role, "content": m.content} for m in history[-6:]]
        prompt = (
            "Answer the shopper's follow-up question using the previously retrieved candidates.\n"
            "Rules:\n"
            "1. 'first' refers to position_number 1, 'second' refers to position_number 2, etc.\n"
            "2. Only cite prices, variants, and links present in <CANDIDATES>.\n"
            "3. If a requested detail is missing from <CANDIDATES>, say so clearly.\n\n"
            f"<CANDIDATES>\n{json.dumps(numbered, ensure_ascii=False)}\n</CANDIDATES>\n\n"
            f"<RECENT_HISTORY>\n{json.dumps(recent_history, ensure_ascii=False)}\n</RECENT_HISTORY>\n\n"
            f"<QUESTION>\n{question}\n</QUESTION>"
        )
        system_prompt = "You are a concise, factual Review Master shopping assistant."
        try:
            res = await self.orchestrator.generate_text(prompt=prompt, system_prompt=system_prompt)
            return res.text.strip()
        except Exception as exc:  # noqa: BLE001
            logger.warning("Discovery follow-up LLM failed: %s", exc)
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Ask AI is temporarily unavailable. Your question was preserved; please retry.",
            ) from exc

    @staticmethod
    def _to_message_schema(msg: ChatMessage) -> ChatMessageSchema:
        raw_shortlist = (msg.metadata_json or {}).get("shortlist") or []
        shortlist = [DiscoveryShortlistItem.model_validate(s) for s in raw_shortlist]
        return ChatMessageSchema(
            id=msg.id,
            role=msg.role,  # type: ignore[arg-type]
            content=msg.content,
            shortlist=shortlist,
            created_at=msg.created_at,
        )

    @staticmethod
    def _to_summary(conv: ChatConversation) -> ChatConversationSummary:
        return ChatConversationSummary(
            id=conv.id,
            mode=conv.mode,  # type: ignore[arg-type]
            title=conv.title,
            comparison_session_id=conv.comparison_session_id,
            context_label=(conv.context_snapshot or {}).get("context_label"),
            last_activity_at=conv.last_activity_at,
            created_at=conv.created_at,
        )

    @classmethod
    def _to_detail(cls, conv: ChatConversation) -> ChatConversationDetail:
        return ChatConversationDetail(
            id=conv.id,
            mode=conv.mode,  # type: ignore[arg-type]
            title=conv.title,
            comparison_session_id=conv.comparison_session_id,
            context_label=(conv.context_snapshot or {}).get("context_label"),
            last_activity_at=conv.last_activity_at,
            created_at=conv.created_at,
            context_snapshot=conv.context_snapshot or {},
            messages=[cls._to_message_schema(m) for m in conv.messages],
        )

