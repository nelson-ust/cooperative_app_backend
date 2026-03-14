# routes/cooperative_income_transaction_routes.py
from __future__ import annotations

"""
routes/cooperative_income_transaction_routes.py

API routes for the Cooperative Income Transaction Module.

Purpose
-------
This module exposes HTTP endpoints for:

- recording income transactions
- fetching one income transaction
- listing/filtering income transactions
- verifying income transactions
- rejecting income transactions
- summary/reporting by date, type, program, and currency

Route-layer responsibilities
----------------------------
- request parsing
- dependency injection
- response typing
- authenticated principal extraction

Business rules, authorization, and DB orchestration remain in the service layer.
"""

from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user
from app.db.database import get_db
from app.repositories.cooperative_income_transaction_repository import (
    CooperativeIncomeTransactionRepository,
)
from app.schemas.cooperative_income_transaction_schemas import (
    CooperativeIncomeTransactionActionResponse,
    CooperativeIncomeTransactionCreateIn,
    CooperativeIncomeTransactionFilter,
    CooperativeIncomeTransactionListResponse,
    CooperativeIncomeTransactionRead,
    CooperativeIncomeTransactionRejectIn,
    CooperativeIncomeTransactionSummaryResponse,
    CooperativeIncomeTransactionVerifyIn,
)
from app.services.cooperative_income_transaction_service import (
    CooperativeIncomeTransactionService,
)


router = APIRouter(
    # prefix="/cooperative/income-transactions",
    # tags=["Cooperative Income Transactions"],
)


# ============================================================================
# DEPENDENCY HELPERS
# ============================================================================


def get_income_transaction_service(
    db: Session = Depends(get_db),
) -> CooperativeIncomeTransactionService:
    """
    Provide a fully initialized income transaction service.

    Args:
        db: Active SQLAlchemy session.

    Returns:
        Service instance.
    """
    repository = CooperativeIncomeTransactionRepository(db)
    return CooperativeIncomeTransactionService(repository)


def _extract_current_user_id(current_user: Any) -> int:
    """
    Extract authenticated user ID from different principal shapes.

    Supported shapes
    ----------------
    - ORM user instance
    - Pydantic user schema with `.id`
    - dict-like principal with `id`

    Args:
        current_user: Authenticated principal.

    Returns:
        Integer user ID.

    Raises:
        HTTPException: If the principal cannot be resolved.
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
# CRUD / ACTION ENDPOINTS
# ============================================================================


@router.post(
    "/cooperative/income-transactions/",
    response_model=CooperativeIncomeTransactionActionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Record a cooperative income transaction",
)
def create_income_transaction(
    payload: CooperativeIncomeTransactionCreateIn,
    service: CooperativeIncomeTransactionService = Depends(get_income_transaction_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeIncomeTransactionActionResponse:
    """
    Record a new cooperative income transaction.

    This endpoint supports linkage to:
    - a contribution record
    - a loan record

    depending on the source_type and the financial context.
    """
    acting_user_id = _extract_current_user_id(current_user)
    return service.create_income_transaction(
        payload=payload,
        acting_user_id=acting_user_id,
    )


@router.get(
    "/cooperative/income-transactions/{income_transaction_id}",
    response_model=CooperativeIncomeTransactionRead,
    summary="Get one income transaction by ID",
)
def get_income_transaction(
    income_transaction_id: int,
    service: CooperativeIncomeTransactionService = Depends(get_income_transaction_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeIncomeTransactionRead:
    """
    Fetch one cooperative income transaction by ID.
    """
    _extract_current_user_id(current_user)
    return service.get_income_transaction(
        income_transaction_id=income_transaction_id,
    )


@router.get(
    "/cooperative/income-transactions/",
    response_model=CooperativeIncomeTransactionListResponse,
    summary="List cooperative income transactions",
)
def list_income_transactions(
    program_id: Optional[int] = Query(None, gt=0),
    currency_id: Optional[int] = Query(None, gt=0),
    source_type: Optional[str] = Query(None),
    verification_status: Optional[str] = Query(None),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    service: CooperativeIncomeTransactionService = Depends(get_income_transaction_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeIncomeTransactionListResponse:
    """
    List cooperative income transactions with filters.

    Supported filters
    -----------------
    - program_id
    - currency_id
    - source_type
    - verification_status
    - date_from
    - date_to
    """
    _extract_current_user_id(current_user)

    payload = CooperativeIncomeTransactionFilter(
        program_id=program_id,
        currency_id=currency_id,
        source_type=source_type,
        verification_status=verification_status,
        date_from=date_from,
        date_to=date_to,
        skip=skip,
        limit=limit,
    )
    return service.list_income_transactions(filters=payload)


@router.post(
    "/cooperative/income-transactions/{income_transaction_id}/verify",
    response_model=CooperativeIncomeTransactionActionResponse,
    summary="Verify an income transaction",
)
def verify_income_transaction(
    income_transaction_id: int,
    payload: CooperativeIncomeTransactionVerifyIn,
    service: CooperativeIncomeTransactionService = Depends(get_income_transaction_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeIncomeTransactionActionResponse:
    """
    Verify a cooperative income transaction.
    """
    acting_user_id = _extract_current_user_id(current_user)
    return service.verify_income_transaction(
        income_transaction_id=income_transaction_id,
        payload=payload,
        acting_user_id=acting_user_id,
    )


@router.post(
    "/cooperative/income-transactions/{income_transaction_id}/reject",
    response_model=CooperativeIncomeTransactionActionResponse,
    summary="Reject an income transaction",
)
def reject_income_transaction(
    income_transaction_id: int,
    payload: CooperativeIncomeTransactionRejectIn,
    service: CooperativeIncomeTransactionService = Depends(get_income_transaction_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeIncomeTransactionActionResponse:
    """
    Reject a cooperative income transaction.
    """
    acting_user_id = _extract_current_user_id(current_user)
    return service.reject_income_transaction(
        income_transaction_id=income_transaction_id,
        payload=payload,
        acting_user_id=acting_user_id,
    )


# ============================================================================
# REPORTING ENDPOINTS
# ============================================================================


@router.get(
    "/cooperative/income-transactions/summary/report",
    response_model=CooperativeIncomeTransactionSummaryResponse,
    summary="Get income transaction summary report",
)
def get_income_transaction_summary(
    program_id: Optional[int] = Query(None, gt=0),
    currency_id: Optional[int] = Query(None, gt=0),
    source_type: Optional[str] = Query(None),
    verification_status: Optional[str] = Query(None),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    service: CooperativeIncomeTransactionService = Depends(get_income_transaction_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeIncomeTransactionSummaryResponse:
    """
    Return aggregate summary/reporting data for income transactions.

    This supports reporting by:
    - date range
    - source type
    - program
    - currency
    - verification status
    """
    _extract_current_user_id(current_user)

    payload = CooperativeIncomeTransactionFilter(
        program_id=program_id,
        currency_id=currency_id,
        source_type=source_type,
        verification_status=verification_status,
        date_from=date_from,
        date_to=date_to,
        skip=0,
        limit=100,
    )
    return service.get_income_transaction_summary(filters=payload)