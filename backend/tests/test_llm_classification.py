"""Tests for Phase 4 LLM-assisted listing classification, review queue approval, and error handling."""

import uuid
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.auth import AuthenticatedUser, get_current_user
from app.core.permissions import Permission
from app.db.dependencies import get_db
from app.db.session import SessionLocal
from app.main import app
from app.models.attribute import AttributeDefinition, VariantAttributeValue
from app.models.category import Category
from app.models.identity_mapping import IdentityReviewQueue
from app.models.product import Product
from app.models.variant import Variant
from app.schemas.classification import (
    ClassificationReviewApproveRequest,
    ListingClassificationRequest,
    LLMClassificationOutput,
    NormalizedAttributeProposal,
    ObservedUnmappedAttribute,
    ProposedAttributeDefinition,
)
from app.services.llm.base import ProviderUsage, StructuredOutputResult
from app.services.llm_classification import ListingClassificationService


@pytest.fixture
def db():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def _make_mock_orchestrator(output: LLMClassificationOutput | None = None, exc: Exception | None = None):
    orch = MagicMock()
    if exc is not None:
        orch.generate_structured = AsyncMock(side_effect=exc)
    else:
        orch.generate_structured = AsyncMock(
            return_value=StructuredOutputResult(
                data=output,
                provider="groq",
                model="llama-3.3-70b-versatile",
                raw_response="{}",
                usage=ProviderUsage(latency_ms=120.0),
            )
        )
    return orch


def test_classify_known_category_smartphone(db: Session):
    """Known category listing classifies cleanly without queueing a review."""
    cat_key = f"smartphone_{uuid.uuid4().hex[:6]}"
    cat = Category(key=cat_key, name="Smartphones", schema_version="1.0.0", status="active")
    db.add(cat)
    db.flush()

    attr_ram = AttributeDefinition(
        key="ram",
        name="RAM",
        category_id=cat.id,
        data_type="numeric",
        unit="GB",
        canonical_unit="GB",
        status="active",
    )
    db.add(attr_ram)
    db.commit()

    mock_out = LLMClassificationOutput(
        proposed_category_key=cat_key,
        proposed_category_name="Smartphones",
        matches_existing_category=True,
        normalized_attributes=[
            NormalizedAttributeProposal(
                attribute_key="ram",
                value=12,
                unit="GB",
                source_label="RAM",
                source_value="12 GB",
                confidence=0.98,
                matches_existing_schema=True,
            )
        ],
        unmapped_observed_attributes=[],
        proposed_attribute_definitions=[],
        missing_or_ambiguous_fields=["battery"],
        classification_confidence=0.95,
    )

    service = ListingClassificationService(db, orchestrator=_make_mock_orchestrator(mock_out))
    res = service.classify_listing(
        ListingClassificationRequest(
            title="Test Flagship 5G (12GB RAM)",
            asin="B0TEST0001",
            specifications=[{"label": "RAM", "value": "12 GB"}],
        )
    )

    assert res.status == "classified"
    assert res.matches_existing_category is True
    assert res.matched_category_id == cat.id
    assert res.review_queue_id is None
    assert len(res.normalized_attributes) == 1
    assert res.normalized_attributes[0].attribute_key == "ram"
    assert res.missing_or_ambiguous_fields == ["battery"]


