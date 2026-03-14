from __future__ import annotations

"""
routes/cooperative_profit_distribution_routes.py

API routes for the Cooperative Profit Distribution Module.

Purpose
-------
This module exposes endpoints for:
- create profit distribution run
- update run
- calculate contribution weights and profit allocation
- post run (optionally to wallet)
- cancel run
- get run details
- list runs
- get summary / posting history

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
from app.repositories.cooperative_profit_distribution_repository import (
    CooperativeProfitDistributionRepository,
)
from app.schemas.cooperative_profit_distribution_schemas import (
    CooperativeProfitDistributionActionResponse,
    CooperativeProfitDistributionCalculateIn,
    CooperativeProfitDistributionFilter,
    CooperativeProfitDistributionPostIn,
    CooperativeProfitDistributionRunCancelIn,
    CooperativeProfitDistributionRunCreateIn,
    CooperativeProfitDistributionRunDetailsResponse,
    CooperativeProfitDistributionRunListResponse,
    CooperativeProfitDistributionRunUpdateIn,
    CooperativeProfitDistributionSummaryResponse,
)
from app.services.cooperative_profit_distribution_service import (
    CooperativeProfitDistributionService,
)

router = APIRouter(
    # prefix="/cooperative/profit-distributions",
    # tags=["Cooperative: Profit Distributions"],
)


# ============================================================================
# DEPENDENCY HELPERS
# ============================================================================


def get_profit_distribution_service(
    db: Session = Depends(get_db),
) -> CooperativeProfitDistributionService:
    """
    Provide a fully initialized profit distribution service.
    """
    repository = CooperativeProfitDistributionRepository(db)
    return CooperativeProfitDistributionService(repository)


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
    "/cooperative/profit-distributions/",
    response_model=CooperativeProfitDistributionActionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a profit distribution run",
)
def create_profit_distribution_run(
    payload: CooperativeProfitDistributionRunCreateIn,
    service: CooperativeProfitDistributionService = Depends(get_profit_distribution_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeProfitDistributionActionResponse:
    """
    Create a new profit distribution run in DRAFT state.
    """
    acting_user_id = _extract_current_user_id(current_user)
    return service.create_run(
        payload=payload,
        acting_user_id=acting_user_id,
    )


@router.put(
    "/cooperative/profit-distributions/{run_id}",
    response_model=CooperativeProfitDistributionActionResponse,
    summary="Update a draft profit distribution run",
)
def update_profit_distribution_run(
    run_id: int,
    payload: CooperativeProfitDistributionRunUpdateIn,
    service: CooperativeProfitDistributionService = Depends(get_profit_distribution_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeProfitDistributionActionResponse:
    """
    Update a DRAFT profit distribution run.
    """
    acting_user_id = _extract_current_user_id(current_user)
    return service.update_run(
        run_id=run_id,
        payload=payload,
        acting_user_id=acting_user_id,
    )


@router.post(
    "/cooperative/profit-distributions/{run_id}/calculate",
    response_model=CooperativeProfitDistributionActionResponse,
    summary="Calculate contribution weights and profit distribution lines",
)
def calculate_profit_distribution_run(
    run_id: int,
    payload: CooperativeProfitDistributionCalculateIn,
    service: CooperativeProfitDistributionService = Depends(get_profit_distribution_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeProfitDistributionActionResponse:
    """
    Calculate verified contribution basis and generate profit distribution lines.
    """
    acting_user_id = _extract_current_user_id(current_user)
    return service.calculate_run(
        run_id=run_id,
        payload=payload,
        acting_user_id=acting_user_id,
    )


@router.post(
    "/cooperative/profit-distributions/{run_id}/post",
    response_model=CooperativeProfitDistributionActionResponse,
    summary="Post a profit distribution run",
)
def post_profit_distribution_run(
    run_id: int,
    payload: CooperativeProfitDistributionPostIn,
    service: CooperativeProfitDistributionService = Depends(get_profit_distribution_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeProfitDistributionActionResponse:
    """
    Post a DRAFT run that already has calculated lines.

    If `post_to_wallet=true`, wallet credits are created for each line.
    """
    acting_user_id = _extract_current_user_id(current_user)
    return service.post_run(
        run_id=run_id,
        payload=payload,
        acting_user_id=acting_user_id,
    )


@router.post(
    "/cooperative/profit-distributions/{run_id}/cancel",
    response_model=CooperativeProfitDistributionActionResponse,
    summary="Cancel a profit distribution run",
)
def cancel_profit_distribution_run(
    run_id: int,
    payload: CooperativeProfitDistributionRunCancelIn,
    service: CooperativeProfitDistributionService = Depends(get_profit_distribution_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeProfitDistributionActionResponse:
    """
    Cancel a DRAFT profit distribution run.
    """
    acting_user_id = _extract_current_user_id(current_user)
    return service.cancel_run(
        run_id=run_id,
        payload=payload,
        acting_user_id=acting_user_id,
    )


# ============================================================================
# READ / LIST / SUMMARY ENDPOINTS
# ============================================================================


@router.get(
    "/cooperative/profit-distributions/{run_id}",
    response_model=CooperativeProfitDistributionRunDetailsResponse,
    summary="Get profit distribution run details",
)
def get_profit_distribution_run_details(
    run_id: int,
    service: CooperativeProfitDistributionService = Depends(get_profit_distribution_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeProfitDistributionRunDetailsResponse:
    """
    Fetch one profit distribution run with lines and posting history.
    """
    _extract_current_user_id(current_user)
    return service.get_run_details(run_id=run_id)


@router.get(
    "/cooperative/profit-distributions",
    response_model=CooperativeProfitDistributionRunListResponse,
    summary="List profit distribution runs",
)
def list_profit_distribution_runs(
    program_id: Optional[int] = Query(None, gt=0),
    status: Optional[str] = Query(None),
    period_start_from: Optional[str] = Query(None),
    period_end_to: Optional[str] = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    service: CooperativeProfitDistributionService = Depends(get_profit_distribution_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeProfitDistributionRunListResponse:
    """
    List profit distribution runs with filters.
    """
    _extract_current_user_id(current_user)

    filters = CooperativeProfitDistributionFilter(
        program_id=program_id,
        status=status,
        period_start_from=period_start_from,
        period_end_to=period_end_to,
        skip=skip,
        limit=limit,
    )
    return service.list_runs(filters=filters)


@router.get(
    "/cooperative/profit-distributions/summary/report",
    response_model=CooperativeProfitDistributionSummaryResponse,
    summary="Get profit distribution summary report",
)
def get_profit_distribution_summary(
    program_id: Optional[int] = Query(None, gt=0),
    status: Optional[str] = Query(None),
    service: CooperativeProfitDistributionService = Depends(get_profit_distribution_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeProfitDistributionSummaryResponse:
    """
    Return aggregate summary and posting history totals for profit distribution runs.
    """
    _extract_current_user_id(current_user)
    return service.get_summary(
        program_id=program_id,
        status=status,
    )