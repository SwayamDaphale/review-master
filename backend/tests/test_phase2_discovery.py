"""Phase 2 tests: Live external product discovery, filtering, deduplication, and LLM ranking."""

import asyncio
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.schemas.discovery import (
    DiscoveryRequest,
    LLMDiscoveryRankingOutput,
    LLMRankedCandidate,
)
from app.services.discovery_service import DiscoveryService
from app.services.llm.base import ProviderUsage, StructuredOutputResult
from app.services.search.base import (
    ExternalSearchProvider,
    RawSearchListing,
    SearchProviderError,
)


class StubSearchProvider(ExternalSearchProvider):
    """Controlled search provider for deterministic Phase 2 tests."""

    def __init__(self, listings: list[RawSearchListing] | Exception):
        self._listings = listings

    @property
    def name(self) -> str:
        return "serpapi"

    async def search(
        self,
        query: str,
        *,
        marketplace: str = "amazon.in",
        region: str = "IN",
        max_results: int = 10,
    ) -> list[RawSearchListing]:
        if isinstance(self._listings, Exception):
            raise self._listings
        return self._listings[:max_results]


def _mock_orchestrator(output: LLMDiscoveryRankingOutput | Exception):
    mock_orch = MagicMock()
    if isinstance(output, Exception):
        mock_orch.generate_structured = AsyncMock(side_effect=output)
    else:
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


def test_discovery_indian_ssd_query_budget_capacity_dedup_and_distinct_variants():
    """Parses INR budget + min capacity, excludes over-budget/unknown-price, deduplicates, keeps 1TB vs 2TB distinct."""
    now = datetime.now(UTC)
    listings = [
        # Eligible 1 TB SSD under ₹8,000
        RawSearchListing(
            title="SanDisk 1TB Portable SSD USB 3.2",
            url="https://www.amazon.in/dp/B0SAND1TB1",
            listing_id="B0SAND1TB1",
            price=7499.0,
            currency="INR",
            availability="In stock",
            observed_at=now,
        ),
        # Duplicate of same ASIN & capacity
        RawSearchListing(
            title="SanDisk 1TB Portable SSD USB 3.2",
            url="https://www.amazon.in/dp/B0SAND1TB1?ref=sr_1_2",
            listing_id="B0SAND1TB1",
            price=7499.0,
            currency="INR",
            availability="In stock",
            observed_at=now,
        ),
        # Distinct 2 TB variant under ₹8,000 (hypothetical promo) - must NOT merge with 1 TB
        RawSearchListing(
            title="SanDisk 2TB Portable SSD USB 3.2",
            url="https://www.amazon.in/dp/B0SAND2TB2",
            listing_id="B0SAND2TB2",
            price=7999.0,
            currency="INR",
            availability="In stock",
            observed_at=now,
        ),
        # Over-budget candidate (₹8,499 > ₹8,000)
        RawSearchListing(
            title="Samsung T7 1TB External SSD",
            url="https://www.amazon.in/dp/B0SAMT71TB",
            listing_id="B0SAMT71TB",
            price=8499.0,
            currency="INR",
            observed_at=now,
        ),
        # Unknown-price candidate
        RawSearchListing(
            title="Crucial X6 1TB Portable SSD",
            url="https://www.amazon.in/dp/B0CRUX61TB",
            listing_id="B0CRUX61TB",
            price=None,
            currency=None,
            observed_at=now,
        ),
        # Below minimum capacity (500 GB < 1000 GB)
        RawSearchListing(
            title="WD My Passport 500GB SSD",
            url="https://www.amazon.in/dp/B0WD500GB1",
            listing_id="B0WD500GB1",
            price=5499.0,
            currency="INR",
            observed_at=now,
        ),
        # Stale price observation (> 7 days old)
        RawSearchListing(
            title="Kingston XS1000 1TB External SSD",
            url="https://www.amazon.in/dp/B0KING1TB1",
            listing_id="B0KING1TB1",
            price=6999.0,
            currency="INR",
            observed_at=now - timedelta(days=10),
        ),
    ]

    # Pre-compute normalized candidates to grab real IDs and also inject a hallucinated ID
    pre_svc = DiscoveryService(search_provider=StubSearchProvider(listings), orchestrator=_mock_orchestrator(LLMDiscoveryRankingOutput()))
    norm = pre_svc.normalize_and_deduplicate(listings, now=now)
    assert len(norm) == 6  # duplicate B0SAND1TB1 collapsed, 1TB & 2TB kept distinct

    id_1tb = next(c.candidate_id for c in norm if c.listing_id == "B0SAND1TB1")
    id_2tb = next(c.candidate_id for c in norm if c.listing_id == "B0SAND2TB2")

    llm_out = LLMDiscoveryRankingOutput(
        ranked_candidates=[
            LLMRankedCandidate(candidate_id="cand_hallucinated_999", why_it_fits="Fake item"),
            LLMRankedCandidate(
                candidate_id=id_2tb,
                why_it_fits="2TB gives double capacity for photo backups under ₹8,000.",
                tradeoff_or_missing="Verify sustained write speed.",
            ),
            LLMRankedCandidate(
                candidate_id=id_1tb,
                why_it_fits="Reliable 1TB backup drive at ₹7,499.",
                tradeoff_or_missing="Half the capacity of the 2TB option.",
            ),
        ]
    )

    svc = DiscoveryService(
        search_provider=StubSearchProvider(listings),
        orchestrator=_mock_orchestrator(llm_out),
    )
    resp = asyncio.run(
        svc.discover(
            DiscoveryRequest(query="Find me a 1 TB external SSD under ₹8,000 for backing up photos")
        )
    )

    assert resp.status == "success"
    assert resp.intent.category_key == "external_ssd"
    assert resp.intent.marketplace == "amazon.in"
    assert resp.intent.budget_max == 8000.0
    assert resp.intent.budget_currency == "INR"
    assert resp.intent.intended_use == "backing up photos"
    assert resp.ai_ranking_available is True
    assert resp.excluded_count == 4  # over-budget, unknown-price, below-capacity, stale
    assert [item.candidate_id for item in resp.shortlist] == [id_2tb, id_1tb]
    assert resp.shortlist[0].observed_price == 7999.0
    assert resp.shortlist[0].source_url == "https://www.amazon.in/dp/B0SAND2TB2"
    assert resp.shortlist[1].variant_label == "1TB"


