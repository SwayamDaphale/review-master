"""SerpAPI external search provider adapter targeting Amazon India listings."""

import logging
import re
from datetime import UTC, datetime
from typing import Any

import httpx

from app.services.search.base import (
    ExternalSearchProvider,
    RawSearchListing,
    SearchProviderError,
    SearchProviderNotConfiguredError,
)

logger = logging.getLogger("review_master.search.serpapi")

SERPAPI_ENDPOINT = "https://serpapi.com/search.json"
_ASIN_RE = re.compile(r"(?:/dp/|/gp/product/|/ASIN/)([A-Z0-9]{10})", re.IGNORECASE)


def _extract_asin(url: str, item: dict[str, Any]) -> str | None:
    asin = item.get("asin")
    if isinstance(asin, str) and len(asin.strip()) == 10:
        return asin.strip().upper()
    m = _ASIN_RE.search(url or "")
    return m.group(1).upper() if m else None


def _parse_price(raw_price: Any) -> float | None:
    if raw_price is None:
        return None
    if isinstance(raw_price, (int, float)):
        val = float(raw_price)
        return val if val > 0 else None
    if isinstance(raw_price, dict):
        extracted = raw_price.get("extracted_value")
        if isinstance(extracted, (int, float)) and extracted > 0:
            return float(extracted)
        raw_str = raw_price.get("raw") or raw_price.get("value")
        return _parse_price(raw_str)
    if isinstance(raw_price, str):
        cleaned = raw_price.replace(",", "").strip()
        m = re.search(r"(\d+(?:\.\d+)?)", cleaned)
        if m:
            val = float(m.group(1))
            return val if val > 0 else None
    return None


class SerpApiSearchProvider(ExternalSearchProvider):
    """SerpAPI adapter querying Amazon India (engine=amazon) for live product discovery."""

    def __init__(self, api_key: str | None, timeout: float = 15.0):
        self._api_key = (api_key or "").strip() or None
        self._timeout = timeout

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
        """Query SerpAPI Amazon search and return bounded RawSearchListing items."""
        if not self._api_key:
            raise SearchProviderNotConfiguredError(
                "External search provider is not configured (missing SEARCH_API_KEY)."
            )

        params: dict[str, Any] = {
            "api_key": self._api_key,
            "engine": "amazon",
            "amazon_domain": marketplace if "." in marketplace else "amazon.in",
            "k": query,
        }

        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.get(SERPAPI_ENDPOINT, params=params)
                resp.raise_for_status()
                body = resp.json()
        except httpx.TimeoutException as exc:
            logger.warning("SerpAPI request timed out: %s", exc)
            raise SearchProviderError("External search timed out.") from exc
        except httpx.HTTPStatusError as exc:
            logger.warning("SerpAPI HTTP error %s", exc.response.status_code)
            raise SearchProviderError(
                f"External search provider returned HTTP {exc.response.status_code}."
            ) from exc
        except httpx.HTTPError as exc:
            logger.warning("SerpAPI network error: %s", exc)
            raise SearchProviderError("External search provider network error.") from exc

        if isinstance(body, dict) and body.get("error"):
            raise SearchProviderError(str(body["error"]))

        now = datetime.now(UTC)
        organic = body.get("organic_results") or []
        results: list[RawSearchListing] = []

        for item in organic:
            if len(results) >= max_results:
                break
            if not isinstance(item, dict):
                continue
            title = (item.get("title") or "").strip()
            url = (item.get("link") or "").strip()
            if not title or not url:
                continue

            price_val = _parse_price(item.get("price"))
            currency = "INR" if "amazon.in" in (marketplace or "").lower() else None
            asin = _extract_asin(url, item)
            availability = item.get("availability")
            if isinstance(availability, dict):
                availability = availability.get("raw") or availability.get("status")

            results.append(
                RawSearchListing(
                    title=title,
                    url=url,
                    marketplace=marketplace,
                    listing_id=asin,
                    price=price_val,
                    currency=currency if price_val is not None else None,
                    availability=str(availability) if availability else None,
                    observed_at=now,
                    raw_variant_hint=item.get("selected_variant") or item.get("variant"),
                    snippet=item.get("snippet"),
                    rating=float(item["rating"]) if isinstance(item.get("rating"), (int, float)) else None,
                    review_count=int(item["reviews"]) if isinstance(item.get("reviews"), int) else None,
                )
            )

        return results

