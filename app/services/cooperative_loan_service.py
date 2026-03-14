from __future__ import annotations

"""
services/cooperative_loan_service.py

Service layer for the Cooperative Loan Management module.

Purpose
-------
This service sits between:
- the API route layer
- the repository layer

and provides a stable orchestration boundary for the loan module.

Why this layer exists
---------------------
At the moment, most business orchestration lives in the repository because the
repository coordinates:
- loan-domain persistence
- linked generic request creation
- generic workflow delegation
- guarantor and committee side effects
- computations, schedules, repayments, and lifecycle transitions

Even though this service is intentionally thin right now, it is still useful
because it:

1. Keeps route handlers small and readable.
2. Prevents routes from depending directly on repository construction details.
3. Gives you a clean place to introduce:
   - cross-repository orchestration
   - transaction coordination
   - authorization-aware business policies
   - analytics hooks
   - notifications
   - caching
   - audit enrichment
4. Makes future refactoring easier without changing route signatures.

Design principle
----------------
This service should remain:
- thin where possible
- explicit in method naming
- stable in public interface
- free of low-level SQL/ORM concerns

Current implementation style
----------------------------
For now, each service method mostly delegates to the repository method of the
same intent. That is deliberate: the repository is currently the main
loan-domain orchestrator, while this service acts as the application-facing
adapter.
"""

from typing import Optional

from app.models.all_models import CooperativeLoanStatus, User
from app.repositories.cooperative_loan_repository import CooperativeLoanRepository


