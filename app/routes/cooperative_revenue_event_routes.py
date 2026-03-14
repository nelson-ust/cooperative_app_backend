# routes/cooperative_revenue_event_routes.py
from __future__ import annotations

"""
routes/cooperative_revenue_event_routes.py

API routes for the Cooperative Revenue Event Module.

Purpose
-------
This module exposes endpoints for:
- create revenue event
- get one revenue event
- list revenue events with filters
- update revenue event
- get revenue summaries
- get dividend and profit-distribution source calculations

Route-layer responsibilities
----------------------------
- request parsing
- dependency injection
- authenticated principal extraction
- response typing

Business rules and orchestration remain in the service layer.
"""

from datetime import date
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user
from app.db.database import get_db
from app.repositories.cooperative_revenue_event_repository import (
    CooperativeRevenueEventRepository,
)
from app.schemas.cooperative_revenue_event_schemas import (
    CooperativeDividendRevenueCalculationResponse,
    CooperativeProfitDistributionRevenueCalculationResponse,
    CooperativeRevenueEventActionResponse,
    CooperativeRevenueEventCreateIn,
    CooperativeRevenueEventFilter,
    CooperativeRevenueEventListResponse,
    CooperativeRevenueEventRead,
    CooperativeRevenueEventSummaryResponse,
    CooperativeRevenueEventUpdateIn,
)
from app.services.cooperative_revenue_event_service import (
    CooperativeRevenueEventService,
)

router = APIRouter(
    prefix="/cooperative/revenue-events",
    tags=["Cooperative Revenue Events"],
)


# ============================================================================
# DEPENDENCY HELPERS
# ============================================================================


def get_revenue_event_service(
    db: Session = Depends(get_db),
) -> CooperativeRevenueEventService:
    """
    Provide a fully initialized revenue event service.
    """
    repository = CooperativeRevenueEventRepository(db)
    return CooperativeRevenueEventService(repository)


def _extract_current_user_id(current_user: Any) -> int:
    """
    Extract authenticated user ID from supported principal shapes.

    Supported shapes:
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
# CRUD ENDPOINTS
# ============================================================================


@router.post(
    "/",
    response_model=CooperativeRevenueEventActionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a revenue event",
)
def create_revenue_event(
    payload: CooperativeRevenueEventCreateIn,
    service: CooperativeRevenueEventService = Depends(get_revenue_event_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeRevenueEventActionResponse:
    """
    Create a cooperative revenue event.
    """
    acting_user_id = _extract_current_user_id(current_user)
    return service.create_revenue_event(
        payload=payload,
        acting_user_id=acting_user_id,
    )


@router.get(
    "/{revenue_event_id}",
    response_model=CooperativeRevenueEventRead,
    summary="Get a revenue event by ID",
)
def get_revenue_event(
    revenue_event_id: int,
    service: CooperativeRevenueEventService = Depends(get_revenue_event_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeRevenueEventRead:
    """
    Fetch one revenue event by ID.
    """
    _extract_current_user_id(current_user)
    return service.get_revenue_event(revenue_event_id=revenue_event_id)


@router.get(
    "/",
    response_model=CooperativeRevenueEventListResponse,
    summary="List revenue events",
)
def list_revenue_events(
    program_id: Optional[int] = Query(None, gt=0),
    revenue_type: Optional[str] = Query(None),
    currency_id: Optional[int] = Query(None, gt=0),
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    service: CooperativeRevenueEventService = Depends(get_revenue_event_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeRevenueEventListResponse:
    """
    List revenue events with filters.

    Supported filters:
    - program_id
    - revenue_type
    - currency_id
    - date_from
    - date_to
    """
    _extract_current_user_id(current_user)

    filters = CooperativeRevenueEventFilter(
        program_id=program_id,
        revenue_type=revenue_type,
        currency_id=currency_id,
        date_from=date_from,
        date_to=date_to,
        skip=skip,
        limit=limit,
    )
    return service.list_revenue_events(filters=filters)


@router.put(
    "/{revenue_event_id}",
    response_model=CooperativeRevenueEventActionResponse,
    summary="Update a revenue event",
)
def update_revenue_event(
    revenue_event_id: int,
    payload: CooperativeRevenueEventUpdateIn,
    service: CooperativeRevenueEventService = Depends(get_revenue_event_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeRevenueEventActionResponse:
    """
    Update a cooperative revenue event.
    """
    acting_user_id = _extract_current_user_id(current_user)
    return service.update_revenue_event(
        revenue_event_id=revenue_event_id,
        payload=payload,
        acting_user_id=acting_user_id,
    )


# ============================================================================
# REPORTING ENDPOINTS
# ============================================================================


@router.get(
    "/summary/report",
    response_model=CooperativeRevenueEventSummaryResponse,
    summary="Get revenue event summary report",
)
def get_revenue_event_summary(
    program_id: Optional[int] = Query(None, gt=0),
    revenue_type: Optional[str] = Query(None),
    currency_id: Optional[int] = Query(None, gt=0),
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
    service: CooperativeRevenueEventService = Depends(get_revenue_event_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeRevenueEventSummaryResponse:
    """
    Return aggregated summary/report data for revenue events.
    """
    _extract_current_user_id(current_user)

    filters = CooperativeRevenueEventFilter(
        program_id=program_id,
        revenue_type=revenue_type,
        currency_id=currency_id,
        date_from=date_from,
        date_to=date_to,
        skip=0,
        limit=100,
    )
    return service.get_revenue_event_summary(filters=filters)


# ============================================================================
# SOURCE CALCULATION ENDPOINTS
# ============================================================================


@router.get(
    "/source-calculations/dividend-runs/{dividend_run_id}",
    response_model=CooperativeDividendRevenueCalculationResponse,
    summary="Get dividend run revenue calculation basis",
)
def get_dividend_run_revenue_calculation(
    dividend_run_id: int,
    service: CooperativeRevenueEventService = Depends(get_revenue_event_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeDividendRevenueCalculationResponse:
    """
    Return the revenue-related calculation basis for a dividend run.
    """
    _extract_current_user_id(current_user)
    return service.get_dividend_run_revenue_calculation(dividend_run_id=dividend_run_id)


@router.get(
    "/source-calculations/profit-distribution-runs/{profit_distribution_run_id}",
    response_model=CooperativeProfitDistributionRevenueCalculationResponse,
    summary="Get profit distribution revenue calculation basis",
)
def get_profit_distribution_revenue_calculation(
    profit_distribution_run_id: int,
    service: CooperativeRevenueEventService = Depends(get_revenue_event_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeProfitDistributionRevenueCalculationResponse:
    """
    Return the revenue-related calculation basis for a profit distribution run.
    """
    _extract_current_user_id(current_user)
    return service.get_profit_distribution_revenue_calculation(
        profit_distribution_run_id=profit_distribution_run_id
    )