"""Temporary shopper capture service: private S3 snapshots, on-demand classification, zero catalog writes."""

import hashlib
import json
import logging
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.contracts.extraction.registry import contract_registry
from app.core.auth import AuthenticatedUser
from app.core.config import settings
from app.db.base import utc_now
from app.models.capture import TemporaryCapture
from app.models.extraction import ExtractionRecord, IngestionJob
from app.models.product import Product
from app.models.variant import Variant
from app.schemas.capture import (
    CaptureCleanupReportResponse,
    CaptureDetailResponse,
    CaptureSpecItemSchema,
    CaptureSummarySchema,
)
from app.schemas.classification import ListingClassificationRequest, RawSpecPair
from app.services.evidence_storage import EvidenceNotFoundError, EvidenceStorageService
from app.services.llm_classification import ListingClassificationService

logger = logging.getLogger("review_master.services.temporary_capture")


def _parse_user_uuid(user_id: uuid.UUID | str | None) -> uuid.UUID | None:
    if isinstance(user_id, uuid.UUID):
        return user_id
    if isinstance(user_id, str):
        try:
            return uuid.UUID(user_id)
        except ValueError:
            return None
    return None


class TemporaryCaptureService:
    """Manages private temporary shopper captures without touching the shared catalog."""

    def __init__(self, db: Session, storage: EvidenceStorageService | None = None):
        self.db = db
        self.storage = storage or EvidenceStorageService()

    def create_capture_ingestion(
        self,
        *,
        raw_bytes: bytes,
        payload_dict: dict[str, Any],
        user_id: uuid.UUID | str | None,
        idempotency_key_header: str | None = None,
    ) -> tuple[TemporaryCapture, IngestionJob, str, str, bool]:
        """Validate extraction, save private S3 snapshot, and create operational job/capture metadata."""
        sha256_digest = hashlib.sha256(raw_bytes).hexdigest()
        _adapter, contract_name, schema_version = contract_registry.resolve_and_validate(payload_dict)

        user_uuid = _parse_user_uuid(user_id)
        effective_key = idempotency_key_header or f"cap:{user_uuid or 'anon'}:{sha256_digest}"

        existing_job = self.db.execute(
            select(IngestionJob).where(IngestionJob.idempotency_key == effective_key)
        ).scalar_one_or_none()
        if existing_job:
            cap_id_str = (existing_job.payload or {}).get("capture_id")
            existing_cap = (
                self.db.get(TemporaryCapture, uuid.UUID(cap_id_str))
                if cap_id_str
                else None
            )
            if existing_cap and existing_cap.expires_at.replace(tzinfo=UTC) > utc_now():
                return existing_cap, existing_job, contract_name, schema_version, True

        src = payload_dict.get("source") or {}
        if contract_name == "smartphone_extraction":
            norm = payload_dict.get("normalized") or {}
            marketplace = str(src.get("marketplace") or "amazon.in")
            external_id = src.get("asin")
            source_url = str(src.get("product_url") or "")
            title = str((payload_dict.get("raw_extraction") or {}).get("title") or norm.get("model_name") or "Captured Product")
            brand = norm.get("brand")
            ram = norm.get("ram_gb")
            sto = norm.get("storage_gb")
            parts = [f"{ram}GB RAM" if ram else None, f"{sto}GB" if sto else None]
            variant_label = " / ".join(p for p in parts if p) or None
            price_val = norm.get("price_amount")
            currency = norm.get("currency") or "INR"
        else:
            ctx = payload_dict.get("product_context") or {}
            raw_ev = payload_dict.get("raw_evidence") or {}
            obs = payload_dict.get("extracted_data") or {}
            marketplace = str(src.get("marketplace") or "amazon.in")
            external_id = ctx.get("external_id")
            source_url = str(src.get("product_url") or "")
            title = str(raw_ev.get("title") or src.get("page_title") or ctx.get("model_hint") or "Captured Product")
            brand = ctx.get("brand_hint")
            variant_label = ctx.get("variant_hint")
            price_val = obs.get("price_amount")
            currency = obs.get("currency") or "INR"

        capture_id = uuid.uuid4()
        owner_prefix = str(user_uuid) if user_uuid else "unclaimed"
        snapshot_key = f"captures/{owner_prefix}/{capture_id}/snapshot.json"

        snapshot_doc = {
            "capture_id": str(capture_id),
            "contract_type": contract_name,
            "schema_version": schema_version,
            "captured_at": utc_now().isoformat(),
            "raw_payload": payload_dict,
            "processed": None,
        }
        snapshot_bytes = json.dumps(snapshot_doc, ensure_ascii=False).encode("utf-8")
        stored_key, snap_sha, _ = self.storage.store_evidence(
            snapshot_bytes,
            custom_key=snapshot_key,
            content_type="application/json",
        )

        retention_days = max(1, int(settings.CAPTURE_RETENTION_DAYS))
        expires_at = utc_now() + timedelta(days=retention_days)

        capture = TemporaryCapture(
            id=capture_id,
            user_id=user_uuid,
            marketplace=marketplace[:64],
            external_id=str(external_id)[:64] if external_id else None,
            source_url=source_url[:1024],
            title=title[:512],
            brand=str(brand)[:255] if brand else None,
            variant_label=str(variant_label)[:255] if variant_label else None,
            category_key="pending",
            price_amount=Decimal(str(price_val)) if price_val is not None else None,
            currency=str(currency)[:16] if currency else "INR",
            status="processing",
            snapshot_object_key=stored_key,
            snapshot_sha256=snap_sha,
            expires_at=expires_at,
        )
        self.db.add(capture)
        self.db.flush()

        # Store ONLY operational references in IngestionJob (no raw or normalized product payload)
        job = IngestionJob(
            idempotency_key=f"{effective_key}:{capture_id.hex[:8]}" if existing_job else effective_key,
            job_type="temporary_capture",
            status="pending",
            record_id=str(capture_id),
            payload={
                "capture_id": str(capture_id),
                "user_id": str(user_uuid) if user_uuid else None,
                "storage_object_key": stored_key,
                "payload_sha256": snap_sha,
                "contract_type": contract_name,
                "schema_version": schema_version,
            },
        )
        self.db.add(job)
        self.db.flush()

        capture.ingestion_job_id = job.id
        self.db.commit()
        return capture, job, contract_name, schema_version, False

    def process_capture(self, job_id: uuid.UUID) -> dict[str, Any]:
        """Process a temporary capture from S3 without writing any shared-catalog or review rows."""
        job = self.db.get(IngestionJob, job_id)
        if not job:
            raise ValueError(f"Ingestion job '{job_id}' not found.")

        cap_id_str = (job.payload or {}).get("capture_id") or job.record_id
        capture = self.db.get(TemporaryCapture, uuid.UUID(str(cap_id_str)))
        if not capture:
            raise ValueError(f"TemporaryCapture '{cap_id_str}' not found.")

        raw_bytes, _, _ = self.storage.retrieve_evidence(
            capture.snapshot_object_key,
            expected_sha256=capture.snapshot_sha256,
        )
        snapshot_doc = json.loads(raw_bytes.decode("utf-8"))
        payload_dict = snapshot_doc.get("raw_payload") or {}
        contract_type = snapshot_doc.get("contract_type") or "generalized_extraction"

        specs: list[dict[str, Any]] = []
        uncertainties: list[str] = []
        availability: str | None = None
        rating: float | None = None
        review_count: int | None = None
        observed_at_str: str | None = snapshot_doc.get("captured_at")

        if contract_type == "smartphone_extraction":
            norm = payload_dict.get("normalized") or {}
            raw_ext = payload_dict.get("raw_extraction") or {}
            availability = norm.get("availability")
            rating = norm.get("rating")
            review_count = norm.get("review_count")
            capture.category_key = "smartphone"
            capture.classification_status = "classified"
            capture.status = "ready"
            phone_fields = [
                ("ram", "RAM", norm.get("ram_gb"), "GB"),
                ("storage", "Storage", norm.get("storage_gb"), "GB"),
                ("display_size", "Display Size", norm.get("display_size_inches"), "inch"),
                ("battery_capacity", "Battery", norm.get("battery_capacity_mah"), "mAh"),
                ("processor", "Processor", norm.get("processor"), None),
                ("operating_system", "OS", norm.get("operating_system"), None),
                ("supports_5g", "5G Support", norm.get("supports_5g"), None),
            ]
            for k, lbl, val, unit in phone_fields:
                specs.append(
                    {
                        "key": k,
                        "label": lbl,
                        "value": val,
                        "raw_value": str(val) if val is not None else None,
                        "unit": unit,
                        "is_missing": val is None,
                        "source_reference": capture.source_url,
                    }
                )
            for sp in raw_ext.get("specifications") or []:
                lbl = str(sp.get("label") or "").strip()
                val = str(sp.get("value") or "").strip()
                if lbl and val and not any(s["label"].lower() == lbl.lower() for s in specs):
                    specs.append(
                        {
                            "key": lbl.lower().replace(" ", "_")[:48],
                            "label": lbl,
                            "value": val,
                            "raw_value": val,
                            "unit": None,
                            "is_missing": False,
                            "source_reference": capture.source_url,
                        }
                    )
        else:
            raw_ev = payload_dict.get("raw_evidence") or {}
            obs = payload_dict.get("extracted_data") or {}
            ctx = payload_dict.get("product_context") or {}
            availability = obs.get("availability")
            rating = obs.get("rating")
            review_count = obs.get("review_count")

            raw_specs = raw_ev.get("specifications") or []
            spec_pairs: list[RawSpecPair] = []
            for sp in raw_specs:
                lbl = str(sp.get("label") or "").strip()
                val = str(sp.get("value") or "").strip()
                if lbl and val:
                    spec_pairs.append(RawSpecPair(label=lbl[:256], value=val[:2000]))

            cls_req = ListingClassificationRequest(
                title=capture.title[:1000],
                asin=capture.external_id,
                marketplace=capture.marketplace,
                selected_variant=capture.variant_label,
                specifications=spec_pairs,
                price_amount=float(capture.price_amount) if capture.price_amount is not None else None,
                currency=capture.currency,
                availability=availability,
                rating=rating,
                review_count=review_count,
                category_hint=None if ctx.get("category") in (None, "pending", "unknown", "") else str(ctx.get("category")),
            )

            cls_res = ListingClassificationService(self.db).classify_listing(
                cls_req,
                record_id=str(capture.id),
                queue_commit=False,
                skip_review_queue=True,
            )

            if cls_res.status in ("failed", "timeout"):
                capture.status = "classification_failed"
                capture.classification_status = cls_res.status
                capture.error_message = cls_res.error_detail or "Classification failed. Retry when ready."
                self.db.commit()
                return {
                    "capture_id": str(capture.id),
                    "status": capture.status,
                    "classification_status": capture.classification_status,
                    "error": capture.error_message,
                }

            # Even for unfamiliar categories, optional specs, or missing model numbers, keep usable!
            capture.category_key = (cls_res.proposed_category_key or "general")[:64]
            capture.classification_status = (
                "classified" if cls_res.matches_existing_category else "unfamiliar_category"
            )
            capture.status = "ready"
            capture.error_message = None

            if not cls_res.matches_existing_category:
                uncertainties.append(
                    f"Category '{cls_res.proposed_category_name or capture.category_key}' is not in the shared rubric; showing sourced listing specs."
                )
            if cls_res.missing_or_ambiguous_fields:
                uncertainties.extend(cls_res.missing_or_ambiguous_fields[:6])

            seen_keys: set[str] = set()
            for prop in cls_res.normalized_attributes:
                seen_keys.add(prop.attribute_key)
                specs.append(
                    {
                        "key": prop.attribute_key,
                        "label": prop.source_label or prop.attribute_key.replace("_", " ").title(),
                        "value": prop.value,
                        "raw_value": prop.source_value,
                        "unit": prop.unit,
                        "is_missing": False,
                        "source_reference": capture.source_url,
                    }
                )
            for unmapped in cls_res.unmapped_observed_attributes:
                k = unmapped.source_label.lower().replace(" ", "_")[:48]
                if k in seen_keys:
                    continue
                seen_keys.add(k)
                specs.append(
                    {
                        "key": k,
                        "label": unmapped.source_label,
                        "value": unmapped.source_value,
                        "raw_value": unmapped.source_value,
                        "unit": None,
                        "is_missing": False,
                        "source_reference": capture.source_url,
                    }
                )
            # Fallback: include raw extracted specs if LLM returned none
            if not specs:
                for sp in spec_pairs:
                    k = sp.label.lower().replace(" ", "_")[:48]
                    if k in seen_keys:
                        continue
                    seen_keys.add(k)
                    specs.append(
                        {
                            "key": k,
                            "label": sp.label,
                            "value": sp.value,
                            "raw_value": sp.value,
                            "unit": None,
                            "is_missing": False,
                            "source_reference": capture.source_url,
                        }
                    )

        # Persist processed facts inside the private S3 snapshot (never in DB JSON columns)
        snapshot_doc["processed"] = {
            "category_key": capture.category_key,
            "classification_status": capture.classification_status,
            "availability": availability,
            "rating": rating,
            "review_count": review_count,
            "observed_at": observed_at_str,
            "specs": specs,
            "uncertainties": uncertainties,
        }
        updated_bytes = json.dumps(snapshot_doc, ensure_ascii=False).encode("utf-8")
        stored_key, new_sha, _ = self.storage.store_evidence(
            updated_bytes,
            custom_key=capture.snapshot_object_key,
            content_type="application/json",
        )
        capture.snapshot_object_key = stored_key
        capture.snapshot_sha256 = new_sha
        self.db.commit()

        return {
            "capture_id": str(capture.id),
            "status": capture.status,
            "classification_status": capture.classification_status,
            "category_key": capture.category_key,
            "product_name": capture.title,
            "variant_label": capture.variant_label or capture.title,
            "specs_count": len(specs),
        }

    def authorize_capture(
        self, capture_id: uuid.UUID, current_user: AuthenticatedUser
    ) -> TemporaryCapture:
        capture = self.db.get(TemporaryCapture, capture_id)
        if not capture:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="This capture was not found or has expired.",
            )
        user_uuid = _parse_user_uuid(current_user.id)
        if capture.user_id is None and user_uuid is not None:
            # Bind unclaimed extension capture to the authenticated user on first open
            capture.user_id = user_uuid
            self.db.commit()
        elif capture.user_id is not None and str(capture.user_id) != current_user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Forbidden: Cannot access another account's capture.",
            )
        return capture

    @staticmethod
    def is_expired(capture: TemporaryCapture) -> bool:
        if capture.status == "expired":
            return True
        exp = capture.expires_at
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=UTC)
        return exp <= utc_now()

    def load_snapshot(self, capture: TemporaryCapture) -> dict[str, Any]:
        if self.is_expired(capture):
            raise HTTPException(
                status_code=status.HTTP_410_GONE,
                detail="This capture has expired. Please re-extract the product from Amazon India.",
            )
        try:
            raw_bytes, _, _ = self.storage.retrieve_evidence(
                capture.snapshot_object_key,
                expected_sha256=capture.snapshot_sha256,
            )
            return json.loads(raw_bytes.decode("utf-8"))
        except EvidenceNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_410_GONE,
                detail="This capture has expired. Please re-extract the product from Amazon India.",
            ) from exc

    def list_user_captures(
        self,
        current_user: AuthenticatedUser,
        *,
        limit: int = 10,
    ) -> list[CaptureSummarySchema]:
        user_uuid = _parse_user_uuid(current_user.id)
        if not user_uuid:
            return []
        now = utc_now()
        rows = (
            self.db.execute(
                select(TemporaryCapture)
                .where(
                    TemporaryCapture.user_id == user_uuid,
                    TemporaryCapture.status != "expired",
                    TemporaryCapture.expires_at > now,
                )
                .order_by(TemporaryCapture.created_at.desc())
                .limit(limit)
            )
            .scalars()
            .all()
        )
        return [
            CaptureSummarySchema(
                id=c.id,
                ingestion_job_id=c.ingestion_job_id,
                marketplace=c.marketplace,
                external_id=c.external_id,
                source_url=c.source_url,
                title=c.title,
                brand=c.brand,
                variant_label=c.variant_label,
                category_key=c.category_key,
                price_amount=float(c.price_amount) if c.price_amount is not None else None,
                currency=c.currency,
                status=c.status,  # type: ignore[arg-type]
                classification_status=c.classification_status,
                error_message=c.error_message,
                expires_at=c.expires_at,
                created_at=c.created_at,
            )
            for c in rows
        ]

    def get_capture_detail(
        self, capture_id: uuid.UUID, current_user: AuthenticatedUser
    ) -> CaptureDetailResponse:
        capture = self.authorize_capture(capture_id, current_user)
        if self.is_expired(capture):
            return CaptureDetailResponse(
                id=capture.id,
                ingestion_job_id=capture.ingestion_job_id,
                marketplace=capture.marketplace,
                external_id=capture.external_id,
                source_url=capture.source_url,
                title=capture.title,
                brand=capture.brand,
                variant_label=capture.variant_label,
                category_key=capture.category_key,
                price_amount=float(capture.price_amount) if capture.price_amount is not None else None,
                currency=capture.currency,
                status="expired",
                classification_status=capture.classification_status,
                error_message="This capture has expired. Re-extract the product on Amazon India to refresh.",
                expires_at=capture.expires_at,
                created_at=capture.created_at,
            )

        snap = self.load_snapshot(capture)
        proc = snap.get("processed") or {}
        specs = [CaptureSpecItemSchema.model_validate(s) for s in (proc.get("specs") or [])]
        obs_at = None
        if proc.get("observed_at"):
            try:
                obs_at = datetime.fromisoformat(proc["observed_at"])
            except ValueError:
                obs_at = capture.created_at

        return CaptureDetailResponse(
            id=capture.id,
            ingestion_job_id=capture.ingestion_job_id,
            marketplace=capture.marketplace,
            external_id=capture.external_id,
            source_url=capture.source_url,
            title=capture.title,
            brand=capture.brand,
            variant_label=capture.variant_label,
            category_key=capture.category_key,
            price_amount=float(capture.price_amount) if capture.price_amount is not None else None,
            currency=capture.currency,
            status=capture.status,  # type: ignore[arg-type]
            classification_status=capture.classification_status,
            error_message=capture.error_message,
            expires_at=capture.expires_at,
            created_at=capture.created_at,
            availability=proc.get("availability"),
            rating=proc.get("rating"),
            review_count=proc.get("review_count"),
            observed_at=obs_at,
            specs=specs,
            uncertainties=proc.get("uncertainties") or [],
        )

    def retry_capture(
        self, capture_id: uuid.UUID, current_user: AuthenticatedUser
    ) -> CaptureDetailResponse:
        capture = self.authorize_capture(capture_id, current_user)
        if self.is_expired(capture):
            raise HTTPException(
                status_code=status.HTTP_410_GONE,
                detail="This capture has expired. Please re-extract the product from Amazon India.",
            )
        if capture.ingestion_job_id:
            self.process_capture(capture.ingestion_job_id)
        return self.get_capture_detail(capture_id, current_user)

    @staticmethod
    def generate_cleanup_report(db: Session) -> CaptureCleanupReportResponse:
        """Dry-run report of expired temporary captures and legacy pre-existing catalog rows."""
        now = utc_now()
        expired_ids = list(
            db.execute(
                select(TemporaryCapture.id).where(
                    (TemporaryCapture.expires_at <= now) | (TemporaryCapture.status == "expired")
                )
            )
            .scalars()
            .all()
        )
        legacy_products = db.execute(select(func.count(Product.id))).scalar() or 0
        legacy_variants = db.execute(select(func.count(Variant.id))).scalar() or 0
        legacy_extractions = db.execute(select(func.count(ExtractionRecord.id))).scalar() or 0
        return CaptureCleanupReportResponse(
            dry_run=True,
            expired_captures_count=len(expired_ids),
            expired_capture_ids=expired_ids,
            legacy_products_count=int(legacy_products),
            legacy_variants_count=int(legacy_variants),
            legacy_extraction_records_count=int(legacy_extractions),
            note="Dry-run report only. No database rows or S3 objects were deleted.",
        )

    def cleanup_expired_captures(self) -> int:
        """Delete expired temporary captures and their private S3 snapshots."""
        now = utc_now()
        expired_rows = (
            self.db.execute(
                select(TemporaryCapture).where(
                    (TemporaryCapture.expires_at <= now) | (TemporaryCapture.status == "expired")
                )
            )
            .scalars()
            .all()
        )
        count = 0
        for cap in expired_rows:
            self.storage.delete_object(cap.snapshot_object_key)
            self.db.delete(cap)
            count += 1
        self.db.commit()
        return count

