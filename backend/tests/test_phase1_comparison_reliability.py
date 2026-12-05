"""Phase 1 tests: ComparisonFacts provenance, repeat ingestion, and optional attribute review."""

import hashlib
import json
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.models.attribute import AttributeDefinition, VariantAttributeValue
from app.models.category import Category
from app.models.evidence import Evidence, EvidenceVersion
from app.models.evidence_quality import EvidenceConflict
from app.models.identity import User
from app.models.identity_mapping import IdentityReviewQueue
from app.models.listing import MarketplaceListing
from app.models.marketplace import Marketplace
from app.models.offer import PriceRecord, SellerOffer
from app.models.product import Product
from app.models.variant import Variant
from app.schemas.classification import (
    LLMClassificationOutput,
    NormalizedAttributeProposal,
    ProposedAttributeDefinition,
)
from app.services.comparison_service import ComparisonService
from app.services.ingestion_service import IngestionService
from app.services.llm.base import ProviderUsage, StructuredOutputResult


class InMemoryEvidenceStorage:
    """In-memory S3 replacement for isolated Phase 1 tests."""

    def __init__(self):
        self.blobs: dict[str, bytes] = {}

    def store_evidence(self, content_bytes: bytes, content_type: str = "application/json"):
        digest = hashlib.sha256(content_bytes).hexdigest()
        key = f"extractions/2026/12/{digest}.json"
        self.blobs[key] = content_bytes
        return key, digest, len(content_bytes)

    def retrieve_evidence(self, object_key: str, expected_sha256: str | None = None):
        raw = self.blobs[object_key]
        digest = hashlib.sha256(raw).hexdigest()
        if expected_sha256 and digest != expected_sha256:
            raise ValueError("Digest mismatch")
        return raw, digest, len(raw)


@pytest.fixture
def isolated_env():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    db = SessionLocal()
    storage = InMemoryEvidenceStorage()
    with patch("app.services.ingestion_service.EvidenceStorageService", return_value=storage):
        yield db
    db.close()


def _mock_orchestrator(output: LLMClassificationOutput):
    mock_orch = MagicMock()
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


def _make_ssd_payload(asin: str, title: str, capacity_label: str, price: float) -> dict:
    return {
        "contract": {
            "contract_type": "generalized_extraction",
            "schema_version": "1.0",
            "record_id": str(uuid.uuid4()),
            "captured_at": "2026-12-05T08:00:00Z",
        },
        "source": {
            "marketplace": "amazon.in",
            "page_type": "product_detail",
            "product_url": f"https://www.amazon.in/dp/{asin}",
            "extraction_method": "browser_extension_user_initiated",
            "extension_version": "1.0.0",
            "page_title": title,
        },
        "product_context": {
            "category": "pending",
            "external_id": asin,
            "brand_hint": "SanDisk",
            "model_hint": "Portable SSD",
            "variant_hint": capacity_label,
        },
        "raw_evidence": {
            "title": title,
            "raw_text": title,
            "raw_price_text": f"₹{price}",
            "raw_rating_text": "4.4 out of 5 stars",
            "raw_review_count_text": "320 ratings",
            "raw_availability_text": "In stock.",
            "specifications": [
                {"section": "technical_details", "label": "Digital Storage Capacity", "value": capacity_label}
            ],
        },
        "extracted_data": {
            "price_amount": price,
            "currency": "INR",
            "rating": 4.4,
            "review_count": 320,
            "availability": "in_stock",
            "attributes": [],
        },
        "validation": {
            "status": "valid",
            "identity_status": "identified",
            "warnings": [],
            "errors": [],
            "diagnostics": {"specs_captured": 1},
        },
    }


