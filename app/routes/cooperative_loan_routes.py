from __future__ import annotations

"""
routes/cooperative_loan_routes.py

API routes for the Cooperative Loan Management module.

Purpose
-------
This router exposes the HTTP interface for all major loan-related operations,
including:

- loan draft creation and update
- guarantor assignment and guarantor responses
- committee decision recording
- computation of loan terms
- repayment schedule generation
- repayment posting
- employee non-member verification
- submission into the generic cooperative workflow
- workflow step actions (approve, reject, return, comment)
- approval details retrieval
- post-approval lifecycle actions such as disbursement, cancellation, and defaulting

Architectural role
------------------
These route handlers are intentionally thin.

They are responsible for:
- receiving validated request payloads
- resolving dependencies such as database session and authenticated user
- calling the service layer with clear method intent
- returning service results to the client

They are NOT responsible for:
- business-rule orchestration
- workflow logic
- SQLAlchemy persistence details
- complex validation beyond request-schema validation

Those responsibilities belong to:
- the service layer for application-level orchestration
- the repository layer for loan-domain persistence and workflow coordination
- the generic workflow utility for shared approval-flow behavior

Authorization model
-------------------
Route-level authorization is layered in two ways:

1. `get_current_active_user`
   Ensures the caller is authenticated and active.

2. `require_any_role(...)`
   Provides coarse-grained capability checks for sensitive actions such as:
   - committee decisions
   - finance computations
   - schedule generation
   - repayment posting
   - disbursement
   - defaulting

Note
----
Actual step-level approval authorization is still enforced by the generic
workflow utility and repository logic, because approval eligibility depends on
the currently active workflow step and assignee resolution.
"""

from typing import List, Optional

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.auth.dependencies import (
    get_current_active_user,
    require_any_role,
)
from app.db.database import get_db
from app.models.all_models import CooperativeLoanStatus, User
from app.repositories.cooperative_loan_repository import CooperativeLoanRepository
from app.schemas.cooperative_loan_schemas import (
    CooperativeLoanApprovalDetailsOut,
    CooperativeLoanCommitteeDecisionIn,
    CooperativeLoanComputeIn,
    CooperativeLoanCreate,
    CooperativeLoanDisburseIn,
    CooperativeLoanEmployeeNonMemberVerificationIn,
    CooperativeLoanGuarantorCreate,
    CooperativeLoanGuarantorReplaceIn,
    CooperativeLoanListItem,
    CooperativeLoanOut,
    CooperativeLoanRepaymentCreate,
    CooperativeLoanScheduleGenerateIn,
    CooperativeLoanUpdate,
    CooperativeLoanWorkflowApproveIn,
    CooperativeLoanWorkflowCommentIn,
    CooperativeLoanWorkflowRejectIn,
    CooperativeLoanWorkflowReturnIn,
    CooperativeLoanWorkflowSubmitIn,
)
from app.services.cooperative_loan_service import CooperativeLoanService

# -----------------------------------------------------------------------------
# Router declaration
# -----------------------------------------------------------------------------
# All endpoints in this module are grouped under the "Cooperative Loans" tag
# and share the "/cooperative-loans" URL prefix.
router = APIRouter(
    # prefix="/cooperative-loans",
    # tags=["Cooperative Loans"],
)


def get_cooperative_loan_service(
    db: Session = Depends(get_db),
) -> CooperativeLoanService:
    """
    Dependency factory for the CooperativeLoanService.

    Why this helper exists
    ----------------------
    FastAPI dependency injection is used here to:
    - create a repository with the current request-scoped DB session
    - wrap that repository in the service layer
    - keep route handlers small and clean

    Parameters
    ----------
    db:
        The SQLAlchemy session provided by the `get_db` dependency.

    Returns
    -------
    CooperativeLoanService
        A service instance ready for route use.
    """
    return CooperativeLoanService(CooperativeLoanRepository(db))


# ============================================================================
# Core loan CRUD endpoints
# ============================================================================

