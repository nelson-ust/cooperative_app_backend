from __future__ import annotations

"""
routes/cooperative_withdrawal_routes.py

API routes for the Cooperative Withdrawal module.

Purpose
-------
This router exposes HTTP endpoints for managing withdrawal requests and their
interaction with the generic cooperative approval workflow.

Capabilities
------------
- create withdrawal draft
- update withdrawal draft
- list withdrawals
- get single withdrawal
- submit withdrawal into workflow
- approve / reject / return / comment on workflow
- record payout/payment completion
- cancel withdrawal
- retrieve approval details

Architectural boundary
----------------------
These route handlers are intentionally thin.

They are responsible for:
- receiving validated request payloads
- resolving DB/service/authentication dependencies
- delegating business logic to the service layer
- returning structured responses

They are NOT responsible for:
- eligibility logic
- snapshot calculation
- workflow synchronization
- payout linkage validation

Those concerns belong to the repository/service layer.
"""

from typing import Optional

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_active_user, require_any_role
from app.db.database import get_db
from app.models.all_models import CooperativeWithdrawalStatus, User
from app.repositories.cooperative_withdrawal_repository import CooperativeWithdrawalRepository
from app.schemas.cooperative_withdrawal_schemas import (
    CooperativeWithdrawalApprovalDetailsOut,
    CooperativeWithdrawalApproveIn,
    CooperativeWithdrawalCancelIn,
    CooperativeWithdrawalCommentIn,
    CooperativeWithdrawalCreate,
    CooperativeWithdrawalListItemOut,
    CooperativeWithdrawalOut,
    CooperativeWithdrawalPayoutIn,
    CooperativeWithdrawalRejectIn,
    CooperativeWithdrawalReturnIn,
    CooperativeWithdrawalSubmitIn,
    CooperativeWithdrawalUpdate,
)
from app.services.cooperative_withdrawal_service import CooperativeWithdrawalService

router = APIRouter(
    # prefix="/cooperative-withdrawals",
    # tags=["Cooperative: Withdrawals"],
)


def get_cooperative_withdrawal_service(
    db: Session = Depends(get_db),
) -> CooperativeWithdrawalService:
    """
    Dependency factory for the cooperative withdrawal service.

    This centralizes service construction and keeps route handlers clean.
    """
    return CooperativeWithdrawalService(CooperativeWithdrawalRepository(db))


# ============================================================================
# Core CRUD endpoints
# ============================================================================

