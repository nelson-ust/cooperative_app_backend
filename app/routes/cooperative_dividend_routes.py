from __future__ import annotations

"""
routes/cooperative_dividend_routes.py

API routes for the Cooperative Dividend Module.

Purpose
-------
This module exposes endpoints for:
- create dividend run
- update dividend run
- calculate dividend allocations
- update payout options
- post dividend run
- cancel dividend run
- get one run with allocations
- list runs
- get dividend summary

Route-layer responsibilities
----------------------------
- dependency injection
- request parsing
- authenticated principal extraction
- response typing

Business logic remains in the service layer.
"""

from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user
from app.db.database import get_db
from app.repositories.cooperative_dividend_repository import CooperativeDividendRepository
from app.schemas.cooperative_dividend_schemas import (
    CooperativeDividendActionResponse,
    CooperativeDividendAllocationPayoutBulkUpdateIn,
    CooperativeDividendCalculateIn,
    CooperativeDividendFilter,
    CooperativeDividendRunCancelIn,
    CooperativeDividendRunCreateIn,
    CooperativeDividendRunDetailsResponse,
    CooperativeDividendRunListResponse,
    CooperativeDividendRunUpdateIn,
    CooperativeDividendSummaryResponse,
)
from app.services.cooperative_dividend_service import CooperativeDividendService


router = APIRouter(
    prefix="/cooperative/dividends",
    tags=["Cooperative Dividends"],
)


# ============================================================================
# DEPENDENCY HELPERS
# ============================================================================


def get_dividend_service(
    db: Session = Depends(get_db),
) -> CooperativeDividendService:
    """
    Provide a fully initialized dividend service.
    """
    repository = CooperativeDividendRepository(db)
    return CooperativeDividendService(repository)


def _extract_current_user_id(current_user: Any) -> int:
    """
    Resolve authenticated user ID from supported principal shapes.

    Supported:
    - ORM user instance
    - Pydantic user schema with `.id`
    - dict-like principal with `id`
    """
    if current_user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )

    if isinstance(current_user, dict):
        user_id = current_user.get("id")
        if user_id is not None:
            return int(user_id)

    user_id = getattr(current_user, "id", None)
    if user_id is not None:
        return int(user_id)

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Unable to resolve authenticated user ID.",
    )


# ============================================================================
# CRUD / LIFECYCLE ENDPOINTS
# ============================================================================


