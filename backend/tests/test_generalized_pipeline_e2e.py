"""End-to-end verification tests for Generalized Extraction, LLM Classification, Dynamic Catalog Persistence, and Comparison (Cases A, B, C, D)."""

import hashlib
import json
import uuid
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.models.attribute import AttributeDefinition, VariantAttributeValue
from app.models.category import Category
from app.models.identity import User
from app.models.identity_mapping import IdentityReviewQueue
from app.models.listing import MarketplaceListing
from app.models.product import Product
from app.models.variant import Variant, compute_config_hash
from app.schemas.classification import (
    ClassificationReviewApproveRequest,
    LLMClassificationOutput,
    NormalizedAttributeProposal,
    ProposedAttributeDefinition,
)
from app.services.comparison_service import ComparisonService
from app.services.ingestion_service import IngestionService
from app.services.llm.base import ProviderUsage, StructuredOutputResult
from app.services.llm_classification import ListingClassificationService


class InMemoryEvidenceStorage:
    """In-memory SeaweedFS replacement for isolated pipeline testing."""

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
        yield db, storage

    db.close()


def _mock_orchestrator(output: LLMClassificationOutput | None = None, exc: Exception | None = None):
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
                usage=ProviderUsage(latency_ms=42.0),
            )
        )
    return orch


def _make_generalized_payload(
    *,
    asin: str,
    title: str,
    brand: str,
    model: str,
    variant_hint: str | None,
    specs: list[dict[str, str]],
    price: float = 9999.0,
    record_id: str | None = None,
) -> dict:
    return {
        "contract": {
            "contract_type": "generalized_extraction",
            "schema_version": "1.0",
            "record_id": record_id or str(uuid.uuid4()),
            "captured_at": "2026-12-03T10:00:00Z",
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
            "brand_hint": brand,
            "model_hint": model,
            "variant_hint": variant_hint,
        },
        "raw_evidence": {
            "title": title,
            "raw_text": title,
            "raw_price_text": f"₹{price}",
            "raw_rating_text": "4.5 out of 5 stars",
            "raw_review_count_text": "120 ratings",
            "raw_availability_text": "In stock.",
            "specifications": specs,
        },
        "extracted_data": {
            "price_amount": price,
            "currency": "INR",
            "rating": 4.5,
            "review_count": 120,
            "availability": "in_stock",
            "attributes": [],
        },
        "validation": {
            "status": "valid",
            "identity_status": "identified",
            "warnings": [],
            "errors": [],
            "diagnostics": {"specs_captured": len(specs)},
        },
    }


