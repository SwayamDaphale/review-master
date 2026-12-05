"""Live product discovery API endpoint for Phase 2 (reusable by Phase 4 chatbot)."""

from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.core.auth import AuthenticatedUser, require_permissions
from app.core.permissions import Permission
from app.core.rate_limit import recommendation_limiter
from app.schemas.discovery import DiscoveryRequest, DiscoveryResponse
from app.services.discovery_service import DiscoveryService

router = APIRouter(
    prefix="/discovery",
    tags=["Discovery"],
    dependencies=[Depends(recommendation_limiter)],
)


@router.post(
    "/search",
    response_model=DiscoveryResponse,
    status_code=status.HTTP_200_OK,
    summary="Discover and rank external product candidates",
    description=(
        "Parses natural-language shopping requirements, retrieves bounded external listings "
        "(Amazon India / INR by default), filters by verified hard constraints, and ranks "
        "eligible candidates via LLM without creating permanent catalog rows."
    ),
)
async def discover_products(
    payload: DiscoveryRequest,
    current_user: Annotated[
        AuthenticatedUser, Depends(require_permissions(Permission.CATALOG_READ))
    ],
) -> DiscoveryResponse:
    """Execute live external product discovery."""
    _ = current_user
    service = DiscoveryService()
    return await service.discover(payload)

