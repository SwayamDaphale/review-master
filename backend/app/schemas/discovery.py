"""Pydantic v2 schemas for Phase 2 live product discovery and ranked recommendations."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.recommendation import HardConstraint, SoftPreference


class DiscoveryRequest(BaseModel):
    """Input payload for live external product discovery."""

    query: str = Field(min_length=3, max_length=1000)
    category_hint: str | None = Field(default=None, max_length=64)
    marketplace: str | None = Field(default=None, max_length=64)
    region: str | None = Field(default=None, max_length=16)
    max_results: int = Field(default=5, ge=1, le=10)


class ParsedDiscoveryIntent(BaseModel):
    """Structured shopping intent extracted from the user's natural-language request."""

    raw_query: str
    category_key: str
    marketplace: str = "amazon.in"
    region: str = "IN"
    budget_max: float | None = None
    budget_currency: str = "INR"
    intended_use: str | None = None
    hard_constraints: list[HardConstraint] = Field(default_factory=list)
    soft_preferences: list[SoftPreference] = Field(default_factory=list)
    ambiguities: list[str] = Field(default_factory=list)


class DiscoveryCandidate(BaseModel):
    """Temporary normalized candidate retrieved from an external search provider."""

    candidate_id: str
    title: str
    brand: str | None = None
    marketplace: str = "amazon.in"
    listing_id: str | None = None
    source_url: str
    variant_label: str | None = None
    variant_state: Literal["resolved", "unresolved"] = "unresolved"
    capacity_gb: float | None = None
    observed_price: float | None = None
    currency: str | None = None
    price_status: Literal["confirmed", "uncertain", "missing", "stale"] = "missing"
    availability: str | None = None
    observed_at: datetime | None = None
    specs: dict[str, Any] = Field(default_factory=dict)
    caveats: list[str] = Field(default_factory=list)


class LLMRankedCandidate(BaseModel):
    """Single candidate ranking entry produced by the LLM."""

    candidate_id: str
    why_it_fits: str
    tradeoff_or_missing: str | None = None


class LLMDiscoveryRankingOutput(BaseModel):
    """Structured LLM output for ranking eligible discovery candidates."""

    ranked_candidates: list[LLMRankedCandidate] = Field(default_factory=list)


class DiscoveryShortlistItem(BaseModel):
    """Final validated shortlist item combining backend facts with LLM explanation."""

    candidate_id: str
    rank: int
    product_name: str
    variant_label: str | None = None
    variant_state: Literal["resolved", "unresolved"]
    listing_id: str | None = None
    observed_price: float | None = None
    currency: str | None = None
    price_status: Literal["confirmed", "uncertain", "missing", "stale"]
    source_url: str
    availability: str | None = None
    observed_at: datetime | None = None
    why_it_fits: str
    tradeoff_or_missing: str | None = None
    caveats: list[str] = Field(default_factory=list)


class DiscoveryResponse(BaseModel):
    """Response contract for live product discovery."""

    status: Literal["success", "partial_no_llm", "empty", "provider_error"]
    intent: ParsedDiscoveryIntent
    shortlist: list[DiscoveryShortlistItem] = Field(default_factory=list)
    excluded_count: int = 0
    exclusion_reasons: list[str] = Field(default_factory=list)
    ai_ranking_available: bool = True
    message: str | None = None
    provider: str | None = None