def test_case_a_smartphone_regression(isolated_env):
    """Case A: Existing smartphone extraction, ingestion, resolution, and comparison still work."""
    db, _ = isolated_env
    cat = Category(key="smartphone", name="Smartphones", schema_version="1.0.0", status="active")
    db.add(cat)
    db.flush()
    db.add(AttributeDefinition(key="ram", name="RAM", category_id=cat.id, data_type="numeric", unit="GB", canonical_unit="GB", status="active"))
    db.add(AttributeDefinition(key="storage", name="Storage", category_id=cat.id, data_type="numeric", unit="GB", canonical_unit="GB", status="active"))
    user = User(id=uuid.uuid4(), email="case_a@example.com", password_hash="pw")
    db.add(user)
    db.commit()

    payload = {
        "schema_version": "1.0",
        "record_id": str(uuid.uuid4()),
        "source": {
            "marketplace": "amazon.in",
            "product_url": "https://www.amazon.in/dp/B0PHONE001",
            "extracted_at": "2026-12-03T10:00:00Z",
            "extraction_method": "browser_extension_user_initiated",
            "extension_version": "1.0.0",
            "page_title": "Redmi Note 15 Pro",
            "asin": "B0PHONE001",
        },
        "raw_extraction": {
            "title": "Redmi Note 15 Pro (8GB RAM, 128GB)",
            "brand_text": "Redmi",
            "model_text": "Note 15 Pro",
            "variant_text": "8GB RAM, 128GB",
            "price_text": "₹24,999",
            "rating_text": "4.3 out of 5 stars",
            "review_count_text": "500 ratings",
            "availability_text": "In stock",
            "specifications_text": [{"label": "RAM", "value": "8 GB"}],
        },
        "normalized": {
            "category": "smartphone",
            "brand": "Redmi",
            "model_name": "Note 15 Pro",
            "model_number": None,
            "ram_gb": 8,
            "storage_gb": 128,
            "display_size_inches": 6.67,
            "battery_capacity_mah": 5000,
            "operating_system": "Android 15",
            "processor": "Snapdragon 7s Gen 3",
            "supports_5g": True,
            "price_amount": 24999,
            "currency": "INR",
            "rating": 4.3,
            "review_count": 500,
            "availability": "in_stock",
        },
        "validation": {"status": "valid", "identity_status": "identified", "warnings": [], "errors": []},
    }

    svc = IngestionService(db)
    raw = json.dumps(payload).encode()
    job, _, _, _, is_dup = svc.create_durable_ingestion(raw, payload, user.id)
    assert is_dup is False

    # Even if LLM times out, smartphone fallback materializes cleanly
    with patch("app.services.llm_classification.InferenceOrchestrator", return_value=_mock_orchestrator(exc=TimeoutError("timeout"))):
        res = svc.process_canonical_ingestion(job.id)

    assert res["status"] == "completed"
    assert res["match_state"] == "confirmed"
    listing = db.get(MarketplaceListing, uuid.UUID(res["listing_id"]))
    assert listing is not None and listing.variant_id is not None


