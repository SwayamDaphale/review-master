"""Phase 3 tests: Comparison verdict generation, validation, derived metrics, and ownership."""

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

from app.api.v1.comparisons import _verify_session_ownership
from app.core.auth import AuthenticatedUser
from app.db.base import Base
from app.models.attribute import AttributeDefinition, VariantAttributeValue
from app.models.category import Category
from app.models.identity import User
from app.models.listing import MarketplaceListing
from app.models.marketplace import Marketplace
from app.models.offer import SellerOffer
from app.models.product import Product
from app.models.variant import Variant
from app.schemas.verdict import (
    ComparisonVerdictRequest,
    LLMVerdictOutput,
    LLMVerdictReason,
)
from app.services.comparison_service import ComparisonService
from app.services.llm.base import ProviderUsage, StructuredOutputResult
from app.services.verdict_service import VerdictService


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


def _mock_orchestrator(output: LLMVerdictOutput | Exception):
    mock_orch = MagicMock()
    if isinstance(output, Exception):
        mock_orch.generate_structured = AsyncMock(side_effect=output)
    else:
        mock_orch.generate_structured = AsyncMock(
            return_value=StructuredOutputResult(
                data=output,
                provider="groq",
                model="qwen/qwen3.8-27b",
                raw_response=output.model_dump_json(),
                usage=ProviderUsage(prompt_tokens=10, completion_tokens=10, total_tokens=20),
            )
        )
    return mock_orch


def _seed_two_ssds(db, *, stale_v1: bool = False):
    cat = Category(key="external_ssd", name="External SSDs", status="active")
    mp = Marketplace(key="amazon.in", name="Amazon India", adapter="amazon_in", status="active")
    db.add_all([cat, mp])
    db.flush()

    attr = AttributeDefinition(
        category_id=cat.id, key="storage", name="Storage Capacity", data_type="numeric", unit="GB", canonical_unit="GB", status="active"
    )
    db.add(attr)
    prod = Product(category_id=cat.id, name="SanDisk Portable SSD", manufacturer="SanDisk", status="active")
    db.add(prod)
    db.flush()

    v1 = Variant(product_id=prod.id, configuration={"storage_gb": 1000}, config_hash="h1", sku_label="SanDisk Portable SSD (1TB)")
    v2 = Variant(product_id=prod.id, configuration={"storage_gb": 2000}, config_hash="h2", sku_label="SanDisk Portable SSD (2TB)")
    db.add_all([v1, v2])
    db.flush()

    db.add(VariantAttributeValue(variant_id=v1.id, attribute_id=attr.id, value_numeric=Decimal("1000"), raw_value="1 TB", canonical_unit="GB"))
    db.add(VariantAttributeValue(variant_id=v2.id, attribute_id=attr.id, value_numeric=Decimal("2000"), raw_value="2 TB", canonical_unit="GB"))

    now = datetime.now(UTC)
    l1 = MarketplaceListing(marketplace_id=mp.id, external_id="B01TB", url="https://www.amazon.in/dp/B01TB", product_id=prod.id, variant_id=v1.id, match_state="confirmed", first_seen_at=now, last_seen_at=now)
    l2 = MarketplaceListing(marketplace_id=mp.id, external_id="B02TB", url="https://www.amazon.in/dp/B02TB", product_id=prod.id, variant_id=v2.id, match_state="confirmed", first_seen_at=now, last_seen_at=now)
    db.add_all([l1, l2])
    db.flush()

    obs1 = now - timedelta(days=15) if stale_v1 else now
    db.add(SellerOffer(listing_id=l1.id, seller="Amazon India", current_price=Decimal("7500"), currency="INR", availability="in_stock", observed_at=obs1))
    db.add(SellerOffer(listing_id=l2.id, seller="Amazon India", current_price=Decimal("13000"), currency="INR", availability="in_stock", observed_at=now))

    user = User(id=uuid.uuid4(), email="owner@example.com", password_hash="pw")
    db.add(user)
    db.commit()

    cmp_svc = ComparisonService(db)
    session = cmp_svc.create_session(user_id=user.id, title="SSD Compare")
    cmp_svc.add_variant_to_session(session.id, v1.id)
    cmp_svc.add_variant_to_session(session.id, v2.id)
    return session, user, v1, v2