@router.post("/cooperative-loans/", response_model=CooperativeLoanOut, status_code=status.HTTP_201_CREATED)
def create_cooperative_loan(
    payload: CooperativeLoanCreate,
    service: CooperativeLoanService = Depends(get_cooperative_loan_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Create a new cooperative loan draft.

    What this endpoint does
    -----------------------
    - validates the incoming payload using `CooperativeLoanCreate`
    - ensures the caller is authenticated
    - delegates the full business orchestration to the service/repository layer

    Expected business outcomes
    --------------------------
    The downstream repository is responsible for:
    - borrower validation
    - guarantor requirement determination
    - employee non-member verification requirement determination
    - material-loan vendor validation
    - loan draft creation
    - linked generic `CooperativeRequest` creation
    - optional guarantor assignment
    - initial loan event logging

    Returns
    -------
    CooperativeLoanOut
        The created loan detail payload.
    """
    return service.create_loan(payload=payload, current_user=current_user)


@router.get("/cooperative-loans/", response_model=List[CooperativeLoanListItem])
def list_cooperative_loans(
    program_id: Optional[int] = Query(default=None, gt=0),
    borrower_contributor_id: Optional[int] = Query(default=None, gt=0),
    status_value: Optional[CooperativeLoanStatus] = Query(default=None),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    service: CooperativeLoanService = Depends(get_cooperative_loan_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    List cooperative loans with optional filtering.

    Supported filters
    -----------------
    - `program_id`
    - `borrower_contributor_id`
    - `status_value`

    Pagination
    ----------
    Uses offset/limit style pagination through:
    - `skip`
    - `limit`

    Authentication
    --------------
    The caller must be authenticated, even though this route currently does not
    apply more granular record-level access restrictions.

    Returns
    -------
    list[CooperativeLoanListItem]
        A lightweight list of loan records.
    """
    # Authentication is intentionally enforced even though the current route
    # does not yet use `current_user` directly for record scoping.
    _ = current_user

    return service.list_loans(
        program_id=program_id,
        borrower_contributor_id=borrower_contributor_id,
        status_value=status_value,
        skip=skip,
        limit=limit,
    )


@router.get("/cooperative-loans/{loan_id}", response_model=CooperativeLoanOut)
def get_cooperative_loan(
    loan_id: int,
    include_approval_details: bool = Query(default=True),
    service: CooperativeLoanService = Depends(get_cooperative_loan_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Retrieve a single loan by id.

    Optional behavior
    -----------------
    When `include_approval_details=true`, the route also attaches the generic
    workflow approval details linked to the loan's `CooperativeRequest`.

    Why this is handled here
    ------------------------
    The core loan retrieval and the approval-details retrieval are conceptually
    separate read operations. The route combines them only when requested so
    consumers can choose whether they want the richer payload.

    Parameters
    ----------
    loan_id:
        The id of the loan to retrieve.
    include_approval_details:
        Whether to attach workflow approval details.

    Returns
    -------
    CooperativeLoanOut
        The loan detail response.
    """
    _ = current_user

    loan = service.get_loan(loan_id)

    if include_approval_details and loan.request_id:
        # Dynamically attach the approval details to the ORM object so the
        # response schema can serialize the extra structure.
        approval_details = service.get_approval_details(loan_id)
        setattr(loan, "approval_details", approval_details)

    return loan


@router.patch("/cooperative-loans/{loan_id}", response_model=CooperativeLoanOut)
def update_cooperative_loan(
    loan_id: int,
    payload: CooperativeLoanUpdate,
    service: CooperativeLoanService = Depends(get_cooperative_loan_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Update a draft or returned loan.

    Business rule
    -------------
    The repository enforces that only loans in editable states such as:
    - DRAFT
    - RETURNED

    can be updated.

    Returns
    -------
    CooperativeLoanOut
        The updated loan detail response.
    """
    return service.update_loan(
        loan_id=loan_id,
        payload=payload,
        current_user=current_user,
    )


# ============================================================================
# Guarantor management endpoints
# ============================================================================

@router.put("/cooperative-loans/{loan_id}/guarantors", response_model=CooperativeLoanOut)
def replace_loan_guarantors(
    loan_id: int,
    payload: List[CooperativeLoanGuarantorCreate],
    service: CooperativeLoanService = Depends(get_cooperative_loan_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Replace the full guarantor set for a loan.

    Typical use cases
    -----------------
    - assign guarantors during draft creation/editing
    - revise guarantors after return-for-correction
    - reset guarantors before submission

    Returns
    -------
    CooperativeLoanOut
        The updated loan detail response.
    """
    return service.replace_guarantors(
        loan_id=loan_id,
        guarantors=payload,
        current_user=current_user,
    )


@router.post(
    "/cooperative-loans/{loan_id}/guarantors/{guarantor_contributor_id}/approve",
    response_model=CooperativeLoanOut,
)
def approve_as_guarantor(
    loan_id: int,
    guarantor_contributor_id: int,
    payload: CooperativeLoanWorkflowCommentIn,
    service: CooperativeLoanService = Depends(get_cooperative_loan_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Record a guarantor approval response.

    Why contributor id is in the path
    ---------------------------------
    The route explicitly targets the guarantor contributor responding to the
    request, making the action intention obvious.

    Returns
    -------
    CooperativeLoanOut
        The updated loan detail response.
    """
    return service.guarantor_respond(
        loan_id=loan_id,
        guarantor_contributor_id=guarantor_contributor_id,
        approve=True,
        note=payload.note,
        current_user=current_user,
    )


@router.post(
    "/cooperative-loans/{loan_id}/guarantors/{guarantor_contributor_id}/reject",
    response_model=CooperativeLoanOut,
)
def reject_as_guarantor(
    loan_id: int,
    guarantor_contributor_id: int,
    payload: CooperativeLoanWorkflowRejectIn,
    service: CooperativeLoanService = Depends(get_cooperative_loan_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Record a guarantor rejection response.

    Important business note
    -----------------------
    A guarantor rejection may block or terminate the loan's approval path,
    depending on repository logic and the loan's current state.

    Returns
    -------
    CooperativeLoanOut
        The updated loan detail response.
    """
    return service.guarantor_respond(
        loan_id=loan_id,
        guarantor_contributor_id=guarantor_contributor_id,
        approve=False,
        note=payload.note,
        current_user=current_user,
    )


@router.post("/cooperative-loans/{loan_id}/guarantors/replace", response_model=CooperativeLoanOut)
def replace_single_guarantor(
    loan_id: int,
    payload: CooperativeLoanGuarantorReplaceIn,
    service: CooperativeLoanService = Depends(get_cooperative_loan_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Replace one guarantor slot on a loan.

    This is useful when:
    - one guarantor declines
    - a guarantor becomes unavailable
    - the borrower or admin wants to nominate a replacement

    Returns
    -------
    CooperativeLoanOut
        The updated loan detail response.
    """
    return service.replace_single_guarantor(
        loan_id=loan_id,
        guarantor_no=payload.guarantor_no,
        replacement_guarantor_contributor_id=payload.replacement_guarantor_contributor_id,
        note=payload.note,
        current_user=current_user,
    )


# ============================================================================
# Committee operations
# ============================================================================

@router.post(
    "/cooperative-loans/{loan_id}/committee-decision",
    response_model=CooperativeLoanOut,
    dependencies=[
        Depends(
            require_any_role(
                ["LOAN_COMMITTEE_MEMBER", "LOAN_COMMITTEE_CHAIR", "PRESIDENT"]
            )
        )
    ],
)
def record_committee_decision(
    loan_id: int,
    payload: CooperativeLoanCommitteeDecisionIn,
    service: CooperativeLoanService = Depends(get_cooperative_loan_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Record a committee decision for a loan.

    Authorization
    -------------
    This route applies a coarse-grained role check to ensure only users with
    recognized committee/presidential roles can call it.

    Why this endpoint exists separately
    -----------------------------------
    Some organizations want a domain-level committee decision record even when
    committee approvals are also represented in the generic workflow.

    Returns
    -------
    CooperativeLoanOut
        The updated loan detail response.
    """
    return service.record_committee_decision(
        loan_id=loan_id,
        payload=payload,
        current_user=current_user,
    )


# ============================================================================
# Computation / schedule / repayment endpoints
# ============================================================================

@router.post(
    "/cooperative-loans/{loan_id}/compute",
    response_model=CooperativeLoanOut,
    dependencies=[
        Depends(
            require_any_role(
                ["FINANCIAL_SECRETARY", "TREASURER", "FINANCE_OFFICER", "PRESIDENT"]
            )
        )
    ],
)
def compute_loan_terms(
    loan_id: int,
    payload: CooperativeLoanComputeIn,
    service: CooperativeLoanService = Depends(get_cooperative_loan_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Compute or recompute loan terms.

    Typical use cases
    -----------------
    - pre-approval financial analysis
    - recomputation after approved amount changes
    - confirmation of final payable and installment values

    Returns
    -------
    CooperativeLoanOut
        The updated loan detail response.
    """
    return service.compute_loan_terms(
        loan_id=loan_id,
        payload=payload,
        current_user=current_user,
    )


@router.post(
    "/cooperative-loans/{loan_id}/schedule/generate",
    response_model=CooperativeLoanOut,
    dependencies=[
        Depends(
            require_any_role(
                ["FINANCIAL_SECRETARY", "TREASURER", "FINANCE_OFFICER"]
            )
        )
    ],
)
def generate_repayment_schedule(
    loan_id: int,
    payload: CooperativeLoanScheduleGenerateIn,
    service: CooperativeLoanService = Depends(get_cooperative_loan_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Generate or regenerate a repayment schedule for a loan.

    Authorization
    -------------
    Restricted to finance-oriented roles since schedule generation affects the
    repayment structure the organization will track.

    Returns
    -------
    CooperativeLoanOut
        The updated loan detail response.
    """
    return service.generate_repayment_schedule(
        loan_id=loan_id,
        payload=payload,
        current_user=current_user,
    )


@router.post(
    "/cooperative-loans/{loan_id}/repayments",
    response_model=CooperativeLoanOut,
    dependencies=[
        Depends(
            require_any_role(
                ["FINANCIAL_SECRETARY", "TREASURER", "FINANCE_OFFICER"]
            )
        )
    ],
)
def post_loan_repayment(
    loan_id: int,
    payload: CooperativeLoanRepaymentCreate,
    service: CooperativeLoanService = Depends(get_cooperative_loan_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Post a repayment against a loan.

    Repository behavior includes
    ----------------------------
    - creating a repayment row
    - optionally updating a specific schedule row
    - updating lifecycle status such as ACTIVE or COMPLETED where applicable

    Returns
    -------
    CooperativeLoanOut
        The updated loan detail response.
    """
    return service.post_repayment(
        loan_id=loan_id,
        payload=payload,
        current_user=current_user,
    )


# ============================================================================
# Verification endpoint
# ============================================================================

@router.post(
    "/cooperative-loans/{loan_id}/verify-employee-non-member",
    response_model=CooperativeLoanOut,
    dependencies=[
        Depends(
            require_any_role(
                ["FINANCIAL_SECRETARY", "TREASURER", "PRESIDENT"]
            )
        )
    ],
)
def verify_employee_non_member(
    loan_id: int,
    payload: CooperativeLoanEmployeeNonMemberVerificationIn,
    service: CooperativeLoanService = Depends(get_cooperative_loan_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Explicitly mark employee non-member verification as completed.

    Why this endpoint exists
    ------------------------
    Some borrower scenarios require explicit verification before submission or
    approval. This route provides a clean dedicated action for that step.

    Returns
    -------
    CooperativeLoanOut
        The updated loan detail response.
    """
    return service.verify_employee_non_member(
        loan_id=loan_id,
        payload=payload,
        current_user=current_user,
    )


# ============================================================================
# Generic workflow endpoints
# ============================================================================

@router.post("/cooperative-loans/{loan_id}/submit", response_model=CooperativeLoanOut)
def submit_loan_to_workflow(
    loan_id: int,
    payload: CooperativeLoanWorkflowSubmitIn,
    service: CooperativeLoanService = Depends(get_cooperative_loan_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Submit a loan into the generic cooperative approval workflow.

    The repository/service layer handles:
    - submission readiness validation
    - default/custom approval flow resolution
    - request submission into generic workflow
    - synchronization of loan status and event history

    Returns
    -------
    CooperativeLoanOut
        The updated loan detail response.
    """
    return service.submit_loan(
        loan_id=loan_id,
        payload=payload,
        current_user=current_user,
    )


@router.post("/cooperative-loans/{loan_id}/workflow/approve", response_model=CooperativeLoanOut)
def approve_loan_workflow_step(
    loan_id: int,
    payload: CooperativeLoanWorkflowApproveIn,
    service: CooperativeLoanService = Depends(get_cooperative_loan_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Approve the current generic workflow step linked to the loan.

    Important note
    --------------
    Step-level authorization is not determined purely by route role checks.
    The underlying workflow utility verifies whether the current actor is
    actually eligible to act on the current workflow step.

    Returns
    -------
    CooperativeLoanOut
        The updated loan detail response.
    """
    return service.approve_loan_workflow_step(
        loan_id=loan_id,
        payload=payload,
        current_user=current_user,
    )


@router.post("/cooperative-loans/{loan_id}/workflow/reject", response_model=CooperativeLoanOut)
def reject_loan_workflow_step(
    loan_id: int,
    payload: CooperativeLoanWorkflowRejectIn,
    service: CooperativeLoanService = Depends(get_cooperative_loan_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Reject the current generic workflow step linked to the loan.

    Returns
    -------
    CooperativeLoanOut
        The updated loan detail response.
    """
    return service.reject_loan_workflow_step(
        loan_id=loan_id,
        payload=payload,
        current_user=current_user,
    )


@router.post("/cooperative-loans/{loan_id}/workflow/return", response_model=CooperativeLoanOut)
def return_loan_for_correction(
    loan_id: int,
    payload: CooperativeLoanWorkflowReturnIn,
    service: CooperativeLoanService = Depends(get_cooperative_loan_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Return the loan request for correction.

    This usually means the borrower/request owner must revise the request
    before resubmission.

    Returns
    -------
    CooperativeLoanOut
        The updated loan detail response.
    """
    return service.return_loan_for_correction(
        loan_id=loan_id,
        payload=payload,
        current_user=current_user,
    )


@router.post("/cooperative-loans/{loan_id}/workflow/comment", response_model=CooperativeLoanOut)
def comment_on_loan_workflow(
    loan_id: int,
    payload: CooperativeLoanWorkflowCommentIn,
    service: CooperativeLoanService = Depends(get_cooperative_loan_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Add a non-terminal comment to the workflow history.

    Use case
    --------
    This is useful for internal reviewer notes that should be visible in
    workflow history without changing the approval state.

    Returns
    -------
    CooperativeLoanOut
        The updated loan detail response.
    """
    return service.comment_on_loan_workflow(
        loan_id=loan_id,
        payload=payload,
        current_user=current_user,
    )


@router.get("/cooperative-loans/{loan_id}/approval-details", response_model=CooperativeLoanApprovalDetailsOut)
def get_loan_approval_details(
    loan_id: int,
    service: CooperativeLoanService = Depends(get_cooperative_loan_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Retrieve generic workflow approval details linked to a loan.

    Typical response content
    ------------------------
    - request status
    - workflow status
    - current step
    - next step
    - action history
    - progress percentage

    Returns
    -------
    CooperativeLoanApprovalDetailsOut
        The linked workflow approval details payload.
    """
    _ = current_user
    return service.get_approval_details(loan_id=loan_id)


# ============================================================================
# Post-approval lifecycle endpoints
# ============================================================================

@router.post(
    "/cooperative-loans/{loan_id}/disburse",
    response_model=CooperativeLoanOut,
    dependencies=[
        Depends(
            require_any_role(
                ["TREASURER", "FINANCE_OFFICER", "PRESIDENT"]
            )
        )
    ],
)
def disburse_loan(
    loan_id: int,
    payload: CooperativeLoanDisburseIn,
    service: CooperativeLoanService = Depends(get_cooperative_loan_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Disburse an approved loan.

    Authorization
    -------------
    Restricted to finance/presidential roles because disbursement is a
    post-approval financial operation.

    Returns
    -------
    CooperativeLoanOut
        The updated loan detail response.
    """
    return service.disburse_loan(
        loan_id=loan_id,
        payload=payload,
        current_user=current_user,
    )


@router.post("/cooperative-loans/{loan_id}/cancel", response_model=CooperativeLoanOut)
def cancel_loan(
    loan_id: int,
    note: Optional[str] = Query(default=None),
    service: CooperativeLoanService = Depends(get_cooperative_loan_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Cancel a loan where cancellation is still allowed.

    Why note is a query parameter here
    ----------------------------------
    This action is simple enough to accept an optional free-text note without
    requiring a dedicated body schema.

    Returns
    -------
    CooperativeLoanOut
        The updated loan detail response.
    """
    return service.cancel_loan(
        loan_id=loan_id,
        note=note,
        current_user=current_user,
    )


@router.post(
    "/cooperative-loans/{loan_id}/mark-defaulted",
    response_model=CooperativeLoanOut,
    dependencies=[
        Depends(
            require_any_role(
                ["TREASURER", "FINANCE_OFFICER", "AUDITOR", "PRESIDENT"]
            )
        )
    ],
)
def mark_loan_defaulted(
    loan_id: int,
    note: Optional[str] = Query(default=None),
    service: CooperativeLoanService = Depends(get_cooperative_loan_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Mark a disbursed or active loan as defaulted.

    Authorization
    -------------
    This action is restricted because defaulting a loan is a significant
    financial status transition with reporting implications.

    Returns
    -------
    CooperativeLoanOut
        The updated loan detail response.
    """
    return service.mark_defaulted(
        loan_id=loan_id,
        note=note,
        current_user=current_user,
    )