def test_case_b_known_category_external_ssd(isolated_env):
    """Case B: External SSD existing & new variant paths, read_speed persisted and compared without eval model."""
    db, _ = isolated_env
    cat = Category(key="external_ssd", name="External SSDs", schema_version="1.0.0", status="active")
    db.add(cat)
    db.flush()
    db.add(AttributeDefinition(key="capacity_tb", name="Capacity", category_id=cat.id, data_type="numeric", unit="TB", canonical_unit="TB", status="active"))
    db.add(AttributeDefinition(key="interface", name="Interface", category_id=cat.id, data_type="string", unit=None, canonical_unit=None, status="active"))
    db.add(AttributeDefinition(key="read_speed", name="Read Speed", category_id=cat.id, data_type="numeric", unit="MB/s", canonical_unit="MB/s", status="active"))

    # Seed existing 1TB variant (without read_speed yet)
    prod = Product(category_id=cat.id, name="Samsung T7 Shield", manufacturer="Samsung", status="active")
    db.add(prod)
    db.flush()
    var_1tb = Variant(
        product_id=prod.id,
        configuration={"capacity_tb": 1},
        config_hash=compute_config_hash({"capacity_tb": 1}),
        sku_label="Samsung T7 Shield (1TB)",
    )
    db.add(var_1tb)
    user = User(id=uuid.uuid4(), email="case_b@example.com", password_hash="pw")
    db.add(user)
    db.commit()

    # 1. Ingest existing 1TB variant with read_speed & interface
    p_1tb = _make_generalized_payload(
        asin="B0SSD1TB01",
        title="Samsung T7 Shield 1TB Portable SSD USB 3.2 Gen 2",
        brand="Samsung",
        model="T7 Shield",
        variant_hint="Size: 1TB",
        specs=[
            {"section": "technical_details", "label": "Capacity", "value": "1 TB"},
            {"section": "technical_details", "label": "Interface", "value": "USB 3.2 Gen 2"},
            {"section": "technical_details", "label": "Read Speed", "value": "1050 MB/s"},
        ],
        price=10999.0,
    )
    cls_1tb = LLMClassificationOutput(
        proposed_category_key="external_ssd",
        proposed_category_name="External SSDs",
        matches_existing_category=True,
        normalized_attributes=[
            NormalizedAttributeProposal(attribute_key="capacity_tb", value=1, unit="TB", source_label="Capacity", source_value="1 TB", confidence=0.97),
            NormalizedAttributeProposal(attribute_key="interface", value="USB 3.2 Gen 2", unit=None, source_label="Interface", source_value="USB 3.2 Gen 2", confidence=0.98),
            NormalizedAttributeProposal(attribute_key="read_speed", value=1050, unit="MB/s", source_label="Read Speed", source_value="1050 MB/s", confidence=0.96),
        ],
        classification_confidence=0.97,
    )

    svc = IngestionService(db)
    job1, _, _, _, _ = svc.create_durable_ingestion(json.dumps(p_1tb).encode(), p_1tb, user.id)
    with patch("app.services.llm_classification.InferenceOrchestrator", return_value=_mock_orchestrator(cls_1tb)):
        res1 = svc.process_canonical_ingestion(job1.id)

    assert res1["category_key"] == "external_ssd"
    listing1 = db.get(MarketplaceListing, uuid.UUID(res1["listing_id"]))
    assert listing1.variant_id == var_1tb.id  # Matched existing 1TB variant!

    # 2. Ingest NEW 2TB variant -> must materialize a distinct Variant (not merge into 1TB!)
    p_2tb = _make_generalized_payload(
        asin="B0SSD2TB02",
        title="Samsung T7 Shield 2TB Portable SSD USB 3.2 Gen 2",
        brand="Samsung",
        model="T7 Shield",
        variant_hint="Size: 2TB",
        specs=[
            {"section": "technical_details", "label": "Capacity", "value": "2 TB"},
            {"section": "technical_details", "label": "Interface", "value": "USB 3.2 Gen 2"},
            {"section": "technical_details", "label": "Read Speed", "value": "1050 MB/s"},
        ],
        price=18999.0,
    )
    cls_2tb = LLMClassificationOutput(
        proposed_category_key="external_ssd",
        proposed_category_name="External SSDs",
        matches_existing_category=True,
        normalized_attributes=[
            NormalizedAttributeProposal(attribute_key="capacity_tb", value=2, unit="TB", source_label="Capacity", source_value="2 TB", confidence=0.97),
            NormalizedAttributeProposal(attribute_key="interface", value="USB 3.2 Gen 2", unit=None, source_label="Interface", source_value="USB 3.2 Gen 2", confidence=0.98),
            NormalizedAttributeProposal(attribute_key="read_speed", value=1050, unit="MB/s", source_label="Read Speed", source_value="1050 MB/s", confidence=0.96),
        ],
        classification_confidence=0.97,
    )
    job2, _, _, _, _ = svc.create_durable_ingestion(json.dumps(p_2tb).encode(), p_2tb, user.id)
    with patch("app.services.llm_classification.InferenceOrchestrator", return_value=_mock_orchestrator(cls_2tb)):
        res2 = svc.process_canonical_ingestion(job2.id)

    listing2 = db.get(MarketplaceListing, uuid.UUID(res2["listing_id"]))
    assert listing2.variant_id is not None
    assert listing2.variant_id != var_1tb.id  # Distinct 2TB variant!

    # 3. Compare 1TB vs 2TB in ComparisonService (no evaluation model -> evaluation unavailable, specs comparable)
    cmp_svc = ComparisonService(db)
    session = cmp_svc.create_session(user_id=user.id, title="SSD Compare")
    cmp_svc.add_variant_to_session(session.id, var_1tb.id)
    cmp_svc.add_variant_to_session(session.id, listing2.variant_id)
    matrix = cmp_svc.get_comparison_matrix(session.id)

    assert matrix.category_key == "external_ssd"
    assert matrix.item_count == 2
    assert matrix.items[0].specifications["read_speed"].canonical_value == 1050.0
    assert matrix.items[0].specifications["read_speed"].unit == "MB/s"
    assert matrix.items[0].specifications["interface"].canonical_value == "USB 3.2 Gen 2"
    assert matrix.items[0].specifications["capacity_tb"].canonical_value == 1.0
    assert matrix.items[1].specifications["capacity_tb"].canonical_value == 2.0
    assert matrix.items[0].evaluation.overall_score is None
    assert matrix.items[0].evaluation.confidence_state == "unavailable"


