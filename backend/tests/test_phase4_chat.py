"""Phase 4 tests: Ask AI chat, discovery follow-ups, comparison Q&A, 3-thread cap, and ownership."""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.auth import AuthenticatedUser
from app.db.base import Base
from app.models.attribute import AttributeDefinition, VariantAttributeValue
from app.models.category import Category
from app.models.identity import User
from app.models.product import Product
from app.models.variant import Variant
from app.schemas.chat import ChatSendRequest
from app.schemas.discovery import (
    DiscoveryResponse,
    DiscoveryShortlistItem,
    ParsedDiscoveryIntent,
)
from app.services.chat_service import ChatService
from app.services.comparison_service import ComparisonService
from app.services.llm.base import ProviderUsage, TextOutputResult


@pytest.fixture
def db_session():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    db = SessionLocal()
    yield db
    db.close()


def _mock_text_orchestrator(reply: str | Exception):
    orch = MagicMock()
    if isinstance(reply, Exception):
        orch.generate_text = AsyncMock(side_effect=reply)
    else:
        orch.generate_text = AsyncMock(
            return_value=TextOutputResult(
                text=reply,
                provider="groq",
                model="qwen/qwen3.8-27b",
                usage=ProviderUsage(prompt_tokens=10, completion_tokens=10, total_tokens=20),
            )
        )
    return orch


def _mock_discovery_service():
    svc = MagicMock()
    svc.discover = AsyncMock(
        return_value=DiscoveryResponse(
            status="success",
            intent=ParsedDiscoveryIntent(raw_query="external SSD under ₹8,000", category_key="external_ssd", budget_max=8000.0),
            shortlist=[
                DiscoveryShortlistItem(
                    candidate_id="cand_1",
                    rank=1,
                    product_name="SanDisk 1TB Portable SSD",
                    variant_label="1TB",
                    variant_state="resolved",
                    observed_price=7499.0,
                    currency="INR",
                    price_status="confirmed",
                    source_url="https://www.amazon.in/dp/B01TB",
                    why_it_fits="Under ₹8,000.",
                ),
                DiscoveryShortlistItem(
                    candidate_id="cand_2",
                    rank=2,
                    product_name="Crucial X6 1TB SSD",
                    variant_label="1TB",
                    variant_state="resolved",
                    observed_price=6999.0,
                    currency="INR",
                    price_status="confirmed",
                    source_url="https://www.amazon.in/dp/B02CRU",
                    why_it_fits="Compact and affordable.",
                ),
            ],
            provider="serpapi",
        )
    )
    return svc


def test_discovery_chat_and_followup_reuses_context(db_session):
    """First discovery query calls DiscoveryService; follow-up reuses stored candidates without re-searching."""
    user = User(id=uuid.uuid4(), email="chat@example.com", password_hash="pw")
    db_session.add(user)
    db_session.commit()
    auth_user = AuthenticatedUser(id=str(user.id), email=user.email, roles={"consumer"})

    disc = _mock_discovery_service()
    orch = _mock_text_orchestrator("The second one is the Crucial X6 1TB SSD at ₹6,999.")
    chat = ChatService(db_session, discovery_service=disc, orchestrator=orch)

    res1 = asyncio.run(
        chat.send_message(ChatSendRequest(message="external SSD under ₹8,000", mode="discovery"), auth_user)
    )
    assert disc.discover.await_count == 1
    assert len(res1.assistant_message.shortlist) == 2

    res2 = asyncio.run(
        chat.send_message(
            ChatSendRequest(conversation_id=res1.conversation.id, message="What about the second one?", mode="discovery"),
            auth_user,
        )
    )
    assert disc.discover.await_count == 1  # No fresh search triggered
    assert "Crucial X6" in res2.assistant_message.content