def test_comparison_facts_provenance_and_conflicts(isolated_env):
    """ComparisonFacts preserves offer listing_url, spec source_reference, missing fields, and conflicts."""
    db = isolated_env
    cat = Category(key="external_ssd", name="External SSDs", status="active")
    mp = Marketplace(key="amazon.in", name="Amazon India", adapter="amazon_in", status="active")
    db.add_all([cat, mp])
    db.flush()

    attr_storage = AttributeDefinition(
        category_id=cat.id, key="storage", name="Storage Capacity", data_type="numeric", unit="GB", canonical_unit="GB", status="active"
    )
    attr_speed = AttributeDefinition(
        category_id=cat.id, key="read_speed", name="Read Speed", data_type="numeric", unit="MB/s", canonical_unit="MB/s", status="active"
    )
    db.add_all([attr_storage, attr_speed])

    prod = Product(category_id=cat.id, name="SanDisk Portable SSD", manufacturer="SanDisk", status="active")
    db.add(prod)
    db.flush()

    v1 = Variant(product_id=prod.id, configuration={"storage_gb": 1000}, config_hash="h1", sku_label="SanDisk Portable SSD (1TB)")
    v2 = Variant(product_id=prod.id, configuration={"storage_gb": 2000}, config_hash="h2", sku_label="SanDisk Portable SSD (2TB)")
    db.add_all([v1, v2])
    db.flush()

    ev = Evidence(product_id=prod.id, variant_id=v1.id, parameter_key="storage", source_type="marketplace", trust_tier=3)
    db.add(ev)
    db.flush()
    ev_ver = EvidenceVersion(
        evidence_id=ev.id,
        version=1,
        value={"value": 1000, "unit": "GB"},
        observed_at=datetime.now(UTC),
        source_url="https://www.amazon.in/dp/B0SAND1TB1",
    )
    db.add(ev_ver)
    db.flush()
    ev.current_version_id = ev_ver.id

    db.add(
        VariantAttributeValue(
            variant_id=v1.id,
            attribute_id=attr_storage.id,
            value_numeric=Decimal("1000"),
            raw_value="1 TB",
            original_unit="TB",
            canonical_unit="GB",
            evidence_id=ev.id,
        )
    )
    db.add(
        VariantAttributeValue(
            variant_id=v2.id,
            attribute_id=attr_storage.id,
            value_numeric=Decimal("2000"),
            raw_value="2 TB",
            original_unit="TB",
            canonical_unit="GB",
        )
    )
    db.add(
        EvidenceConflict(
            parameter_key="read_speed",
            existing_value={"value": 800},
            conflicting_value={"value": 520},
            existing_unit="MB/s",
            conflicting_unit="MB/s",
            product_id=prod.id,
            variant_id=v1.id,
            status="open",
        )
    )

    now = datetime.now(UTC)
    l1 = MarketplaceListing(marketplace_id=mp.id, external_id="B0SAND1TB1", url="https://www.amazon.in/dp/B0SAND1TB1", product_id=prod.id, variant_id=v1.id, match_state="confirmed", first_seen_at=now, last_seen_at=now)
    l2 = MarketplaceListing(marketplace_id=mp.id, external_id="B0SAND2TB2", url="https://www.amazon.in/dp/B0SAND2TB2", product_id=prod.id, variant_id=v2.id, match_state="confirmed", first_seen_at=now, last_seen_at=now)
    db.add_all([l1, l2])
    db.flush()

    db.add(SellerOffer(listing_id=l1.id, seller="Amazon India", current_price=Decimal("7999"), currency="INR", availability="in_stock", observed_at=datetime.now(UTC)))
    db.add(SellerOffer(listing_id=l2.id, seller="Amazon India", current_price=Decimal("13999"), currency="INR", availability="in_stock", observed_at=datetime.now(UTC)))

    user = User(id=uuid.uuid4(), email="facts@example.com", password_hash="pw")
    db.add(user)
    db.commit()

    cmp_svc = ComparisonService(db)
    session = cmp_svc.create_session(user_id=user.id, title="SSD Facts")
    cmp_svc.add_variant_to_session(session.id, v1.id)
    cmp_svc.add_variant_to_session(session.id, v2.id)

    facts = cmp_svc.get_comparison_facts(session.id)
    assert facts.session_id == session.id
    assert facts.category_key == "external_ssd"
    assert facts.variant_ids == [v1.id, v2.id]
    assert facts.items[0].offer.listing_url == "https://www.amazon.in/dp/B0SAND1TB1"
    assert facts.items[0].offer.current_price == 7999.0
    assert facts.items[0].specifications["storage"].source_reference == "https://www.amazon.in/dp/B0SAND1TB1"
    assert facts.items[1].specifications["storage"].source_reference is None
    assert "read_speed" in facts.items[0].missing_fields
    assert len(facts.items[0].conflicting_fields) == 1
    assert facts.items[0].conflicting_fields[0].parameter_key == "read_speed"