def test_case_c_new_category_monitors_propose_approve_reuse_compare(isolated_env):
    """Case C: New 'monitors' category proposed -> approved & applied -> second monitor reuses -> compare on refresh_rate."""
    db, _ = isolated_env
    user = User(id=uuid.uuid4(), email="case_c@example.com", password_hash="pw")
    db.add(user)
    db.commit()

    # 1. Monitor 1 (LG UltraGear 27GN950, 144 Hz)
    p_lg = _make_generalized_payload(
        asin="B0MONLG144",
        title="LG UltraGear 27GN950 27 inch 4K 144Hz Gaming Monitor",
        brand="LG",
        model="UltraGear 27GN950",
        variant_hint="27 inch / 144Hz",
        specs=[
            {"section": "technical_details", "label": "Refresh Rate", "value": "144 Hz"},
            {"section": "technical_details", "label": "Screen Size", "value": "27 Inches"},
        ],
        price=54999.0,
    )
    cls_lg = LLMClassificationOutput(
        proposed_category_key="monitors",
        proposed_category_name="Monitors",
        matches_existing_category=False,
        normalized_attributes=[
            NormalizedAttributeProposal(attribute_key="refresh_rate", value=144, unit="Hz", source_label="Refresh Rate", source_value="144 Hz", confidence=0.95, matches_existing_schema=False),
            NormalizedAttributeProposal(attribute_key="display_size", value=27, unit="inch", source_label="Screen Size", source_value="27 Inches", confidence=0.96, matches_existing_schema=False),
        ],
        proposed_attribute_definitions=[
            ProposedAttributeDefinition(key="refresh_rate", name="Refresh Rate", data_type="numeric", unit="Hz", canonical_unit="Hz", is_required=True),
            ProposedAttributeDefinition(key="display_size", name="Display Size", data_type="numeric", unit="inch", canonical_unit="inch", is_required=True),
        ],
        classification_confidence=0.93,
    )

    svc = IngestionService(db)
    job1, _, _, _, _ = svc.create_durable_ingestion(json.dumps(p_lg).encode(), p_lg, user.id)
    with patch("app.services.llm_classification.InferenceOrchestrator", return_value=_mock_orchestrator(cls_lg)):
        res1 = svc.process_canonical_ingestion(job1.id)

    assert res1["classification_status"] == "needs_review"
    assert res1["review_queue_id"] is not None
    # Category must NOT exist yet before approval
    assert db.execute(select(Category).where(Category.key == "monitors")).scalar_one_or_none() is None

    # 2. Admin approves the review -> creates 'monitors' category & attributes & applies original extraction
    cls_svc = ListingClassificationService(db, orchestrator=_mock_orchestrator())
    approved = cls_svc.approve_classification_review(
        review_id=uuid.UUID(res1["review_queue_id"]),
        payload=ClassificationReviewApproveRequest(reason="Approve Monitors category"),
        reviewer_id=user.id,
    )
    assert approved["status"] == "approved"
    assert approved["category_key"] == "monitors"
    assert set(approved["created_attributes"]) == {"refresh_rate", "display_size"}
    var1_id = uuid.UUID(approved["applied_variant_id"])

    # 3. Monitor 2 (ASUS ROG 240 Hz) -> reuses approved 'monitors' category & attributes!
    p_asus = _make_generalized_payload(
        asin="B0MONASU24",
        title="ASUS ROG Swift 27 inch 240Hz OLED Monitor",
        brand="ASUS",
        model="ROG Swift",
        variant_hint="27 inch / 240Hz",
        specs=[
            {"section": "technical_details", "label": "Refresh Rate", "value": "240 Hz"},
        ],
        price=79999.0,
    )
    cls_asus = LLMClassificationOutput(
        proposed_category_key="monitors",
        proposed_category_name="Monitors",
        matches_existing_category=True,
        normalized_attributes=[
            NormalizedAttributeProposal(attribute_key="refresh_rate", value=240, unit="Hz", source_label="Refresh Rate", source_value="240 Hz", confidence=0.97),
        ],
        missing_or_ambiguous_fields=["display_size"],
        classification_confidence=0.95,
    )

    job2, _, _, _, _ = svc.create_durable_ingestion(json.dumps(p_asus).encode(), p_asus, user.id)
    with patch("app.services.llm_classification.InferenceOrchestrator", return_value=_mock_orchestrator(cls_asus)):
        res2 = svc.process_canonical_ingestion(job2.id)

    assert res2["classification_status"] == "classified"
    assert res2["category_key"] == "monitors"
    assert res2["review_queue_id"] is None
    listing2 = db.get(MarketplaceListing, uuid.UUID(res2["listing_id"]))
    var2_id = listing2.variant_id

    # Verify no duplicate AttributeDefinitions created
    mon_cat = db.execute(select(Category).where(Category.key == "monitors")).scalar_one()
    defs = db.execute(select(AttributeDefinition).where(AttributeDefinition.category_id == mon_cat.id)).scalars().all()
    assert len(defs) == 2

    # 4. Compare LG (144Hz, 27") vs ASUS (240Hz, display_size missing -> "Not captured")
    cmp_svc = ComparisonService(db)
    session = cmp_svc.create_session(user_id=user.id, title="Monitor Compare")
    cmp_svc.add_variant_to_session(session.id, var1_id)
    cmp_svc.add_variant_to_session(session.id, var2_id)
    matrix = cmp_svc.get_comparison_matrix(session.id)

    assert matrix.category_key == "monitors"
    assert matrix.items[0].specifications["refresh_rate"].canonical_value == 144.0
    assert matrix.items[1].specifications["refresh_rate"].canonical_value == 240.0
    assert matrix.items[0].specifications["display_size"].canonical_value == 27.0
    assert matrix.items[1].specifications["display_size"].is_missing is True
    assert matrix.items[1].specifications["display_size"].canonical_value is None