class CooperativeLoanService:
    """
    Application service for cooperative loan operations.

    Responsibilities
    ----------------
    - expose a clean, route-friendly API over the repository
    - keep room for future orchestration and policy logic
    - preserve a stable contract even if repository internals evolve later

    Current behavior
    ----------------
    This service is intentionally thin. Most methods forward arguments directly
    to the repository. This is acceptable because:

    - it keeps route code simple
    - it keeps future refactors safe
    - it avoids placing low-level persistence logic inside routes

    Future expansion ideas
    ----------------------
    This service is the right place to later add:
    - notification dispatch after loan submission/approval/disbursement
    - background job triggers
    - permission-aware application rules
    - cross-module orchestration with wallet/ledger services
    - additional response shaping
    """

    def __init__(self, repository: CooperativeLoanRepository):
        """
        Initialize the service with its repository dependency.

        Parameters
        ----------
        repository:
            The repository responsible for the main loan-domain orchestration.
        """
        self.repository = repository

    # =========================================================================
    # Core loan creation / update / retrieval
    # =========================================================================

    def create_loan(self, payload, current_user: User):
        """
        Create a new cooperative loan draft and its linked generic request.

        High-level flow
        ---------------
        The underlying repository will:
        - validate borrower and reference data
        - determine guarantor requirements
        - determine employee non-member verification requirement
        - validate vendor details where applicable
        - create the loan in draft status
        - create the linked generic CooperativeRequest
        - optionally attach guarantors
        - record the initial loan event

        Parameters
        ----------
        payload:
            The validated request payload (typically `CooperativeLoanCreate`).
        current_user:
            The authenticated user creating the draft.

        Returns
        -------
        CooperativeLoan
            The fully loaded loan detail object.
        """
        return self.repository.create_loan(payload=payload, current_user=current_user)

    def update_loan(self, loan_id: int, payload, current_user: User):
        """
        Update a draft or returned loan.

        Editable-state rule
        -------------------
        The repository enforces that only loans in:
        - DRAFT
        - RETURNED

        can be edited.

        Parameters
        ----------
        loan_id:
            Target loan id.
        payload:
            The validated update payload (typically `CooperativeLoanUpdate`).
        current_user:
            The authenticated user performing the update.

        Returns
        -------
        CooperativeLoan
            The updated loan detail object.
        """
        return self.repository.update_loan(
            loan_id=loan_id,
            payload=payload,
            current_user=current_user,
        )

    def get_loan(self, loan_id: int):
        """
        Retrieve a single loan by id.

        The repository also enriches the loan with derived request metadata
        such as the requester-proposed repayment plan where applicable.

        Parameters
        ----------
        loan_id:
            Target loan id.

        Returns
        -------
        CooperativeLoan
            The fully loaded loan detail object.
        """
        return self.repository.get_by_id(loan_id)

    def list_loans(
        self,
        *,
        program_id: Optional[int] = None,
        borrower_contributor_id: Optional[int] = None,
        status_value: Optional[CooperativeLoanStatus] = None,
        skip: int = 0,
        limit: int = 100,
    ):
        """
        List loans with optional filters.

        Supported filters
        -----------------
        - program_id
        - borrower_contributor_id
        - status_value

        Pagination
        ----------
        Uses simple offset/limit pagination.

        Parameters
        ----------
        program_id:
            Optional program filter.
        borrower_contributor_id:
            Optional borrower contributor filter.
        status_value:
            Optional status filter.
        skip:
            Number of rows to skip.
        limit:
            Maximum number of rows to return.

        Returns
        -------
        list[CooperativeLoan]
            A list of loan records with eager-loaded relationships.
        """
        return self.repository.list(
            program_id=program_id,
            borrower_contributor_id=borrower_contributor_id,
            status_value=status_value,
            skip=skip,
            limit=limit,
        )

    # =========================================================================
    # Guarantor operations
    # =========================================================================

    def replace_guarantors(self, loan_id: int, guarantors, current_user: User):
        """
        Replace the full guarantor set for a loan.

        Typical use cases
        -----------------
        - initial guarantor assignment during draft stage
        - revising guarantors before submission
        - updating guarantors after return-for-correction

        Parameters
        ----------
        loan_id:
            Target loan id.
        guarantors:
            Collection of guarantor payload items.
        current_user:
            The authenticated user performing the action.

        Returns
        -------
        CooperativeLoan
            The updated loan detail object.
        """
        return self.repository.replace_guarantors(
            loan_id=loan_id,
            guarantors=guarantors,
            current_user=current_user,
        )

    def guarantor_respond(
        self,
        *,
        loan_id: int,
        guarantor_contributor_id: int,
        approve: bool,
        note: Optional[str],
        current_user: Optional[User] = None,
    ):
        """
        Record a guarantor's response to a guarantor assignment.

        Response modes
        --------------
        - approve=True  -> guarantor approval
        - approve=False -> guarantor rejection

        Important business note
        -----------------------
        A guarantor rejection may block or terminate the approval path depending
        on the repository logic and the current state of the loan.

        Parameters
        ----------
        loan_id:
            Target loan id.
        guarantor_contributor_id:
            Contributor id of the guarantor responding.
        approve:
            Whether the guarantor approves.
        note:
            Optional supporting note.
        current_user:
            Optional authenticated user context.

        Returns
        -------
        CooperativeLoan
            The updated loan detail object.
        """
        return self.repository.guarantor_respond(
            loan_id=loan_id,
            guarantor_contributor_id=guarantor_contributor_id,
            approve=approve,
            note=note,
            current_user=current_user,
        )

    def replace_single_guarantor(
        self,
        *,
        loan_id: int,
        guarantor_no: int,
        replacement_guarantor_contributor_id: int,
        note: Optional[str],
        current_user: User,
    ):
        """
        Replace one guarantor slot on a loan.

        This is useful when:
        - an original guarantor rejects
        - a guarantor becomes unavailable
        - the borrower or admin wants to propose a replacement

        Parameters
        ----------
        loan_id:
            Target loan id.
        guarantor_no:
            Guarantor slot number, usually 1 or 2.
        replacement_guarantor_contributor_id:
            Contributor id of the replacement guarantor.
        note:
            Optional explanation for the replacement.
        current_user:
            Authenticated actor performing the replacement.

        Returns
        -------
        CooperativeLoan
            The updated loan detail object.
        """
        return self.repository.replace_single_guarantor(
            loan_id=loan_id,
            guarantor_no=guarantor_no,
            replacement_guarantor_contributor_id=replacement_guarantor_contributor_id,
            note=note,
            current_user=current_user,
        )

    # =========================================================================
    # Committee decisions
    # =========================================================================

    def record_committee_decision(self, loan_id: int, payload, current_user: User):
        """
        Record a committee decision in the loan-domain table.

        Why this matters
        ----------------
        Some organizations want explicit committee-decision records even when
        the same approval path is represented in the generic workflow.

        Parameters
        ----------
        loan_id:
            Target loan id.
        payload:
            Validated payload containing decision and optional note.
        current_user:
            Authenticated user recording the decision.

        Returns
        -------
        CooperativeLoan
            The updated loan detail object.
        """
        return self.repository.record_committee_decision(
            loan_id=loan_id,
            decision=payload.decision,
            note=payload.note,
            current_user=current_user,
        )

    # =========================================================================
    # Computation / repayment schedule / repayments
    # =========================================================================

    def compute_loan_terms(self, loan_id: int, payload, current_user: User):
        """
        Compute or recompute loan terms.

        Repository behavior includes:
        - principal resolution
        - interest-rate selection
        - processing-fee handling
        - total payable calculation
        - installment amount calculation
        - persistence into computation and summary loan fields

        Parameters
        ----------
        loan_id:
            Target loan id.
        payload:
            Validated computation payload.
        current_user:
            Authenticated user performing the computation.

        Returns
        -------
        CooperativeLoan
            The updated loan detail object.
        """
        return self.repository.compute_loan_terms(
            loan_id=loan_id,
            principal_override=payload.principal_override,
            approved_amount_override=payload.approved_amount_override,
            note=payload.note,
            current_user=current_user,
        )

    def generate_repayment_schedule(self, loan_id: int, payload, current_user: User):
        """
        Generate or regenerate a repayment schedule.

        Repository behavior includes:
        - status validation
        - optional auto-computation if required
        - duplicate schedule safeguard
        - monthly schedule row creation

        Parameters
        ----------
        loan_id:
            Target loan id.
        payload:
            Validated schedule-generation payload.
        current_user:
            Authenticated user performing the action.

        Returns
        -------
        CooperativeLoan
            The updated loan detail object.
        """
        return self.repository.generate_repayment_schedule(
            loan_id=loan_id,
            start_date=payload.start_date,
            replace_existing=payload.replace_existing,
            current_user=current_user,
        )

    def post_repayment(self, loan_id: int, payload, current_user: User):
        """
        Post a repayment to a loan.

        Repository behavior includes:
        - creating a repayment row
        - optionally updating a target schedule row
        - moving the loan to ACTIVE or COMPLETED when appropriate
        - recording lifecycle events

        Parameters
        ----------
        loan_id:
            Target loan id.
        payload:
            Validated repayment payload.
        current_user:
            Authenticated user posting the repayment.

        Returns
        -------
        CooperativeLoan
            The updated loan detail object.
        """
        return self.repository.post_repayment(
            loan_id=loan_id,
            payload=payload,
            current_user=current_user,
        )

    # =========================================================================
    # Verification operations
    # =========================================================================

    def verify_employee_non_member(self, loan_id: int, payload, current_user: User):
        """
        Explicitly record employee non-member verification.

        This is useful in processes where the borrower scenario requires a
        dedicated verification step before submission or approval.

        Parameters
        ----------
        loan_id:
            Target loan id.
        payload:
            Validated verification payload.
        current_user:
            Authenticated user performing verification.

        Returns
        -------
        CooperativeLoan
            The updated loan detail object.
        """
        return self.repository.verify_employee_non_member(
            loan_id=loan_id,
            current_user=current_user,
            note=payload.note,
        )

    # =========================================================================
    # Generic workflow delegation
    # =========================================================================

    def submit_loan(self, loan_id: int, payload, current_user: User):
        """
        Submit a loan into the generic cooperative workflow.

        The repository handles:
        - pre-submission business validation
        - flow resolution
        - request submission into workflow
        - synchronization of loan status and events

        Parameters
        ----------
        loan_id:
            Target loan id.
        payload:
            Validated workflow-submit payload.
        current_user:
            Authenticated user submitting the loan.

        Returns
        -------
        CooperativeLoan
            The updated loan detail object.
        """
        return self.repository.submit_loan(
            loan_id=loan_id,
            flow_id=payload.flow_id,
            note=payload.note,
            current_user=current_user,
        )

    def approve_loan_workflow_step(self, loan_id: int, payload, current_user: User):
        """
        Approve the current generic workflow step linked to the loan.

        Repository behavior includes:
        - step-level authorization via workflow utility
        - optional approved-amount synchronization
        - intermediate or final loan status sync
        - optional committee-side-effect recording

        Parameters
        ----------
        loan_id:
            Target loan id.
        payload:
            Validated workflow-approve payload.
        current_user:
            Authenticated user approving the current step.

        Returns
        -------
        CooperativeLoan
            The updated loan detail object.
        """
        return self.repository.approve_loan_workflow_step(
            loan_id=loan_id,
            note=payload.note,
            approved_amount=payload.approved_amount,
            current_user=current_user,
        )

    def reject_loan_workflow_step(self, loan_id: int, payload, current_user: User):
        """
        Reject the current generic workflow step linked to the loan.

        Parameters
        ----------
        loan_id:
            Target loan id.
        payload:
            Validated workflow-reject payload.
        current_user:
            Authenticated user rejecting the current step.

        Returns
        -------
        CooperativeLoan
            The updated loan detail object.
        """
        return self.repository.reject_loan_workflow_step(
            loan_id=loan_id,
            note=payload.note,
            current_user=current_user,
        )

    def return_loan_for_correction(self, loan_id: int, payload, current_user: User):
        """
        Return the loan request for correction.

        Parameters
        ----------
        loan_id:
            Target loan id.
        payload:
            Validated workflow-return payload.
        current_user:
            Authenticated user returning the request.

        Returns
        -------
        CooperativeLoan
            The updated loan detail object.
        """
        return self.repository.return_loan_for_correction(
            loan_id=loan_id,
            note=payload.note,
            current_user=current_user,
        )

    def comment_on_loan_workflow(self, loan_id: int, payload, current_user: User):
        """
        Add a non-terminal workflow comment to the loan request.

        Parameters
        ----------
        loan_id:
            Target loan id.
        payload:
            Validated workflow-comment payload.
        current_user:
            Authenticated user adding the comment.

        Returns
        -------
        CooperativeLoan
            The updated loan detail object.
        """
        return self.repository.comment_on_loan_workflow(
            loan_id=loan_id,
            note=payload.note,
            current_user=current_user,
        )

    # =========================================================================
    # Post-approval loan lifecycle operations
    # =========================================================================

    def disburse_loan(self, loan_id: int, payload, current_user: User):
        """
        Disburse an approved loan.

        Repository behavior includes:
        - validation that the loan is approved
        - auto-computation where necessary
        - status movement to DISBURSED
        - optional schedule generation
        - loan event recording

        Parameters
        ----------
        loan_id:
            Target loan id.
        payload:
            Validated disbursement payload.
        current_user:
            Authenticated user performing the disbursement.

        Returns
        -------
        CooperativeLoan
            The updated loan detail object.
        """
        return self.repository.disburse_loan(
            loan_id=loan_id,
            disbursement_reference=payload.disbursement_reference,
            note=payload.note,
            generate_schedule_if_missing=payload.generate_schedule_if_missing,
            schedule_start_date=payload.schedule_start_date,
            current_user=current_user,
        )

    def cancel_loan(self, loan_id: int, note: Optional[str], current_user: User):
        """
        Cancel a loan where cancellation is still permitted.

        Parameters
        ----------
        loan_id:
            Target loan id.
        note:
            Optional cancellation note.
        current_user:
            Authenticated user performing the cancellation.

        Returns
        -------
        CooperativeLoan
            The updated loan detail object.
        """
        return self.repository.cancel_loan(
            loan_id=loan_id,
            note=note,
            current_user=current_user,
        )

    def mark_defaulted(self, loan_id: int, note: Optional[str], current_user: User):
        """
        Mark a disbursed or active loan as defaulted.

        Parameters
        ----------
        loan_id:
            Target loan id.
        note:
            Optional explanatory note.
        current_user:
            Authenticated user performing the action.

        Returns
        -------
        CooperativeLoan
            The updated loan detail object.
        """
        return self.repository.mark_defaulted(
            loan_id=loan_id,
            note=note,
            current_user=current_user,
        )

    # =========================================================================
    # Approval details / read helpers
    # =========================================================================

    def get_approval_details(self, loan_id: int):
        """
        Fetch generic approval details linked to the loan's CooperativeRequest.

        This is a read-side helper for endpoints that need:
        - current workflow step
        - next workflow step
        - workflow action history
        - progress percentage
        - request/workflow status snapshot

        Parameters
        ----------
        loan_id:
            Target loan id.

        Returns
        -------
        dict
            Generic workflow approval details payload.
        """
        return self.repository.get_approval_details(loan_id=loan_id)