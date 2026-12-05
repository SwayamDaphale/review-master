"""Pydantic v2 schemas for temporary shopper captures and cleanup reporting."""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class CaptureSpecItemSchema(BaseModel):
    """Normalized specification stored inside a temporary S3 capture snapshot."""

    key: str
    label: str
    value: Any | None = None
    raw_value: str | None = None
    unit: str | None = None
    is_missing: bool = False
    source_reference: str | None = None


class CaptureSummarySchema(BaseModel):
    """Operational summary of a shopper's temporary capture (for comparison picker & list)."""

    id: uuid.UUID
    ingestion_job_id: uuid.UUID | None = None
    marketplace: str
    external_id: str | None = None
    source_url: str
    title: str
    brand: str | None = None
    variant_label: str | None = None
    category_key: str
    price_amount: float | None = None
    currency: str | None = None
    status: Literal["processing", "ready", "classification_failed", "expired"]
    classification_status: str | None = None
    error_message: str | None = None
    expires_at: datetime
    created_at: datetime


class CaptureDetailResponse(CaptureSummarySchema):
    """Full temporary capture detail loaded from the private S3 snapshot."""

    availability: str | None = None
    rating: float | None = None
    review_count: int | None = None
    observed_at: datetime | None = None
    specs: list[CaptureSpecItemSchema] = Field(default_factory=list)
    uncertainties: list[str] = Field(default_factory=list)


class CaptureCleanupReportResponse(BaseModel):
    """Dry-run report of expired temporary captures and legacy pre-existing catalog rows."""

    dry_run: bool = True
    expired_captures_count: int = 0
    expired_capture_ids: list[uuid.UUID] = Field(default_factory=list)
    legacy_products_count: int = 0
    legacy_variants_count: int = 0
    legacy_extraction_records_count: int = 0
    note: str

