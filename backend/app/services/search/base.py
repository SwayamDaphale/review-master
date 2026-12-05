"""Base interface and raw listing contract for external product search providers."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


class SearchProviderError(RuntimeError):
    """Raised when an external search provider request fails or times out."""


class SearchProviderNotConfiguredError(SearchProviderError):
    """Raised when the external search provider lacks required credentials."""


@dataclass
class RawSearchListing:
    """Raw candidate listing returned by an external search provider."""

    title: str
    url: str
    marketplace: str = "amazon.in"
    listing_id: str | None = None
    price: float | None = None
    currency: str | None = None
    availability: str | None = None
    observed_at: datetime | None = None
    raw_variant_hint: str | None = None
    price_uncertain: bool = False
    snippet: str | None = None
    rating: float | None = None
    review_count: int | None = None
    extra: dict[str, Any] = field(default_factory=dict)


class ExternalSearchProvider(ABC):
    """Abstract external product search provider."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Provider identifier."""

    @abstractmethod
    async def search(
        self,
        query: str,
        *,
        marketplace: str = "amazon.in",
        region: str = "IN",
        max_results: int = 10,
    ) -> list[RawSearchListing]:
        """Retrieve bounded external product listings for a search query."""