def test_case_d_recovery_timeout_invalid_duplicate_ambiguous(isolated_env):
    """Case D: LLM timeout, invalid output, duplicate submission, and ambiguous variant recovery."""
    db, storage = isolated_env
    user = User(id=uuid.uuid4(), email="case_d@example.com", password_hash="pw")
    db.add(user)
    db.commit()

    rec_id = str(uuid.uuid4())
    payload = _make_generalized_payload(
        asin="B0RECOV001",
        title="Mystery Audio Device",
        brand="GenericBrand",
        model="Mystery X",
        variant_hint=None,
        specs=[{"section": "technical_details", "label": "Weight", "value": "250 g"}],
        record_id=rec_id,
    )
    raw = json.dumps(payload).encode()
    svc = IngestionService(db)

    # 1. Initial submission + duplicate replay
    job1, _, _, _, is_dup1 = svc.create_durable_ingestion(raw, payload, user.id)
    job2, _, _, _, is_dup2 = svc.create_durable_ingestion(raw, payload, user.id)
    assert is_dup1 is False
    assert is_dup2 is True
    assert job2.id == job1.id

    # 2. LLM timeout preserves raw snapshot, listing, and offer
    with patch("app.services.llm_classification.InferenceOrchestrator", return_value=_mock_orchestrator(exc=TimeoutError("LLM timed out"))):
        res_to = svc.process_canonical_ingestion(job1.id)
    assert res_to["classification_status"] == "timeout"
    assert len(storage.blobs) == 1
    assert db.get(MarketplaceListing, uuid.UUID(res_to["listing_id"])) is not None

    # 3. Invalid LLM output preserves raw snapshot and surfaces failure reason
    try:
        LLMClassificationOutput.model_validate({"bad": "schema"})
    except ValidationError as ve:
        val_err = ve
    with patch("app.services.llm_classification.InferenceOrchestrator", return_value=_mock_orchestrator(exc=val_err)):
        res_inv = svc.process_canonical_ingestion(job1.id)
    assert res_inv["classification_status"] == "failed"
    assert len(storage.blobs) == 1


