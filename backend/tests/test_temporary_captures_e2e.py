"""End-to-end tests for temporary shopper captures: zero catalog writes, Karbonn Rebel PRO, expiry, retry, and ownership."""

import asyncio
import hashlib
import json
import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.auth import AuthenticatedUser
from app.db.base import Base
from app.models.attribute import AttributeDefinition
from app.models.capture import TemporaryCapture
from app.models.category import Category
from app.models.extraction import ExtractionRecord, IngestionJob
from app.models.identity import User
from app.models.identity_mapping import IdentityReviewQueue
from app.models.listing import MarketplaceListing
from app.models.offer import SellerOffer
from app.models.product import Product
from app.models.variant import Variant
from app.schemas.chat import ChatSendRequest
from app.schemas.classification import (
    LLMClassificationOutput,
    NormalizedAttributeProposal,
    ObservedUnmappedAttribute,
)
from app.schemas.verdict import ComparisonVerdictRequest, LLMVerdictOutput, LLMVerdictReason
from app.services.chat_service import ChatService
from app.services.comparison_service import ComparisonService
from app.services.llm.base import ProviderUsage, StructuredOutputResult, TextOutputResult
from app.services.temporary_capture_service import TemporaryCaptureService
from app.services.verdict_service import VerdictService


class InMemorySnapshotStorage:
    """In-memory S3 replacement verifying private snapshot storage and deletion."""

    def __init__(self):
        self.objects: dict[str, bytes] = {}

    def store_evidence(self, content_bytes: bytes, *, custom_key: str | None = None, content_type: str = "application/json"):
        key = custom_key or f"captures/test/{uuid.uuid4()}.json"
        self.objects[key] = content_bytes
        return key, hashlib.sha256(content_bytes).hexdigest(), len(content_bytes)

    def retrieve_evidence(self, object_key: str, expected_sha256: str | None = None):
        if object_key not in self.objects:
            from app.services.evidence_storage import EvidenceNotFoundError
            raise EvidenceNotFoundError(f"Missing {object_key}")
        data = self.objects[object_key]
        digest = hashlib.sha256(data).hexdigest()
        if expected_sha256 and digest != expected_sha256:
            raise ValueError("Digest mismatch")
        return data, "application/json", digest

    def delete_object(self, object_key: str) -> bool:
        return self.objects.pop(object_key, None) is not None


@pytest.fixture
def env():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    db = SessionLocal()
    storage = InMemorySnapshotStorage()
    with patch("app.services.temporary_capture_service.EvidenceStorageService", return_value=storage):
        yield db, storage
    db.close()


def _mock_cls_orchestrator(output: LLMClassificationOutput | Exception):
    orch = MagicMock()
    if isinstance(output, Exception):
        orch.generate_structured = AsyncMock(side_effect=output)
    else:
        orch.generate_structured = AsyncMock(
            return_value=StructuredOutputResult(
                data=output,
                provider="groq",
                model="qwen/qwen3.8-27b",
                raw_response=output.model_dump_json(),
                usage=ProviderUsage(prompt_tokens=10, completion_tokens=10, total_tokens=20),
            )
        )
    return orch