def test_repeat_ingestion_reuses_variant_and_updates_offer(isolated_env):
    """Repeat ingestion of the same ASIN reuses the exact variant and records a new price observation."""
    db = isolated_env
    cat = Category(key="external_ssd", name="External SSDs", status="active")
    db.add(cat)
    db.flush()
    db.add(AttributeDefinition(category_id=cat.id, key="storage", name="Storage Capacity", data_type="numeric", unit="GB", canonical_unit="GB", status="active"))
    user = User(id=uuid.uuid4(), email="repeat@example.com", password_hash="pw")
    db.add(user)
    db.commit()

    svc = IngestionService(db)
    cls_out = LLMClassificationOutput(
        proposed_category_key="external_ssd",
        proposed_category_name="External SSDs",
        matches_existing_category=True,
        normalized_attributes=[
            NormalizedAttributeProposal(
                attribute_key="storage",
                value=1,
                unit="TB",
                source_label="Digital Storage Capacity",
                source_value="1 TB",
                confidence=0.96,
            )
        ],
        classification_confidence=0.96,
    )

    p1 = _make_ssd_payload("B0REPEAT01", "SanDisk 1TB Portable SSD", "1 TB", 8999.0)
    j1, _, _, _, _ = svc.create_durable_ingestion(json.dumps(p1).encode(), p1, user.id)
    with patch("app.services.llm_classification.InferenceOrchestrator", return_value=_mock_orchestrator(cls_out)):
        r1 = svc.process_canonical_ingestion(j1.id)

    p2 = _make_ssd_payload("B0REPEAT01", "SanDisk 1TB Portable SSD", "1 TB", 7799.0)
    j2, _, _, _, _ = svc.create_durable_ingestion(json.dumps(p2).encode(), p2, user.id)
    with patch("app.services.llm_classification.InferenceOrchestrator", return_value=_mock_orchestrator(cls_out)):
        r2 = svc.process_canonical_ingestion(j2.id)

    l1 = db.get(MarketplaceListing, uuid.UUID(r1["listing_id"]))
    l2 = db.get(MarketplaceListing, uuid.UUID(r2["listing_id"]))
    assert l1 is not None and l2 is not None
    assert l1.variant_id is not None
    assert l1.variant_id == l2.variant_id
    assert db.execute(select(Variant)).scalars().all().__len__() == 1

    offer = db.execute(select(SellerOffer)).scalar_one()
    assert float(offer.current_price) == 7799.0
    price_records = db.execute(select(PriceRecord).where(PriceRecord.offer_id == offer.id)).scalars().all()
    assert len(price_records) == 2


def test_optional_new_attribute_queues_review_while_known_category_remains_comparable(isolated_env):
    """Optional proposed attribute goes to review queue while known-category variant materializes and compares."""
    db = isolated_env
    cat = Category(key="external_ssd", name="External SSDs", status="active")
    db.add(cat)
    db.flush()
    db.add(AttributeDefinition(category_id=cat.id, key="storage", name="Storage Capacity", data_type="numeric", unit="GB", canonical_unit="GB", status="active"))
    user = User(id=uuid.uuid4(), email="opt@example.com", password_hash="pw")
    db.add(user)
    db.commit()

    svc = IngestionService(db)
    payload = _make_ssd_payload("B0OPTATTR1", "SanDisk 1TB Portable SSD IP65", "1 TB", 8499.0)
    cls_with_optional = LLMClassificationOutput(
        proposed_category_key="external_ssd",
        proposed_category_name="External SSDs",
        matches_existing_category=True,
        normalized_attributes=[
            NormalizedAttributeProposal(
                attribute_key="storage",
                value=1,
                unit="TB",
                source_label="Digital Storage Capacity",
                source_value="1 TB",
                confidence=0.95,
            )
        ],
        proposed_attribute_definitions=[
            ProposedAttributeDefinition(
                key="ip_rating",
                name="IP Rating",
                data_type="string",
                is_required=False,
                reason="Optional durability rating",
            )
        ],
        classification_confidence=0.92,
    )

    job, _, _, _, _ = svc.create_durable_ingestion(json.dumps(payload).encode(), payload, user.id)
    with patch("app.services.llm_classification.InferenceOrchestrator", return_value=_mock_orchestrator(cls_with_optional)):
        res = svc.process_canonical_ingestion(job.id)

    assert res["classification_status"] == "classified"
    assert res["review_queue_id"] is not None
    listing = db.get(MarketplaceListing, uuid.UUID(res["listing_id"]))
    assert listing is not None and listing.variant_id is not None
    review_row = db.get(IdentityReviewQueue, uuid.UUID(res["review_queue_id"]))
    assert review_row is not None and review_row.status == "pending"