def test_comparison_chat_and_ownership(db_session):
    """Comparison chat loads ComparisonFacts, answers about 2nd variant, and enforces ownership."""
    cat = Category(key="external_ssd", name="External SSDs", status="active")
    db_session.add(cat)
    db_session.flush()
    attr = AttributeDefinition(category_id=cat.id, key="storage", name="Storage Capacity", data_type="numeric", unit="GB", canonical_unit="GB", status="active")
    db_session.add(attr)
    prod = Product(category_id=cat.id, name="SanDisk Portable SSD", manufacturer="SanDisk", status="active")
    db_session.add(prod)
    db_session.flush()
    v1 = Variant(product_id=prod.id, configuration={"storage_gb": 1000}, config_hash="h1", sku_label="SanDisk (1TB)")
    v2 = Variant(product_id=prod.id, configuration={"storage_gb": 2000}, config_hash="h2", sku_label="SanDisk (2TB)")
    db_session.add_all([v1, v2])
    db_session.flush()
    db_session.add(VariantAttributeValue(variant_id=v1.id, attribute_id=attr.id, value_numeric=Decimal("1000"), canonical_unit="GB"))
    db_session.add(VariantAttributeValue(variant_id=v2.id, attribute_id=attr.id, value_numeric=Decimal("2000"), canonical_unit="GB"))

    owner = User(id=uuid.uuid4(), email="owner@example.com", password_hash="pw")
    other = User(id=uuid.uuid4(), email="other@example.com", password_hash="pw")
    db_session.add_all([owner, other])
    db_session.commit()

    cmp_svc = ComparisonService(db_session)
    session = cmp_svc.create_session(user_id=owner.id, title="SSD Compare")
    cmp_svc.add_variant_to_session(session.id, v1.id)
    cmp_svc.add_variant_to_session(session.id, v2.id)

    auth_owner = AuthenticatedUser(id=str(owner.id), email=owner.email, roles={"consumer"})
    auth_other = AuthenticatedUser(id=str(other.id), email=other.email, roles={"consumer"})

    chat = ChatService(db_session, discovery_service=_mock_discovery_service(), orchestrator=_mock_text_orchestrator("The second variant is SanDisk (2TB) with 2000 GB."))
    res = asyncio.run(
        chat.send_message(
            ChatSendRequest(message="What about the second one?", mode="comparison", comparison_session_id=session.id),
            auth_owner,
        )
    )
    assert "2TB" in res.assistant_message.content

    with pytest.raises(HTTPException) as exc:
        chat.get_conversation(res.conversation.id, auth_other)
    assert exc.value.status_code == 403


def test_three_conversation_retention_and_failed_request_does_not_evict(db_session):
    """4th successful conversation evicts oldest; failed 1st request does not evict saved threads."""
    user = User(id=uuid.uuid4(), email="cap@example.com", password_hash="pw")
    db_session.add(user)
    db_session.commit()
    auth_user = AuthenticatedUser(id=str(user.id), email=user.email, roles={"consumer"})

    chat = ChatService(db_session, discovery_service=_mock_discovery_service(), orchestrator=_mock_text_orchestrator("OK"))
    c_ids = []
    for i in range(3):
        r = asyncio.run(chat.send_message(ChatSendRequest(message=f"Query {i}", mode="discovery"), auth_user))
        c_ids.append(r.conversation.id)

    assert len(chat.list_conversations(auth_user)) == 3

    # Failed 1st request must NOT evict any of the 3 saved conversations
    failing_disc = MagicMock()
    failing_disc.discover = AsyncMock(side_effect=RuntimeError("Search down"))
    failing_chat = ChatService(db_session, discovery_service=failing_disc, orchestrator=_mock_text_orchestrator("OK"))
    with pytest.raises(RuntimeError):
        asyncio.run(failing_chat.send_message(ChatSendRequest(message="Failing query", mode="discovery"), auth_user))
    assert len(chat.list_conversations(auth_user)) == 3

    # 4th successful conversation evicts the oldest (c_ids[0])
    r4 = asyncio.run(chat.send_message(ChatSendRequest(message="Query 4", mode="discovery"), auth_user))
    assert c_ids[0] in r4.evicted_conversation_ids
    remaining_ids = [c.id for c in chat.list_conversations(auth_user)]
    assert len(remaining_ids) == 3
    assert c_ids[0] not in remaining_ids
    assert r4.conversation.id in remaining_ids

