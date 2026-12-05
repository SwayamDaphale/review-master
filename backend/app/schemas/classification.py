"""Pydantic schemas for LLM-assisted listing classification and dynamic attribute normalization."""

import uuid
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class RawSpecPair(BaseModel):
    """Observed label/value specification pair from a marketplace listing."""

    label: str = Field(min_length=1, max_length=256)
    value: str = Field(max_length=2000)


class ListingClassificationRequest(BaseModel):
    """Input payload containing strictly page-visible marketplace listing facts."""

    title: str = Field(min_length=1, max_length=1000)
    asin: str | None = Field(default=None, max_length=64)
    marketplace: str = Field(default="amazon.in", max_length=64)
    selected_variant: str | None = Field(default=None, max_length=512)
    specifications: list[RawSpecPair] = Field(default_factory=list)
    description: str | None = Field(default=None, max_length=4000)
    price_amount: float | None = Field(default=None, ge=0)
    currency: str | None = Field(default="INR", max_length=16)
    availability: str | None = Field(default=None, max_length=64)
    rating: float | None = Field(default=None, ge=0, le=5)
    review_count: int | None = Field(default=None, ge=0)
    category_hint: str | None = Field(default=None, max_length=64)


class NormalizedAttributeProposal(BaseModel):
    """Attribute normalized against existing schema or proposed schema with source provenance."""

    model_config = ConfigDict(extra="ignore")

    attribute_key: str = Field(min_length=1, max_length=64)
    value: str | float | int | bool
    unit: str | None = None
    source_label: str = Field(min_length=1)
    source_value: str
    confidence: float = Field(default=0.8, ge=0.0, le=1.0)
    matches_existing_schema: bool = True


class ObservedUnmappedAttribute(BaseModel):
    """Observed marketplace attribute that does not fit the current schema."""

    model_config = ConfigDict(extra="ignore")

    source_label: str
    source_value: str
    reason: str | None = None


class ProposedAttributeDefinition(BaseModel):
    """Candidate attribute definition proposed for human review before catalog creation."""

    model_config = ConfigDict(extra="ignore")

    key: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=128)
    data_type: Literal["string", "numeric", "boolean", "json"] = "string"
    unit: str | None = Field(default=None, max_length=32)
    canonical_unit: str | None = Field(default=None, max_length=32)
    is_required: bool = False
    reason: str | None = None


class LLMClassificationOutput(BaseModel):
    """Strict typed schema validated against raw LLM classification output."""

    model_config = ConfigDict(extra="ignore")

    proposed_category_key: str = Field(min_length=1, max_length=64)
    proposed_category_name: str = Field(min_length=1, max_length=128)
    matches_existing_category: bool = True
    normalized_attributes: list[NormalizedAttributeProposal] = Field(default_factory=list)
    unmapped_observed_attributes: list[ObservedUnmappedAttribute] = Field(default_factory=list)
    proposed_attribute_definitions: list[ProposedAttributeDefinition] = Field(default_factory=list)
    missing_or_ambiguous_fields: list[str] = Field(default_factory=list)
    classification_confidence: float = Field(default=0.8, ge=0.0, le=1.0)


class ListingClassificationResponse(BaseModel):
    """API response for listing classification, separating observed facts from model proposals."""

    status: Literal["classified", "needs_review", "failed", "timeout"]
    proposed_category_key: str | None = None
    proposed_category_name: str | None = None
    matches_existing_category: bool = False
    matched_category_id: uuid.UUID | None = None
    normalized_attributes: list[NormalizedAttributeProposal] = Field(default_factory=list)
    unmapped_observed_attributes: list[ObservedUnmappedAttribute] = Field(default_factory=list)
    proposed_attribute_definitions: list[ProposedAttributeDefinition] = Field(default_factory=list)
    missing_or_ambiguous_fields: list[str] = Field(default_factory=list)
    classification_confidence: float = 0.0
    review_queue_id: uuid.UUID | None = None
    provider: str | None = None
    model: str | None = None
    error_detail: str | None = None
    observed_facts: dict[str, Any] = Field(default_factory=dict)


class ClassificationReviewApproveRequest(BaseModel):
    """Admin approval payload to persist proposed category and/or attribute definitions."""

    reason: str = Field(min_length=3, max_length=1000)
    category_key: str | None = Field(default=None, max_length=64)
    category_name: str | None = Field(default=None, max_length=128)
    approved_attributes: list[ProposedAttributeDefinition] | None = None