def _make_payload(asin: str, title: str, brand: str, model: str | None, variant_hint: str | None, specs: list[dict], price: float | None):
    return {
        "contract": {
            "contract_type": "generalized_extraction",
            "schema_version": "1.0",
            "record_id": str(uuid.uuid4()),
            "captured_at": "2026-12-05T10:00:00Z",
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
            "raw_price_text": f"₹{price}" if price is not None else None,
            "raw_rating_text": "4.0 out of 5 stars",
            "raw_review_count_text": "50 ratings",
            "raw_availability_text": "In stock." if price is not None else "Currently unavailable.",
            "specifications": specs,
        },
        "extracted_data": {
            "price_amount": price,
            "currency": "INR" if price is not None else None,
            "rating": 4.0,
            "review_count": 50,
            "availability": "in_stock" if price is not None else "out_of_stock",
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


def test_karbonn_rebel_pro_processes_without_admin_approval_or_catalog_writes(env):
    """Regression: Karbonn Rebel PRO (unfamiliar/missing model number) becomes ready with zero catalog writes."""
    db, storage = env
    user = User(id=uuid.uuid4(), email="shopper@example.com", password_hash="pw")
    db.add(user)
    db.commit()
    auth_user = AuthenticatedUser(id=str(user.id), email=user.email, roles={"consumer"})

    payload = _make_payload(
        asin="B0KARBONN1",
        title="Karbonn Rebel PRO Feature Phone Dual SIM",
        brand="Karbonn",
        model=None,
        variant_hint=None,
        specs=[
            {"section": "technical_details", "label": "Battery", "value": "1800 mAh"},
            {"section": "technical_details", "label": "Display", "value": "2.4 inch"},
        ],
        price=1499.0,
    )
    raw_bytes = json.dumps(payload).encode("utf-8")

    svc = TemporaryCaptureService(db, storage=storage)
    cap, job, _, _, _ = svc.create_capture_ingestion(raw_bytes=raw_bytes, payload_dict=payload, user_id=user.id)

    # Verify raw payload is in S3, NOT duplicated in IngestionJob.payload
    assert cap.snapshot_object_key in storage.objects
    assert "raw_evidence" not in json.dumps(job.payload)

    cls_out = LLMClassificationOutput(
        proposed_category_key="feature_phone",
        proposed_category_name="Feature Phones",
        matches_existing_category=False,
        unmapped_observed_attributes=[
            ObservedUnmappedAttribute(source_label="Battery", source_value="1800 mAh", reason="Unfamiliar category"),
            ObservedUnmappedAttribute(source_label="Display", source_value="2.4 inch", reason="Unfamiliar category"),
        ],
        classification_confidence=0.88,
    )
    with patch("app.services.llm_classification.InferenceOrchestrator", return_value=_mock_cls_orchestrator(cls_out)):
        res = svc.process_capture(job.id)

    assert res["status"] == "ready"
    assert res["classification_status"] == "unfamiliar_category"

    # Zero permanent catalog or review queue rows created
    assert db.execute(select(func.count(Product.id))).scalar() == 0
    assert db.execute(select(func.count(Variant.id))).scalar() == 0
    assert db.execute(select(func.count(Category.id))).scalar() == 0
    assert db.execute(select(func.count(AttributeDefinition.id))).scalar() == 0
    assert db.execute(select(func.count(MarketplaceListing.id))).scalar() == 0
    assert db.execute(select(func.count(SellerOffer.id))).scalar() == 0
    assert db.execute(select(func.count(ExtractionRecord.id))).scalar() == 0
    assert db.execute(select(func.count(IdentityReviewQueue.id))).scalar() == 0

    detail = svc.get_capture_detail(cap.id, auth_user)
    assert detail.status == "ready"
    assert len(detail.specs) == 2
    assert len(detail.uncertainties) >= 1


def test_two_captures_compare_verdict_ask_ai_ownership_and_expiry(env):
    """Two captures flow through compare -> verdict -> Ask AI, enforce ownership, and handle expiry."""
    db, storage = env
    owner = User(id=uuid.uuid4(), email="owner@example.com", password_hash="pw")
    other = User(id=uuid.uuid4(), email="other@example.com", password_hash="pw")
    db.add_all([owner, other])
    db.commit()
    auth_owner = AuthenticatedUser(id=str(owner.id), email=owner.email, roles={"consumer"})
    auth_other = AuthenticatedUser(id=str(other.id), email=other.email, roles={"consumer"})

    svc = TemporaryCaptureService(db, storage=storage)
    p1 = _make_payload("B0SSD1", "SanDisk 1TB Portable SSD", "SanDisk", "Portable SSD", "1TB", [{"section": "tech", "label": "Capacity", "value": "1 TB"}], 7499.0)
    p2 = _make_payload("B0SSD2", "SanDisk 2TB Portable SSD", "SanDisk", "Portable SSD", "2TB", [{"section": "tech", "label": "Capacity", "value": "2 TB"}], 13999.0)

    c1, j1, _, _, _ = svc.create_capture_ingestion(raw_bytes=json.dumps(p1).encode(), payload_dict=p1, user_id=owner.id)
    c2, j2, _, _, _ = svc.create_capture_ingestion(raw_bytes=json.dumps(p2).encode(), payload_dict=p2, user_id=owner.id)

    cls1 = LLMClassificationOutput(
        proposed_category_key="external_ssd",
        proposed_category_name="External SSDs",
        matches_existing_category=False,
        normalized_attributes=[NormalizedAttributeProposal(attribute_key="storage", value=1000, unit="GB", source_label="Capacity", source_value="1 TB", confidence=0.95)],
        classification_confidence=0.95,
    )
    cls2 = LLMClassificationOutput(
        proposed_category_key="external_ssd",
        proposed_category_name="External SSDs",
        matches_existing_category=False,
        normalized_attributes=[NormalizedAttributeProposal(attribute_key="storage", value=2000, unit="GB", source_label="Capacity", source_value="2 TB", confidence=0.95)],
        classification_confidence=0.95,
    )
    with patch("app.services.llm_classification.InferenceOrchestrator", return_value=_mock_cls_orchestrator(cls1)):
        svc.process_capture(j1.id)
    with patch("app.services.llm_classification.InferenceOrchestrator", return_value=_mock_cls_orchestrator(cls2)):
        svc.process_capture(j2.id)

    # Cross-account access rejected
    with pytest.raises(HTTPException) as exc:
        svc.get_capture_detail(c1.id, auth_other)
    assert exc.value.status_code == 403

    # Add captures to comparison session
    cmp_svc = ComparisonService(db)
    session = cmp_svc.create_session(user_id=owner.id, title="SSD Captures")
    cmp_svc.add_capture_to_session(session.id, c1.id)
    cmp_svc.add_capture_to_session(session.id, c2.id)

    matrix = cmp_svc.get_comparison_matrix(session.id)
    assert matrix.item_count == 2
    assert matrix.items[0].capture_id == c1.id
    assert matrix.items[1].capture_id == c2.id

    # Verdict on temporary captures
    v_out = LLMVerdictOutput(
        outcome="winner",
        recommended_variant_id=str(c1.id),
        headline="1TB fits under ₹8,000.",
        reasons=[LLMVerdictReason(claim="Lower price", variant_id=str(c1.id), fact_key="offer.current_price", claimed_numeric_value=7499.0)],
        main_tradeoff="2TB has double capacity.",
    )
    verdict = asyncio.run(VerdictService(db, orchestrator=_mock_cls_orchestrator(v_out)).generate_verdict(session.id, ComparisonVerdictRequest()))
    assert verdict.status == "ready"
    assert verdict.recommended_variant_id == c1.id

    # Ask AI follow-up
    text_orch = MagicMock()
    text_orch.generate_text = AsyncMock(return_value=TextOutputResult(text="The second one is 2TB at ₹13,999.", provider="groq", model="qwen", usage=ProviderUsage()))
    chat_res = asyncio.run(ChatService(db, orchestrator=text_orch).send_message(ChatSendRequest(message="What about the second one?", mode="comparison", comparison_session_id=session.id), auth_owner))
    assert "2TB" in chat_res.assistant_message.content

    # Expiry check: expire c1
    c1.expires_at = datetime.now(UTC) - timedelta(hours=1)
    db.commit()
    expired_detail = svc.get_capture_detail(c1.id, auth_owner)
    assert expired_detail.status == "expired"

    # Chat asks for fresh capture instead of reconstructing facts, naming the expired product
    expired_chat = asyncio.run(ChatService(db, orchestrator=text_orch).send_message(ChatSendRequest(conversation_id=chat_res.conversation.id, message="Compare their prices again", mode="comparison", comparison_session_id=session.id), auth_owner))
    assert "expired" in expired_chat.assistant_message.content.lower()
    assert "1tb" in expired_chat.assistant_message.content.lower()

    # Dry-run cleanup report & actual cleanup
    report = TemporaryCaptureService.generate_cleanup_report(db)
    assert report.dry_run is True
    assert report.expired_captures_count == 1
    assert c1.id in report.expired_capture_ids

    deleted = svc.cleanup_expired_captures()
    assert deleted == 1
    assert c1.snapshot_object_key not in storage.objects


def test_failed_classification_preserves_capture_and_retries(env):
    """Failed classification keeps raw snapshot in S3 and retry recovers it."""
    db, storage = env
    user = User(id=uuid.uuid4(), email="retry@example.com", password_hash="pw")
    db.add(user)
    db.commit()
    auth_user = AuthenticatedUser(id=str(user.id), email=user.email, roles={"consumer"})

    payload = _make_payload("B0RETRY1", "Samsung T7 1TB SSD", "Samsung", "T7", "1TB", [{"section": "tech", "label": "Capacity", "value": "1 TB"}], 8999.0)
    svc = TemporaryCaptureService(db, storage=storage)
    cap, job, _, _, _ = svc.create_capture_ingestion(raw_bytes=json.dumps(payload).encode(), payload_dict=payload, user_id=user.id)

    with patch("app.services.llm_classification.InferenceOrchestrator", return_value=_mock_cls_orchestrator(TimeoutError("LLM timeout"))):
        fail_res = svc.process_capture(job.id)
    assert fail_res["status"] == "classification_failed"
    assert cap.snapshot_object_key in storage.objects

    ok_out = LLMClassificationOutput(
        proposed_category_key="external_ssd",
        proposed_category_name="External SSDs",
        matches_existing_category=False,
        normalized_attributes=[NormalizedAttributeProposal(attribute_key="storage", value=1000, unit="GB", source_label="Capacity", source_value="1 TB", confidence=0.95)],
        classification_confidence=0.95,
    )
    with patch("app.services.llm_classification.InferenceOrchestrator", return_value=_mock_cls_orchestrator(ok_out)):
        retried = svc.retry_capture(cap.id, auth_user)
    assert retried.status == "ready"
    assert len(retried.specs) == 1


def test_ten_capture_display_limit_cross_category_rejection_uncategorized_and_account_isolation(env):
    """10-item limit does not delete >10 captures, cross-category is rejected, uncategorized opens, 2nd account isolated."""
    db, storage = env
    owner = User(id=uuid.uuid4(), email="owner10@example.com", password_hash="pw")
    other = User(id=uuid.uuid4(), email="other10@example.com", password_hash="pw")
    db.add_all([owner, other])
    db.commit()
    auth_owner = AuthenticatedUser(id=str(owner.id), email=owner.email, roles={"consumer"})
    auth_other = AuthenticatedUser(id=str(other.id), email=other.email, roles={"consumer"})

    svc = TemporaryCaptureService(db, storage=storage)
    base_time = datetime.now(UTC) - timedelta(hours=12)
    created_caps = []
    for i in range(12):
        p = _make_payload(f"B0CAP{i:05d}", f"Product {i}", "Brand", f"Model {i}", f"{i}TB", [], 5000.0 + i)
        cap, _, _, _, _ = svc.create_capture_ingestion(raw_bytes=json.dumps(p).encode(), payload_dict=p, user_id=owner.id)
        cap.status = "ready"
        cap.category_key = "external_ssd" if i < 10 else ("smartphone" if i == 10 else "pending")
        cap.created_at = base_time + timedelta(minutes=i)
        created_caps.append(cap)
    db.commit()

    # 1. Display limit returns 10 newest, while all 12 remain in DB & S3
    listed = svc.list_user_captures(auth_owner, limit=10)
    assert len(listed) == 10
    assert listed[0].id == created_caps[11].id
    assert db.execute(select(func.count(TemporaryCapture.id)).where(TemporaryCapture.user_id == owner.id)).scalar() == 12
    assert len(storage.objects) == 12

    # 2. Second account sees 0 captures and gets 403 on owner's capture
    assert svc.list_user_captures(auth_other, limit=10) == []
    with pytest.raises(HTTPException) as exc:
        svc.get_capture_detail(created_caps[0].id, auth_other)
    assert exc.value.status_code == 403

    # 3. Uncategorized capture ('pending') can still be opened
    uncat_detail = svc.get_capture_detail(created_caps[11].id, auth_owner)
    assert uncat_detail.category_key == "pending"

    # 4. Cross-category capture addition (external_ssd vs smartphone) is rejected
    from app.repositories.comparison_repository import ComparisonValidationError

    cmp_svc = ComparisonService(db)
    session = cmp_svc.create_session(user_id=owner.id, title="Compat Check")
    cmp_svc.add_capture_to_session(session.id, created_caps[0].id)  # external_ssd
    with pytest.raises(ComparisonValidationError, match="Cross-category"):
        cmp_svc.add_capture_to_session(session.id, created_caps[10].id)  # smartphone


