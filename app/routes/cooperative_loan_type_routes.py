from __future__ import annotations

"""
routes/cooperative_loan_type_routes.py

API routes for the Cooperative Loan Type module.

Purpose
-------
This router exposes endpoints for managing `CooperativeLoanType` records.

Capabilities
------------
- create loan types
- update loan types
- list loan types
- get a single loan type
- get loan type configuration used during loan creation

Architectural boundary
----------------------
These route handlers are intentionally thin.

They are responsible for:
- receiving validated request payloads
- resolving dependencies such as database session and authenticated user
- delegating business logic to the service layer
- returning structured responses

They are NOT responsible for:
- uniqueness validation
- tenure / amount rule validation
- persistence logic

Those responsibilities belong to the repository/service layer.
"""

from typing import Optional

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_active_user, require_any_role
from app.db.database import get_db
from app.models.all_models import User
from app.repositories.cooperative_loan_type_repository import CooperativeLoanTypeRepository
from app.schemas.cooperative_loan_type_schemas import (
    CooperativeLoanTypeConfigOut,
    CooperativeLoanTypeCreate,
    CooperativeLoanTypeListItemOut,
    CooperativeLoanTypeOut,
    CooperativeLoanTypeUpdate,
)
from app.services.cooperative_loan_type_service import CooperativeLoanTypeService

router = APIRouter(
    # prefix="/cooperative-loan-types",
    # tags=["Cooperative Loan Types"],
)


def get_cooperative_loan_type_service(
    db: Session = Depends(get_db),
) -> CooperativeLoanTypeService:
    """
    Dependency factory for the cooperative loan type service.

    This keeps route handlers small by centralizing service construction.
    """
    return CooperativeLoanTypeService(CooperativeLoanTypeRepository(db))


@router.post(
    "/cooperative-loan-types/",
    response_model=CooperativeLoanTypeOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[
        Depends(
            require_any_role(
                ["PRESIDENT", "TREASURER", "FINANCE_OFFICER", "FINANCIAL_SECRETARY"]
            )
        )
    ],
)
def create_cooperative_loan_type(
    payload: CooperativeLoanTypeCreate,
    service: CooperativeLoanTypeService = Depends(get_cooperative_loan_type_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Create a cooperative loan type.

    Authorization
    -------------
    Restricted to governance/finance-style roles because loan types affect loan
    validation and computation rules across the program.
    """
    _ = current_user
    return service.create_loan_type(payload)


@router.patch(
    "/cooperative-loan-types/{loan_type_id}",
    response_model=CooperativeLoanTypeOut,
    dependencies=[
        Depends(
            require_any_role(
                ["PRESIDENT", "TREASURER", "FINANCE_OFFICER", "FINANCIAL_SECRETARY"]
            )
        )
    ],
)
def update_cooperative_loan_type(
    loan_type_id: int,
    payload: CooperativeLoanTypeUpdate,
    service: CooperativeLoanTypeService = Depends(get_cooperative_loan_type_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Update a cooperative loan type.

    Partial updates are supported. Only supplied fields are changed.
    """
    _ = current_user
    return service.update_loan_type(loan_type_id, payload)


@router.get("/cooperative-loan-types/", response_model=list[CooperativeLoanTypeListItemOut])
def list_cooperative_loan_types(
    program_id: Optional[int] = Query(default=None, gt=0),
    include_inactive: bool = Query(default=False),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    service: CooperativeLoanTypeService = Depends(get_cooperative_loan_type_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    List cooperative loan types with optional filters.

    Query options
    -------------
    - `program_id`: restrict to a specific program
    - `include_inactive`: include inactive loan types
    - `skip`, `limit`: pagination controls
    """
    _ = current_user
    return service.list_loan_types(
        program_id=program_id,
        include_inactive=include_inactive,
        skip=skip,
        limit=limit,
    )


@router.get("/cooperative-loan-types/{loan_type_id}", response_model=CooperativeLoanTypeOut)
def get_cooperative_loan_type(
    loan_type_id: int,
    service: CooperativeLoanTypeService = Depends(get_cooperative_loan_type_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Retrieve a single cooperative loan type by id.
    """
    _ = current_user
    return service.get_loan_type(loan_type_id)


@router.get("/cooperative-loan-types/{loan_type_id}/config", response_model=CooperativeLoanTypeConfigOut)
def get_cooperative_loan_type_config(
    loan_type_id: int,
    service: CooperativeLoanTypeService = Depends(get_cooperative_loan_type_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Retrieve the focused loan type configuration used during loan creation.

    Why this endpoint exists
    ------------------------
    Loan creation screens and downstream loan validation/computation logic often
    need just the configuration payload of a loan type. This endpoint exposes
    that contract directly.
    """
    _ = current_user
    return service.get_loan_type_config(loan_type_id)