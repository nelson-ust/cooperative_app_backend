#routes/cooperative_expense_category_routes.py
from __future__ import annotations

"""
routes/cooperative_expense_category_routes.py

API routes for the Cooperative Expense Category Module.

Purpose
-------
This module exposes HTTP endpoints for managing cooperative expense categories.

Covered capabilities
--------------------
- create expense category
- get expense category by ID
- update expense category
- deactivate expense category
- list expense categories by program
- lightweight category listing for expense creation

Architecture
------------
- Route layer parses transport input and resolves authenticated user IDs.
- Service layer owns validation and orchestration.
- Repository layer owns persistence.

Notes
-----
- Authentication is required for all endpoints here.
- Uniqueness validation is enforced in the service layer.
- Delete is implemented as soft delete / deactivation.
"""

from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user
from app.db.database import get_db
from app.repositories.cooperative_expense_category_repository import (
    CooperativeExpenseCategoryRepository,
)
from app.schemas.cooperative_expense_category_schemas import (
    CooperativeExpenseCategoryActionResponse,
    CooperativeExpenseCategoryCreateIn,
    CooperativeExpenseCategoryListResponse,
    CooperativeExpenseCategoryOptionListResponse,
    CooperativeExpenseCategoryRead,
    CooperativeExpenseCategoryUpdateIn,
)
from app.services.cooperative_expense_category_service import (
    CooperativeExpenseCategoryService,
)

router = APIRouter(
    # prefix="/cooperative/expense-categories",
    # tags=["Cooperative: Expense Categories"],
)


# ============================================================================
# DEPENDENCY HELPERS
# ============================================================================


def get_expense_category_service(
    db: Session = Depends(get_db),
) -> CooperativeExpenseCategoryService:
    """
    Provide a fully initialized expense category service.

    Args:
        db: Active SQLAlchemy session.

    Returns:
        CooperativeExpenseCategoryService instance.
    """
    repository = CooperativeExpenseCategoryRepository(db)
    return CooperativeExpenseCategoryService(repository)


def _extract_current_user_id(current_user: Any) -> int:
    """
    Extract authenticated internal user ID.

    Supported principal shapes
    --------------------------
    - dict with `id` or `user_id`
    - object with `.id` or `.user_id`

    Args:
        current_user: Authenticated principal.

    Returns:
        User ID.

    Raises:
        HTTPException: If user ID cannot be resolved.
    """
    if current_user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )

    # Dict-like principal support.
    if isinstance(current_user, dict):
        raw_user_id = current_user.get("user_id", current_user.get("id"))
        if raw_user_id is not None:
            try:
                return int(raw_user_id)
            except (TypeError, ValueError):
                pass

    # Object-like principal support.
    raw_user_id = getattr(current_user, "user_id", None)
    if raw_user_id is None:
        raw_user_id = getattr(current_user, "id", None)

    if raw_user_id is not None:
        try:
            return int(raw_user_id)
        except (TypeError, ValueError):
            pass

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Unable to resolve authenticated user ID.",
    )


# ============================================================================
# CRUD ROUTES
# ============================================================================


