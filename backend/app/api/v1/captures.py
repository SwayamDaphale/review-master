"""Temporary shopper capture endpoints: ingest, list, inspect, retry, and dry-run cleanup report."""

import json
import logging
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.contracts.extraction.base import (
    ContractValidationError,
    UnsupportedContractError,
    UnsupportedVersionError,
)
from app.core.auth import AuthenticatedUser, get_optional_user, require_permissions
from app.core.permissions import Permission
from app.core.rate_limit import ingest_limiter
from app.db.dependencies import get_db
from app.schemas.capture import (
    CaptureCleanupReportResponse,
    CaptureDetailResponse,
    CaptureSummarySchema,
)
from app.schemas.ingestion import ListingIngestResponse
from app.services.temporary_capture_service import TemporaryCaptureService

logger = logging.getLogger("review_master.api.captures")

router = APIRouter(prefix="/captures", tags=["Temporary Captures"])
MAX_PAYLOAD_BYTES = 2 * 1024 * 1024


@router.post(
    "/ingest",
    response_model=ListingIngestResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Ingest a private temporary shopper capture",
    dependencies=[Depends(ingest_limiter)],
)
async def ingest_temporary_capture(
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[AuthenticatedUser, Depends(require_permissions(Permission.COMPARISON_READ))],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> ListingIngestResponse:
    raw_bytes = await request.body()
    if not raw_bytes or len(raw_bytes) > MAX_PAYLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST if not raw_bytes else status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Invalid extraction payload size.",
        )

    try:
        payload_dict = json.loads(raw_bytes.decode("utf-8"))
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Malformed JSON: {e}") from e

    svc = TemporaryCaptureService(db)
    user_id_val = current_user.id if (current_user and current_user.is_authenticated) else None
    try:
        capture, job, contract_name, schema_version, is_duplicate = svc.create_capture_ingestion(
            raw_bytes=raw_bytes,
            payload_dict=payload_dict,
            user_id=user_id_val,
            idempotency_key_header=idempotency_key,
        )
    except (UnsupportedContractError, UnsupportedVersionError) as err:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)) from err
    except ContractValidationError as err:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"error_type": "contract_validation_error", "detail": err.errors},
        ) from err

    if is_duplicate:
        response.status_code = status.HTTP_200_OK
    else:
        response.status_code = status.HTTP_202_ACCEPTED
        try:
            from app.worker.celery_app import process_listing_ingestion_task

            process_listing_ingestion_task.delay(job_id_str=str(job.id))
        except Exception as e:  # noqa: BLE001
            logger.warning("Celery dispatch non-blocking notice: %s", e)

    return ListingIngestResponse(
        ingestion_id=str(capture.id),
        job_id=job.id,
        status=job.status,
        contract_type=contract_name,
        schema_version=schema_version,
        duplicate=is_duplicate,
        created_at=job.created_at.isoformat() if job.created_at else "",
    )


@router.get(
    "",
    response_model=list[CaptureSummarySchema],
    status_code=status.HTTP_200_OK,
    summary="List the signed-in user's active temporary captures",
)
def list_my_captures(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[AuthenticatedUser, Depends(require_permissions(Permission.COMPARISON_READ))],
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> list[CaptureSummarySchema]:
    return TemporaryCaptureService(db).list_user_captures(current_user, limit=limit)


@router.get(
    "/admin/cleanup-report",
    response_model=CaptureCleanupReportResponse,
    status_code=status.HTTP_200_OK,
    summary="Dry-run cleanup report for expired captures and legacy catalog records",
)
def get_cleanup_report(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[AuthenticatedUser, Depends(require_permissions(Permission.CATALOG_MANAGE))],
) -> CaptureCleanupReportResponse:
    _ = current_user
    return TemporaryCaptureService.generate_cleanup_report(db)


@router.get(
    "/{capture_id}",
    response_model=CaptureDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Get temporary capture details and processed facts from private snapshot",
)
def get_capture_detail(
    capture_id: uuid.UUID,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[AuthenticatedUser, Depends(require_permissions(Permission.COMPARISON_READ))],
) -> CaptureDetailResponse:
    return TemporaryCaptureService(db).get_capture_detail(capture_id, current_user)


@router.post(
    "/{capture_id}/retry",
    response_model=CaptureDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Retry classification for a preserved temporary capture",
)
def retry_capture_classification(
    capture_id: uuid.UUID,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[AuthenticatedUser, Depends(require_permissions(Permission.COMPARISON_READ))],
) -> CaptureDetailResponse:
    return TemporaryCaptureService(db).retry_capture(capture_id, current_user)

