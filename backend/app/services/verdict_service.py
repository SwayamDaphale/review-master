"""Phase 3 comparison verdict service: builds qualitative, fact-validated verdicts from ComparisonFacts."""

import json
import logging
import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import settings
from app.schemas.comparison import ComparisonFactItem, ComparisonFacts
from app.schemas.verdict import (
    ComparisonVerdictRequest,
    ComparisonVerdictResponse,
    DerivedVariantMetrics,
    LLMVerdictOutput,
    VerdictReason,
)
from app.services.comparison_service import ComparisonService
from app.services.llm.orchestrator import InferenceOrchestrator

logger = logging.getLogger("review_master.services.verdict")

_CAPACITY_KEYS = ("storage", "capacity", "capacity_gb", "capacity_tb")


def _extract_capacity_gb(item: ComparisonFactItem) -> float | None:
    for key in _CAPACITY_KEYS:
        spec = item.specifications.get(key)
        if not spec or spec.is_missing or spec.canonical_value is None:
            continue
        if isinstance(spec.canonical_value, (int, float)) and not isinstance(spec.canonical_value, bool):
            val = float(spec.canonical_value)
            unit = (spec.unit or "").strip().upper()
            if unit == "TB":
                return val * 1000.0
            if unit == "MB":
                return val / 1000.0
            return val
    return None