@router.post(
    "/cooperative/expense-categories/",
    response_model=CooperativeExpenseCategoryActionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create expense category",
)
def create_expense_category(
    payload: CooperativeExpenseCategoryCreateIn,
    service: CooperativeExpenseCategoryService = Depends(get_expense_category_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeExpenseCategoryActionResponse:
    """
    Create an expense category.

    Args:
        payload: Create payload.
        service: Expense category service dependency.
        current_user: Authenticated internal user.

    Returns:
        Category action response.
    """
    acting_user_id = _extract_current_user_id(current_user)
    return service.create_category(payload, acting_user_id=acting_user_id)


@router.get(
    "/cooperative/expense-categories/",
    response_model=CooperativeExpenseCategoryListResponse,
    summary="List expense categories by program",
)
def list_expense_categories(
    program_id: int = Query(..., gt=0, description="Cooperative program ID."),
    include_inactive: bool = Query(
        False,
        description="Whether to include inactive/deactivated categories.",
    ),
    search: Optional[str] = Query(
        None,
        description="Optional search term across code, name, and description.",
    ),
    skip: int = Query(0, ge=0, description="Pagination offset."),
    limit: int = Query(100, ge=1, le=500, description="Pagination size."),
    service: CooperativeExpenseCategoryService = Depends(get_expense_category_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeExpenseCategoryListResponse:
    """
    List expense categories for a program.

    Args:
        program_id: Cooperative program ID.
        include_inactive: Whether to include inactive categories.
        search: Optional search term.
        skip: Pagination offset.
        limit: Pagination limit.
        service: Expense category service dependency.
        current_user: Authenticated internal user.

    Returns:
        Category list response.
    """
    return service.list_categories(
        program_id=program_id,
        include_inactive=include_inactive,
        search=search,
        skip=skip,
        limit=limit,
    )


@router.get(
    "/cooperative/expense-categories/options",
    response_model=CooperativeExpenseCategoryOptionListResponse,
    summary="List active expense category options for expense creation",
)
def list_expense_category_options(
    program_id: int = Query(..., gt=0, description="Cooperative program ID."),
    service: CooperativeExpenseCategoryService = Depends(get_expense_category_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeExpenseCategoryOptionListResponse:
    """
    Return lightweight active category options for expense creation screens.

    This endpoint is intended for:
    - dropdowns
    - select controls
    - expense creation form category pickers

    Args:
        program_id: Cooperative program ID.
        service: Expense category service dependency.
        current_user: Authenticated internal user.

    Returns:
        Lightweight option list response.
    """
    return service.list_category_options(program_id=program_id)


@router.get(
    "/cooperative/expense-categories/{category_id}",
    response_model=CooperativeExpenseCategoryRead,
    summary="Get expense category by ID",
)
def get_expense_category(
    category_id: int,
    service: CooperativeExpenseCategoryService = Depends(get_expense_category_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeExpenseCategoryRead:
    """
    Fetch an expense category by ID.

    Args:
        category_id: Category primary key.
        service: Expense category service dependency.
        current_user: Authenticated internal user.

    Returns:
        Category read response.
    """
    return service.get_category(category_id)


@router.put(
    "/cooperative/expense-categories/{category_id}",
    response_model=CooperativeExpenseCategoryActionResponse,
    summary="Update expense category",
)
def update_expense_category(
    category_id: int,
    payload: CooperativeExpenseCategoryUpdateIn,
    service: CooperativeExpenseCategoryService = Depends(get_expense_category_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeExpenseCategoryActionResponse:
    """
    Update an expense category.

    Args:
        category_id: Category primary key.
        payload: Update payload.
        service: Expense category service dependency.
        current_user: Authenticated internal user.

    Returns:
        Category action response.
    """
    acting_user_id = _extract_current_user_id(current_user)
    return service.update_category(
        category_id,
        payload,
        acting_user_id=acting_user_id,
    )


@router.delete(
    "/cooperative/expense-categories/{category_id}",
    response_model=CooperativeExpenseCategoryActionResponse,
    summary="Deactivate expense category",
)
def delete_expense_category(
    category_id: int,
    service: CooperativeExpenseCategoryService = Depends(get_expense_category_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeExpenseCategoryActionResponse:
    """
    Soft delete (deactivate) an expense category.

    Why soft delete
    ---------------
    Categories may already be referenced by historical expense rows.
    Deactivation preserves historical integrity while removing the category
    from active selection lists.

    Args:
        category_id: Category primary key.
        service: Expense category service dependency.
        current_user: Authenticated internal user.

    Returns:
        Category action response.
    """
    acting_user_id = _extract_current_user_id(current_user)
    return service.delete_category(
        category_id,
        acting_user_id=acting_user_id,
    )