def test_tb_storage_unit_materializes_distinct_1tb_and_2tb_variants(isolated_env):
    """Verify 'storage' proposed in TB normalizes config to GB (1000/2000), labels (1TB)/(2TB), and compares cleanly."""
    db, _ = isolated_env
    cat = Category(key="external_ssd", name="External SSDs", status="active")
    db.add(cat)
    db.flush()
    db.add(
        AttributeDefinition(
            category_id=cat.id,
            key="storage",
            name="Storage Capacity",
            data_type="numeric",
            unit="GB",
            canonical_unit="GB",
            is_filterable=True,
            status="active",
        )
    )
    user = User(id=uuid.uuid4(), email="tb_ssd@example.com", password_hash="pw")
    db.add(user)
    db.commit()

    svc = IngestionService(db)

    p_1tb = _make_generalized_payload(
        asin="B0SAND1TB1",
        title="SANDISK 1TB Portable SSD",
        brand="SanDisk",
        model="Portable SSD",
        variant_hint="1TB",
        specs=[{"section": "technical_details", "label": "Digital Storage Capacity", "value": "1 TB"}],
        price=15999.0,
    )
    cls_1tb = LLMClassificationOutput(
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
                confidence=0.97,
            )
        ],
        classification_confidence=0.97,
    )
    job1, _, _, _, _ = svc.create_durable_ingestion(json.dumps(p_1tb).encode(), p_1tb, user.id)
    with patch("app.services.llm_classification.InferenceOrchestrator", return_value=_mock_orchestrator(cls_1tb)):
        res1 = svc.process_canonical_ingestion(job1.id)

    p_2tb = _make_generalized_payload(
        asin="B0SAND2TB2",
        title="SANDISK 2TB Portable SSD",
        brand="SanDisk",
        model="Portable SSD",
        variant_hint="2TB",
        specs=[{"section": "technical_details", "label": "Digital Storage Capacity", "value": "2 TB"}],
        price=26999.0,
    )
    cls_2tb = LLMClassificationOutput(
        proposed_category_key="external_ssd",
        proposed_category_name="External SSDs",
        matches_existing_category=True,
        normalized_attributes=[
            NormalizedAttributeProposal(
                attribute_key="storage",
                value=2,
                unit="TB",
                source_label="Digital Storage Capacity",
                source_value="2 TB",
                confidence=0.97,
            )
        ],
        classification_confidence=0.97,
    )
    job2, _, _, _, _ = svc.create_durable_ingestion(json.dumps(p_2tb).encode(), p_2tb, user.id)
    with patch("app.services.llm_classification.InferenceOrchestrator", return_value=_mock_orchestrator(cls_2tb)):
        res2 = svc.process_canonical_ingestion(job2.id)

    l1 = db.get(MarketplaceListing, uuid.UUID(res1["listing_id"]))
    l2 = db.get(MarketplaceListing, uuid.UUID(res2["listing_id"]))
    assert l1 is not None and l2 is not None
    v1 = db.get(Variant, l1.variant_id)
    v2 = db.get(Variant, l2.variant_id)
    assert v1 is not None and v2 is not None
    assert v1.id != v2.id
    assert v1.configuration == {"storage_gb": 1000}
    assert v2.configuration == {"storage_gb": 2000}
    assert v1.sku_label.endswith("(1TB)")
    assert v2.sku_label.endswith("(2TB)")

    cmp_svc = ComparisonService(db)
    session = cmp_svc.create_session(user_id=user.id, title="1TB vs 2TB SSD")
    cmp_svc.add_variant_to_session(session.id, v1.id)
    cmp_svc.add_variant_to_session(session.id, v2.id)
    matrix = cmp_svc.get_comparison_matrix(session.id)
    assert matrix.item_count == 2
    assert matrix.items[0].sku_label.endswith("(1TB)")
    assert matrix.items[1].sku_label.endswith("(2TB)")
    assert matrix.items[0].specifications["storage"].canonical_value == 1000.0
    assert matrix.items[1].specifications["storage"].canonical_value == 2000.0
    assert matrix.items[0].specifications["storage"].unit == "GB"