class VerdictService:
    """Generates and strictly validates comparison verdicts against server-side ComparisonFacts."""

    def __init__(
        self,
        db: Session,
        orchestrator: InferenceOrchestrator | None = None,
    ):
        self.db = db
        self.comparison_service = ComparisonService(db)
        self.orchestrator = orchestrator or InferenceOrchestrator(
            fallback_enabled=settings.LLM_FALLBACK_ENABLED,
            max_retries=settings.LLM_MAX_RETRIES,
            timeout=settings.LLM_TIMEOUT_SECONDS,
        )

    @staticmethod
    def compute_derived_metrics(facts: ComparisonFacts) -> list[DerivedVariantMetrics]:
        """Compute deterministic derived metrics (e.g. INR per TB) from verified fresh offers."""
        metrics: list[DerivedVariantMetrics] = []
        for item in facts.items:
            cap_gb = _extract_capacity_gb(item)
            offer = item.offer
            if offer.current_price is None:
                price_status = "missing"
            elif offer.is_stale:
                price_status = "stale"
            else:
                price_status = "fresh"

            inr_per_tb: float | None = None
            if (
                price_status == "fresh"
                and offer.current_price is not None
                and (offer.currency or "INR").upper() == "INR"
                and cap_gb is not None
                and cap_gb > 0
            ):
                inr_per_tb = round(offer.current_price / (cap_gb / 1000.0), 2)

            metrics.append(
                DerivedVariantMetrics(
                    variant_id=item.variant_id,
                    sku_label=item.sku_label,
                    capacity_gb=cap_gb,
                    inr_per_tb=inr_per_tb,
                    price_status=price_status,  # type: ignore[arg-type]
                )
            )
        return metrics

    @staticmethod
    def build_fact_index(
        facts: ComparisonFacts,
        derived: list[DerivedVariantMetrics],
    ) -> dict[tuple[str, str], dict[str, Any]]:
        """Build an authoritative lookup of (variant_id, fact_key) -> verified fact details."""
        index: dict[tuple[str, str], dict[str, Any]] = {}
        derived_by_vid = {str(d.variant_id): d for d in derived}

        for item in facts.items:
            vid = str(item.variant_id)

            for key, spec in item.specifications.items():
                if spec.is_missing:
                    continue
                val = spec.canonical_value if spec.canonical_value is not None else spec.raw_value
                if val is None:
                    continue
                unit_suffix = f" {spec.unit}" if spec.unit else ""
                num_val = float(val) if isinstance(val, (int, float)) and not isinstance(val, bool) else None
                index[(vid, key)] = {
                    "label": spec.display_label,
                    "numeric": num_val,
                    "exact_value": f"{val}{unit_suffix}".strip(),
                    "source_reference": spec.source_reference,
                }

            # Only expose fresh prices as current-value facts
            if item.offer.current_price is not None and not item.offer.is_stale:
                curr = item.offer.currency or "INR"
                index[(vid, "offer.current_price")] = {
                    "label": "Observed Price",
                    "numeric": float(item.offer.current_price),
                    "exact_value": f"{curr} {item.offer.current_price:,.0f}",
                    "source_reference": item.offer.listing_url,
                }

            d_metric = derived_by_vid.get(vid)
            if d_metric and d_metric.inr_per_tb is not None:
                index[(vid, "derived.inr_per_tb")] = {
                    "label": "Price per TB",
                    "numeric": d_metric.inr_per_tb,
                    "exact_value": f"INR {d_metric.inr_per_tb:,.0f}/TB",
                    "source_reference": item.offer.listing_url,
                }

            if item.evaluation.overall_score is not None:
                index[(vid, "evaluation.overall_score")] = {
                    "label": "Review Master Score",
                    "numeric": float(item.evaluation.overall_score),
                    "exact_value": f"{item.evaluation.overall_score:.1f}/100 ({item.evaluation.confidence_state})",
                    "source_reference": None,
                }

        return index

    async def generate_verdict(
        self,
        session_id: uuid.UUID,
        request: ComparisonVerdictRequest,
    ) -> ComparisonVerdictResponse:
        """Generate and validate a qualitative verdict from authorized ComparisonFacts."""
        facts = self.comparison_service.get_comparison_facts(session_id)
        derived = self.compute_derived_metrics(facts)

        if len(facts.items) < 2:
            return ComparisonVerdictResponse(
                session_id=session_id,
                status="no_clear_winner",
                headline="Add at least two products to generate a comparison verdict.",
                use_case=request.use_case,
                priorities=request.priorities,
                assumptions=["At least two variants are needed for a side-by-side verdict."],
                derived_metrics=derived,
            )

        fact_index = self.build_fact_index(facts, derived)
        item_by_vid = {str(i.variant_id): i for i in facts.items}

        default_assumptions: list[str] = []
        if not request.use_case and not request.priorities:
            default_assumptions.append(
                "No specific use case or priority provided; balancing verified specifications, fresh pricing, and capacity."
            )

        # Collect server-known missing/stale/conflicting notes
        server_gaps: list[str] = []
        for item in facts.items:
            if item.offer.current_price is None:
                server_gaps.append(f"{item.sku_label}: current price is missing.")
            elif item.offer.is_stale:
                server_gaps.append(f"{item.sku_label}: observed price is stale (>7 days old) and cannot support a current-value claim.")
            if item.missing_fields:
                server_gaps.append(f"{item.sku_label}: missing specs ({', '.join(item.missing_fields[:5])}).")
            for conf in item.conflicting_fields:
                server_gaps.append(f"{item.sku_label}: conflicting evidence on {conf.parameter_key}.")

        prompt_facts = [
            {
                "variant_id": str(i.variant_id),
                "product_name": i.product_name,
                "sku_label": i.sku_label,
                "available_facts": {
                    fk: {"label": fd["label"], "exact_value": fd["exact_value"]}
                    for (vid, fk), fd in fact_index.items()
                    if vid == str(i.variant_id)
                },
                "offer_status": {
                    "price_present": i.offer.current_price is not None,
                    "is_stale": i.offer.is_stale,
                    "availability": i.offer.availability,
                },
                "missing_fields": i.missing_fields,
            }
            for i in facts.items
        ]

        prompt = (
            "Generate a qualitative comparison verdict for the exact variants below.\n"
            "Rules:\n"
            "1. Only choose recommended_variant_id from the variant_id values in <COMPARISON_FACTS>.\n"
            "2. Every reason MUST reference a valid (variant_id, fact_key) present in available_facts.\n"
            "3. Never treat stale or missing prices as a current best-value fact.\n"
            "4. Treat marketplace specs/rated speeds as listing claims unless an independent evaluation is present.\n"
            "5. If facts do not support a winner, set outcome='no_clear_winner' and recommended_variant_id=null.\n\n"
            f"<SHOPPER_CONTEXT>\n{json.dumps({'use_case': request.use_case, 'priorities': request.priorities, 'default_assumptions': default_assumptions}, ensure_ascii=False)}\n</SHOPPER_CONTEXT>\n\n"
            f"<COMPARISON_FACTS>\n{json.dumps(prompt_facts, ensure_ascii=False)}\n</COMPARISON_FACTS>"
        )
        system_prompt = (
            "You are a factual product comparison analyst. "
            "Respond ONLY with valid JSON matching the requested schema."
        )

        try:
            llm_res = await self.orchestrator.generate_structured(
                prompt=prompt,
                schema=LLMVerdictOutput,
                system_prompt=system_prompt,
            )
            out = llm_res.data
        except Exception as exc:  # noqa: BLE001
            logger.warning("Verdict LLM generation failed for session %s: %s", session_id, exc)
            return ComparisonVerdictResponse(
                session_id=session_id,
                status="unavailable",
                headline="Verdict is currently unavailable.",
                use_case=request.use_case,
                priorities=request.priorities,
                assumptions=default_assumptions,
                missing_or_conflicting_evidence=server_gaps,
                derived_metrics=derived,
                error_detail="Could not generate AI verdict right now; the comparison table remains usable.",
            )

        # Validate reasons strictly against server-side fact_index
        validated_reasons: list[VerdictReason] = []
        for r in out.reasons:
            fact = fact_index.get((r.variant_id, r.fact_key))
            if not fact:
                continue
            if r.claimed_numeric_value is not None and fact["numeric"] is not None:
                actual = fact["numeric"]
                if abs(r.claimed_numeric_value - actual) > max(abs(actual) * 0.05, 1e-6):
                    continue
            validated_reasons.append(
                VerdictReason(
                    claim=r.claim,
                    variant_id=uuid.UUID(r.variant_id),
                    fact_key=r.fact_key,
                    fact_label=fact["label"],
                    exact_value=fact["exact_value"],
                    source_reference=fact["source_reference"],
                )
            )

        # Validate recommended_variant_id
        rec_vid: uuid.UUID | None = None
        rec_sku: str | None = None
        final_status: str = "no_clear_winner"
        headline = out.headline

        if out.outcome == "winner" and out.recommended_variant_id in item_by_vid and validated_reasons:
            rec_vid = uuid.UUID(out.recommended_variant_id)
            rec_sku = item_by_vid[out.recommended_variant_id].sku_label
            final_status = "ready"
        elif out.outcome == "winner":
            final_status = "no_clear_winner"
            headline = "No clear winner could be verified from the available facts."

        alt_vid = (
            uuid.UUID(out.alternative_variant_id)
            if out.alternative_variant_id and out.alternative_variant_id in item_by_vid
            else None
        )

        assumptions = out.assumptions or default_assumptions
        combined_gaps = list(dict.fromkeys([*server_gaps, *out.missing_or_conflicting_evidence]))

        return ComparisonVerdictResponse(
            session_id=session_id,
            status=final_status,  # type: ignore[arg-type]
            recommended_variant_id=rec_vid,
            recommended_sku_label=rec_sku,
            headline=headline,
            use_case=request.use_case,
            priorities=request.priorities,
            assumptions=assumptions,
            reasons=validated_reasons,
            main_tradeoff=out.main_tradeoff,
            alternative_variant_id=alt_vid,
            missing_or_conflicting_evidence=combined_gaps,
            derived_metrics=derived,
        )