def test_classify_unknown_category_queues_review_and_approves(db: Session):
    """Unknown category & proposed attributes route through review queue and persist on approval."""
    new_cat_key = f"air_purifier_{uuid.uuid4().hex[:6]}"
    mock_out = LLMClassificationOutput(
        proposed_category_key=new_cat_key,
        proposed_category_name="Air Purifiers",
        matches_existing_category=False,
        normalized_attributes=[],
        unmapped_observed_attributes=[
            ObservedUnmappedAttribute(
                source_label="CADR",
                source_value="350 m3/h",
                reason="No matching air purifier schema",
            )
        ],
        proposed_attribute_definitions=[
            ProposedAttributeDefinition(
                key="cadr",
                name="Clean Air Delivery Rate",
                data_type="numeric",
                unit="m3/h",
                canonical_unit="m3/h",
                is_required=True,
                reason="Primary capacity metric for air purifiers",
            )
        ],
        missing_or_ambiguous_fields=["noise_level"],
        classification_confidence=0.91,
    )

    service = ListingClassificationService(db, orchestrator=_make_mock_orchestrator(mock_out))
    res = service.classify_listing(
        ListingClassificationRequest(
            title="PureAir HEPA H13 Purifier 350 m3/h",
            asin="B0PURIFY01",
            specifications=[{"label": "CADR", "value": "350 m3/h"}],
        )
    )

    assert res.status == "needs_review"
    assert res.matches_existing_category is False
    assert res.matched_category_id is None
    assert res.review_queue_id is not None

    review_row = db.get(IdentityReviewQueue, res.review_queue_id)
    assert review_row is not None
    assert review_row.status == "pending"

    # Approve via service (admin workflow)
    approved = service.approve_classification_review(
        review_id=res.review_queue_id,
        payload=ClassificationReviewApproveRequest(reason="Approved new air purifier category"),
        reviewer_id=None,
    )
    assert approved["status"] == "approved"
    assert approved["category_key"] == new_cat_key
    assert "cadr" in approved["created_attributes"]

    created_cat = db.get(Category, uuid.UUID(approved["category_id"]))
    assert created_cat is not None
    assert created_cat.name == "Air Purifiers"


def test_classify_invalid_model_output_returns_failed(db: Session):
    """Invalid model output fails safely with observed facts preserved."""
    try:
        LLMClassificationOutput.model_validate({"bad": "payload"})
    except ValidationError as ve:
        validation_err = ve

    service = ListingClassificationService(db, orchestrator=_make_mock_orchestrator(exc=validation_err))
    res = service.classify_listing(
        ListingClassificationRequest(
            title="Some Product",
            asin="B0INVALID1",
            price_amount=1999.0,
        )
    )

    assert res.status == "failed"
    assert res.error_detail is not None
    assert res.observed_facts["title"] == "Some Product"
    assert res.observed_facts["price_amount"] == 1999.0


def test_classify_model_timeout_returns_timeout(db: Session):
    """Model timeout returns status='timeout' gracefully without crashing."""
    service = ListingClassificationService(
        db, orchestrator=_make_mock_orchestrator(exc=TimeoutError("Request timed out after 10s"))
    )
    res = service.classify_listing(
        ListingClassificationRequest(
            title="Timeout Product",
            asin="B0TIMEOUT1",
        )
    )

    assert res.status == "timeout"
    assert "timed out" in (res.error_detail or "").lower()
    assert res.observed_facts["asin"] == "B0TIMEOUT1"


def test_get_variant_attributes_endpoint(db: Session):
    """GET /api/v1/catalog/variants/{variant_id}/attributes returns normalized attributes with provenance."""
    cat = Category(key=f"cat_{uuid.uuid4().hex[:6]}", name="Phones", schema_version="1.0.0", status="active")
    db.add(cat)
    db.flush()

    prod = Product(category_id=cat.id, name="Test Phone", manufacturer="TestBrand", status="active")
    db.add(prod)
    db.flush()

    var = Variant(product_id=prod.id, configuration={"ram_gb": 8}, config_hash=uuid.uuid4().hex, sku_label="8GB")
    db.add(var)
    db.flush()

    attr = AttributeDefinition(
        key="ram",
        name="RAM",
        category_id=cat.id,
        data_type="numeric",
        unit="GB",
        canonical_unit="GB",
        status="active",
    )
    db.add(attr)
    db.flush()

    vav = VariantAttributeValue(
        variant_id=var.id,
        attribute_id=attr.id,
        value_numeric=Decimal("8"),
        raw_value="8 GB LPDDR5",
        original_unit="GB",
        canonical_unit="GB",
        validation_status="valid",
    )
    db.add(vav)
    db.commit()

    admin_user = AuthenticatedUser(
        id=str(uuid.uuid4()),
        email="admin@example.com",
        display_name="Admin",
        roles=["admin"],
        permissions={Permission.CATALOG_MANAGE.value},
    )
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: admin_user
    try:
        with TestClient(app) as client:
            resp = client.get(f"/api/v1/catalog/variants/{var.id}/attributes")
            assert resp.status_code == 200
            data = resp.json()
            assert len(data) == 1
            assert data[0]["attribute_key"] == "ram"
            assert float(data[0]["value_numeric"]) == 8.0
            assert data[0]["canonical_unit"] == "GB"
            assert data[0]["raw_value"] == "8 GB LPDDR5"
    finally:
        app.dependency_overrides.clear()