@router.post(
    "/cooperative-withdrawals/",
    response_model=CooperativeWithdrawalOut,
    status_code=status.HTTP_201_CREATED,
)
def create_cooperative_withdrawal(
    payload: CooperativeWithdrawalCreate,
    service: CooperativeWithdrawalService = Depends(get_cooperative_withdrawal_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Create a withdrawal draft.

    Downstream behavior includes:
    - contributor/program validation
    - contribution balance snapshot capture
    - outstanding loan balance snapshot capture
    - eligibility evaluation
    - linked generic request creation
    """
    return service.create_withdrawal(payload=payload, current_user=current_user)


@router.patch(
    "/cooperative-withdrawals/{withdrawal_id}",
    response_model=CooperativeWithdrawalOut,
)
def update_cooperative_withdrawal(
    withdrawal_id: int,
    payload: CooperativeWithdrawalUpdate,
    service: CooperativeWithdrawalService = Depends(get_cooperative_withdrawal_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Update a draft withdrawal request.

    Only editable withdrawal-domain states are allowed by the repository.
    """
    return service.update_withdrawal(
        withdrawal_id=withdrawal_id,
        payload=payload,
        current_user=current_user,
    )


@router.get("/cooperative-withdrawals/", response_model=list[CooperativeWithdrawalListItemOut])
def list_cooperative_withdrawals(
    program_id: Optional[int] = Query(default=None, gt=0),
    contributor_id: Optional[int] = Query(default=None, gt=0),
    status_value: Optional[CooperativeWithdrawalStatus] = Query(default=None),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    service: CooperativeWithdrawalService = Depends(get_cooperative_withdrawal_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    List withdrawal requests with optional filters.

    Query options
    -------------
    - `program_id`
    - `contributor_id`
    - `status_value`
    - `skip`
    - `limit`
    """
    _ = current_user
    return service.list_withdrawals(
        program_id=program_id,
        contributor_id=contributor_id,
        status_value=status_value,
        skip=skip,
        limit=limit,
    )


@router.get("/cooperative-withdrawals/{withdrawal_id}", response_model=CooperativeWithdrawalOut)
def get_cooperative_withdrawal(
    withdrawal_id: int,
    include_approval_details: bool = Query(default=True),
    service: CooperativeWithdrawalService = Depends(get_cooperative_withdrawal_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Retrieve a single withdrawal request by id.

    Optional behavior
    -----------------
    When `include_approval_details=true`, the route attaches generic workflow
    approval details to the response payload.
    """
    _ = current_user

    withdrawal = service.get_withdrawal(withdrawal_id)

    if include_approval_details and withdrawal.request_id:
        approval_details = service.get_approval_details(withdrawal_id)
        setattr(withdrawal, "approval_details", approval_details)

    return withdrawal


# ============================================================================
# Generic workflow action endpoints
# ============================================================================

@router.post(
    "/{withdrawal_id}/submit",
    response_model=CooperativeWithdrawalOut,
)
def submit_cooperative_withdrawal(
    withdrawal_id: int,
    payload: CooperativeWithdrawalSubmitIn,
    service: CooperativeWithdrawalService = Depends(get_cooperative_withdrawal_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Submit the withdrawal request into the generic cooperative workflow.
    """
    return service.submit_withdrawal(
        withdrawal_id=withdrawal_id,
        payload=payload,
        current_user=current_user,
    )


@router.post(
    "/cooperative-withdrawals/{withdrawal_id}/workflow/approve",
    response_model=CooperativeWithdrawalOut,
    dependencies=[
        Depends(
            require_any_role(
                ["FINANCIAL_SECRETARY", "TREASURER", "PRESIDENT", "FINANCE_OFFICER", "AUDITOR"]
            )
        )
    ],
)
def approve_cooperative_withdrawal_workflow_step(
    withdrawal_id: int,
    payload: CooperativeWithdrawalApproveIn,
    service: CooperativeWithdrawalService = Depends(get_cooperative_withdrawal_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Approve the current workflow step for a withdrawal request.

    Coarse-grained role checks are enforced here, while precise step-level
    eligibility remains enforced by the repository/workflow utility.
    """
    return service.approve_withdrawal_workflow_step(
        withdrawal_id=withdrawal_id,
        payload=payload,
        current_user=current_user,
    )


@router.post(
    "/cooperative-withdrawals/{withdrawal_id}/workflow/reject",
    response_model=CooperativeWithdrawalOut,
    dependencies=[
        Depends(
            require_any_role(
                ["FINANCIAL_SECRETARY", "TREASURER", "PRESIDENT", "FINANCE_OFFICER", "AUDITOR"]
            )
        )
    ],
)
def reject_cooperative_withdrawal_workflow_step(
    withdrawal_id: int,
    payload: CooperativeWithdrawalRejectIn,
    service: CooperativeWithdrawalService = Depends(get_cooperative_withdrawal_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Reject the current workflow step for a withdrawal request.
    """
    return service.reject_withdrawal_workflow_step(
        withdrawal_id=withdrawal_id,
        payload=payload,
        current_user=current_user,
    )


@router.post(
    "/cooperative-withdrawals/{withdrawal_id}/workflow/return",
    response_model=CooperativeWithdrawalOut,
    dependencies=[
        Depends(
            require_any_role(
                ["FINANCIAL_SECRETARY", "TREASURER", "PRESIDENT", "FINANCE_OFFICER", "AUDITOR"]
            )
        )
    ],
)
def return_cooperative_withdrawal_for_correction(
    withdrawal_id: int,
    payload: CooperativeWithdrawalReturnIn,
    service: CooperativeWithdrawalService = Depends(get_cooperative_withdrawal_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Return the withdrawal request for correction.

    The generic request may move into `RETURNED_FOR_CORRECTION`, while the
    withdrawal-domain record returns to its editable draft-style state.
    """
    return service.return_withdrawal_for_correction(
        withdrawal_id=withdrawal_id,
        payload=payload,
        current_user=current_user,
    )


@router.post(
    "/cooperative-withdrawals/{withdrawal_id}/workflow/comment",
    response_model=CooperativeWithdrawalOut,
)
def comment_on_cooperative_withdrawal_workflow(
    withdrawal_id: int,
    payload: CooperativeWithdrawalCommentIn,
    service: CooperativeWithdrawalService = Depends(get_cooperative_withdrawal_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Add a non-terminal workflow comment to the withdrawal request.
    """
    return service.comment_on_withdrawal_workflow(
        withdrawal_id=withdrawal_id,
        payload=payload,
        current_user=current_user,
    )


# ============================================================================
# Payout / cancellation endpoints
# ============================================================================

@router.post(
    "/cooperative-withdrawals/{withdrawal_id}/payout",
    response_model=CooperativeWithdrawalOut,
    dependencies=[
        Depends(
            require_any_role(
                ["TREASURER", "FINANCE_OFFICER", "PRESIDENT"]
            )
        )
    ],
)
def record_cooperative_withdrawal_payout(
    withdrawal_id: int,
    payload: CooperativeWithdrawalPayoutIn,
    service: CooperativeWithdrawalService = Depends(get_cooperative_withdrawal_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Record payout/payment completion for an approved withdrawal request.

    Downstream behavior includes:
    - optional transition through PROCESSING
    - wallet transaction validation
    - payout reference capture
    - payout_wallet_tx_id linkage
    - final status transition to PAID
    """
    return service.record_payout(
        withdrawal_id=withdrawal_id,
        payload=payload,
        current_user=current_user,
    )


@router.post(
    "/cooperative-withdrawals/{withdrawal_id}/cancel",
    response_model=CooperativeWithdrawalOut,
)
def cancel_cooperative_withdrawal(
    withdrawal_id: int,
    payload: CooperativeWithdrawalCancelIn,
    service: CooperativeWithdrawalService = Depends(get_cooperative_withdrawal_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Cancel a withdrawal request where cancellation is still allowed.
    """
    return service.cancel_withdrawal(
        withdrawal_id=withdrawal_id,
        payload=payload,
        current_user=current_user,
    )


# ============================================================================
# Approval details endpoint
# ============================================================================

@router.get(
    "/cooperative-withdrawals/{withdrawal_id}/approval-details",
    response_model=CooperativeWithdrawalApprovalDetailsOut,
)
def get_cooperative_withdrawal_approval_details(
    withdrawal_id: int,
    service: CooperativeWithdrawalService = Depends(get_cooperative_withdrawal_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Retrieve focused approval details for the withdrawal request.
    """
    _ = current_user
    return service.get_approval_details(withdrawal_id)