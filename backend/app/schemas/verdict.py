"""Pydantic v2 schemas for Phase 3 comparison verdicts."""

import uuid
from typing import Literal

from pydantic import BaseModel, Field


class ComparisonVerdictRequest(BaseModel):
    """Optional shopper use case and priorities for generating a comparison verdict."""

    use_case: str | None = Field(default=None, max_length=300)
    priorities: list[str] = Field(default_factory=list, max_length=5)


class LLMVerdictReason(BaseModel):
    """Single evidence-linked reason returned by the LLM."""

    claim: str
    variant_id: str
    fact_key: str
    claimed_numeric_value: float | None = None


class LLMVerdictOutput(BaseModel):
    """Structured LLM output for comparison verdict generation."""

    outcome: Literal["winner", "no_clear_winner"]
    recommended_variant_id: str | None = None
    headline: str
    assumptions: list[str] = Field(default_factory=list)
    reasons: list[LLMVerdictReason] = Field(default_factory=list)
    main_tradeoff: str
    alternative_variant_id: str | None = None
    missing_or_conflicting_evidence: list[str] = Field(default_factory=list)


class VerdictReason(BaseModel):
    """Validated verdict reason anchored to an exact server-side fact."""

    claim: str
    variant_id: uuid.UUID
    fact_key: str
    fact_label: str
    exact_value: str
    source_reference: str | None = None


class DerivedVariantMetrics(BaseModel):
    """Deterministically computed comparison metrics (e.g. price per TB)."""

    variant_id: uuid.UUID
    sku_label: str
    capacity_gb: float | None = None
    inr_per_tb: float | None = None
    price_status: Literal["fresh", "stale", "missing"] = "missing"


class ComparisonVerdictResponse(BaseModel):
    """Validated qualitative verdict for an authorized comparison session."""

    session_id: uuid.UUID
    status: Literal["ready", "no_clear_winner", "unavailable"]
    recommended_variant_id: uuid.UUID | None = None
    recommended_sku_label: str | None = None
    headline: str
    use_case: str | None = None
    priorities: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    reasons: list[VerdictReason] = Field(default_factory=list)
    main_tradeoff: str | None = None
    alternative_variant_id: uuid.UUID | None = None
    missing_or_conflicting_evidence: list[str] = Field(default_factory=list)
    derived_metrics: list[DerivedVariantMetrics] = Field(default_factory=list)
    error_detail: str | None = None