def test_verdict_changes_by_priority_and_computes_inr_per_tb(db_session):
    """Lowest upfront cost vs More storage produce different winners with server-computed INR/TB."""
    session, _, v1, v2 = _seed_two_ssds(db_session)

    out_cost = LLMVerdictOutput(
        outcome="winner",
        recommended_variant_id=str(v1.id),
        headline="1TB costs less upfront.",
        reasons=[
            LLMVerdictReason(
                claim="Lower upfront price at ₹7,500",
                variant_id=str(v1.id),
                fact_key="offer.current_price",
                claimed_numeric_value=7500.0,
            )
        ],
        main_tradeoff="2TB offers double the capacity and lower cost per TB.",
    )
    svc_cost = VerdictService(db_session, orchestrator=_mock_orchestrator(out_cost))
    res_cost = asyncio.run(
        svc_cost.generate_verdict(session.id, ComparisonVerdictRequest(priorities=["lowest_upfront_cost"]))
    )
    assert res_cost.status == "ready"
    assert res_cost.recommended_variant_id == v1.id
    assert res_cost.derived_metrics[0].inr_per_tb == 7500.0
    assert res_cost.derived_metrics[1].inr_per_tb == 6500.0

    out_cap = LLMVerdictOutput(
        outcome="winner",
        recommended_variant_id=str(v2.id),
        headline="2TB provides more storage.",
        reasons=[
            LLMVerdictReason(
                claim="2000 GB capacity gives double room for backups",
                variant_id=str(v2.id),
                fact_key="storage",
                claimed_numeric_value=2000.0,
            )
        ],
        main_tradeoff="Higher upfront cost than the 1TB model.",
    )
    svc_cap = VerdictService(db_session, orchestrator=_mock_orchestrator(out_cap))
    res_cap = asyncio.run(
        svc_cap.generate_verdict(session.id, ComparisonVerdictRequest(priorities=["more_storage"]))
    )
    assert res_cap.status == "ready"
    assert res_cap.recommended_variant_id == v2.id


def test_stale_price_and_contradictory_claims_rejected(db_session):
    """Stale prices cannot back value claims; unknown variants and contradictory numbers are rejected."""
    session, _, v1, v2 = _seed_two_ssds(db_session, stale_v1=True)

    # LLM tries to recommend unknown variant or cite stale price + contradictory number
    bad_out = LLMVerdictOutput(
        outcome="winner",
        recommended_variant_id=str(v1.id),
        headline="1TB is cheapest.",
        reasons=[
            LLMVerdictReason(
                claim="Best price",
                variant_id=str(v1.id),
                fact_key="offer.current_price",  # stale -> omitted from fact_index
            ),
            LLMVerdictReason(
                claim="Has 5000 GB",
                variant_id=str(v1.id),
                fact_key="storage",
                claimed_numeric_value=5000.0,  # contradicts 1000 GB
            ),
        ],
        main_tradeoff="None",
    )
    svc = VerdictService(db_session, orchestrator=_mock_orchestrator(bad_out))
    res = asyncio.run(svc.generate_verdict(session.id, ComparisonVerdictRequest()))
    assert res.status == "no_clear_winner"
    assert res.recommended_variant_id is None
    assert res.reasons == []
    assert res.derived_metrics[0].price_status == "stale"
    assert res.derived_metrics[0].inr_per_tb is None

    # Unknown recommended_variant_id is also rejected
    unknown_out = LLMVerdictOutput(
        outcome="winner",
        recommended_variant_id=str(uuid.uuid4()),
        headline="Fake winner",
        reasons=[
            LLMVerdictReason(claim="Valid spec", variant_id=str(v2.id), fact_key="storage")
        ],
        main_tradeoff="None",
    )
    svc2 = VerdictService(db_session, orchestrator=_mock_orchestrator(unknown_out))
    res2 = asyncio.run(svc2.generate_verdict(session.id, ComparisonVerdictRequest()))
    assert res2.status == "no_clear_winner"
    assert res2.recommended_variant_id is None


def test_verdict_ownership_and_llm_failure(db_session):
    """Second account cannot access verdict; LLM failure returns status='unavailable' cleanly."""
    session, _, _, _ = _seed_two_ssds(db_session)
    other_user = AuthenticatedUser(id=str(uuid.uuid4()), email="other@example.com", roles={"consumer"})
    with pytest.raises(HTTPException) as exc:
        _verify_session_ownership(session, other_user)
    assert exc.value.status_code == 403

    svc = VerdictService(db_session, orchestrator=_mock_orchestrator(TimeoutError("LLM timed out")))
    res = asyncio.run(svc.generate_verdict(session.id, ComparisonVerdictRequest()))
    assert res.status == "unavailable"
    assert res.error_detail is not None