def test_discovery_empty_results():
    """Empty search returns status='empty' without inventing suggestions."""
    svc = DiscoveryService(
        search_provider=StubSearchProvider([]),
        orchestrator=_mock_orchestrator(LLMDiscoveryRankingOutput()),
    )
    resp = asyncio.run(svc.discover(DiscoveryRequest(query="external SSD under ₹8,000")))
    assert resp.status == "empty"
    assert resp.shortlist == []


def test_discovery_provider_failure():
    """Search provider failure returns status='provider_error' cleanly."""
    svc = DiscoveryService(
        search_provider=StubSearchProvider(SearchProviderError("SerpAPI timeout")),
        orchestrator=_mock_orchestrator(LLMDiscoveryRankingOutput()),
    )
    resp = asyncio.run(svc.discover(DiscoveryRequest(query="external SSD under ₹8,000")))
    assert resp.status == "provider_error"
    assert resp.shortlist == []
    assert resp.ai_ranking_available is False
    assert "timeout" in (resp.message or "").lower()


def test_discovery_llm_failure_returns_sourced_matches():
    """LLM failure returns eligible sourced matches with ai_ranking_available=False."""
    now = datetime.now(UTC)
    listings = [
        RawSearchListing(
            title="SanDisk 1TB Portable SSD",
            url="https://www.amazon.in/dp/B0SAND1TB1",
            listing_id="B0SAND1TB1",
            price=7499.0,
            currency="INR",
            observed_at=now,
        )
    ]
    svc = DiscoveryService(
        search_provider=StubSearchProvider(listings),
        orchestrator=_mock_orchestrator(RuntimeError("LLM unavailable")),
    )
    resp = asyncio.run(svc.discover(DiscoveryRequest(query="external SSD under ₹8,000")))
    assert resp.status == "partial_no_llm"
    assert resp.ai_ranking_available is False
    assert len(resp.shortlist) == 1
    assert resp.shortlist[0].observed_price == 7499.0
    assert resp.shortlist[0].source_url == "https://www.amazon.in/dp/B0SAND1TB1"