@router.post(
    "/cooperative/dividends/",
    response_model=CooperativeDividendActionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a dividend run",
)
def create_dividend_run(
    payload: CooperativeDividendRunCreateIn,
    service: CooperativeDividendService = Depends(get_dividend_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeDividendActionResponse:
    """
    Create a new dividend run in DRAFT state.
    """
    acting_user_id = _extract_current_user_id(current_user)
    return service.create_dividend_run(
        payload=payload,
        acting_user_id=acting_user_id,
    )


@router.put(
    "/cooperative/dividends/{run_id}",
    response_model=CooperativeDividendActionResponse,
    summary="Update a draft dividend run",
)
def update_dividend_run(
    run_id: int,
    payload: CooperativeDividendRunUpdateIn,
    service: CooperativeDividendService = Depends(get_dividend_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeDividendActionResponse:
    """
    Update a DRAFT dividend run.
    """
    acting_user_id = _extract_current_user_id(current_user)
    return service.update_dividend_run(
        run_id=run_id,
        payload=payload,
        acting_user_id=acting_user_id,
    )


@router.post(
    "/cooperative/dividends/{run_id}/calculate",
    response_model=CooperativeDividendActionResponse,
    summary="Calculate contribution basis and dividend allocations",
)
def calculate_dividend_run(
    run_id: int,
    payload: CooperativeDividendCalculateIn,
    service: CooperativeDividendService = Depends(get_dividend_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeDividendActionResponse:
    """
    Calculate verified contribution basis and generate allocations.
    """
    acting_user_id = _extract_current_user_id(current_user)
    return service.calculate_dividend_run(
        run_id=run_id,
        payload=payload,
        acting_user_id=acting_user_id,
    )


@router.post(
    "/cooperative/dividends/{run_id}/allocations/payout-options",
    response_model=CooperativeDividendActionResponse,
    summary="Bulk update allocation payout options",
)
def bulk_update_payout_options(
    run_id: int,
    payload: CooperativeDividendAllocationPayoutBulkUpdateIn,
    service: CooperativeDividendService = Depends(get_dividend_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeDividendActionResponse:
    """
    Bulk update payout options for run allocations before posting.
    """
    acting_user_id = _extract_current_user_id(current_user)
    return service.bulk_update_payout_options(
        run_id=run_id,
        payload=payload,
        acting_user_id=acting_user_id,
    )


@router.post(
    "/cooperative/dividends/{run_id}/post",
    response_model=CooperativeDividendActionResponse,
    summary="Post a calculated dividend run",
)
def post_dividend_run(
    run_id: int,
    service: CooperativeDividendService = Depends(get_dividend_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeDividendActionResponse:
    """
    Post a CALCULATED dividend run.

    Wallet credits are created for allocations whose payout option is:
    - WALLET_CREDIT
    - REINVEST
    """
    acting_user_id = _extract_current_user_id(current_user)
    return service.post_dividend_run(
        run_id=run_id,
        acting_user_id=acting_user_id,
    )


@router.post(
    "/cooperative/dividends/{run_id}/cancel",
    response_model=CooperativeDividendActionResponse,
    summary="Cancel a dividend run",
)
def cancel_dividend_run(
    run_id: int,
    payload: CooperativeDividendRunCancelIn,
    service: CooperativeDividendService = Depends(get_dividend_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeDividendActionResponse:
    """
    Cancel a DRAFT or CALCULATED dividend run.
    """
    acting_user_id = _extract_current_user_id(current_user)
    return service.cancel_dividend_run(
        run_id=run_id,
        payload=payload,
        acting_user_id=acting_user_id,
    )


# ============================================================================
# READ / LIST / SUMMARY ENDPOINTS
# ============================================================================


@router.get(
    "/cooperative/dividends/{run_id}",
    response_model=CooperativeDividendRunDetailsResponse,
    summary="Get dividend run details",
)
def get_dividend_run_details(
    run_id: int,
    service: CooperativeDividendService = Depends(get_dividend_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeDividendRunDetailsResponse:
    """
    Fetch one dividend run with allocations.
    """
    _extract_current_user_id(current_user)
    return service.get_dividend_run_details(run_id=run_id)


@router.get(
    "/cooperative/dividends/",
    response_model=CooperativeDividendRunListResponse,
    summary="List dividend runs",
)
def list_dividend_runs(
    program_id: Optional[int] = Query(None, gt=0),
    status: Optional[str] = Query(None),
    period_start_from: Optional[str] = Query(None),
    period_end_to: Optional[str] = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    service: CooperativeDividendService = Depends(get_dividend_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeDividendRunListResponse:
    """
    List dividend runs with filters.
    """
    _extract_current_user_id(current_user)

    filters = CooperativeDividendFilter(
        program_id=program_id,
        status=status,
        period_start_from=period_start_from,
        period_end_to=period_end_to,
        skip=skip,
        limit=limit,
    )
    return service.list_dividend_runs(filters=filters)


@router.get(
    "/cooperative/dividends/summary/report",
    response_model=CooperativeDividendSummaryResponse,
    summary="Get dividend summary report",
)
def get_dividend_summary(
    program_id: Optional[int] = Query(None, gt=0),
    status: Optional[str] = Query(None),
    service: CooperativeDividendService = Depends(get_dividend_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeDividendSummaryResponse:
    """
    Return aggregate summary for dividend runs.
    """
    _extract_current_user_id(current_user)
    return service.get_dividend_summary(
        program_id=program_id,
        status=status,
    )