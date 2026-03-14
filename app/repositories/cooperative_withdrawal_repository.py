from __future__ import annotations

"""
repositories/cooperative_withdrawal_repository.py

Repository layer for the Cooperative Withdrawal module.

Purpose
-------
This repository is the main domain orchestrator for withdrawal requests.

Responsibilities
----------------
- create withdrawal drafts
- capture contribution and outstanding-loan balance snapshots
- evaluate withdrawal eligibility
- create and link generic `CooperativeRequest` records
- submit withdrawals into the shared cooperative workflow
- synchronize workflow outcomes back into withdrawal-domain statuses
- record payout/payment completion
- link payout to wallet transaction through `payout_wallet_tx_id`
- support listing and retrieval of withdrawal requests

Relationship with the generic workflow engine
---------------------------------------------
This repository does not implement a separate withdrawal-only approval engine.
Instead, it delegates workflow progression to the shared utility in
`utils/cooperative_workflow_utils.py`.

This repository remains responsible for:
- withdrawal-specific validation
- financial snapshot capture
- program-rule eligibility checks
- withdrawal status synchronization
- payout-side business transitions

Lifecycle alignment
-------------------
Generic workflow layer:
- DRAFT
- SUBMITTED / IN_REVIEW
- APPROVED
- REJECTED
- RETURNED
- CANCELLED

Withdrawal domain layer:
- DRAFT
- SUBMITTED
- PENDING_APPROVAL
- APPROVED
- REJECTED
- PROCESSING
- PAID
- CANCELLED
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Dict, List, Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session, joinedload

from app.models.all_models import (
    CooperativeApprovalWorkflowStatus,
    CooperativeContributor,
    CooperativeProgram,
    CooperativeRequest,
    CooperativeRequestStatus,
    CooperativeRequestType,
    CooperativeWalletTransaction,
    CooperativeWithdrawalRequest,
    CooperativeWithdrawalStatus,
    CooperativeWithdrawalType,
    User,
)
from app.utils.cooperative_workflow_utils import (
    WorkflowActor,
    add_workflow_comment,
    approve_current_step,
    assert_request_is_actionable,
    build_cooperative_approval_details,
    reject_current_step,
    return_current_step_for_correction,
    submit_request_to_workflow,
)


def _now() -> datetime:
    """
    Return current UTC timestamp.

    Centralized as a helper so time behavior stays consistent.
    """
    return datetime.utcnow()


class CooperativeWithdrawalRepository:
    """
    Repository for withdrawal-domain orchestration.
    """

    def __init__(self, db: Session):
        """
        Initialize the repository with the active SQLAlchemy session.
        """
        self.db = db

    # =========================================================================
    # Loader / lookup helpers
    # =========================================================================

    def _base_query(self):
        """
        Build the default eager-loading query for withdrawal reads.

        This ensures read endpoints can return a fully useful payload with
        linked request and contributor data without repeated lazy-loading.
        """
        return (
            self.db.query(CooperativeWithdrawalRequest)
            .options(
                joinedload(CooperativeWithdrawalRequest.request),
                joinedload(CooperativeWithdrawalRequest.program),
                joinedload(CooperativeWithdrawalRequest.contributor).joinedload(CooperativeContributor.user),
                joinedload(CooperativeWithdrawalRequest.submitted_by_user),
                joinedload(CooperativeWithdrawalRequest.approved_by_user),
                joinedload(CooperativeWithdrawalRequest.payout_wallet_tx),
            )
        )

    def _get_program(self, program_id: int) -> CooperativeProgram:
        """
        Resolve a cooperative program or raise 404.
        """
        program = (
            self.db.query(CooperativeProgram)
            .filter(CooperativeProgram.id == program_id)
            .first()
        )
        if not program:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Cooperative program not found.",
            )
        return program

    def _get_contributor(
        self,
        *,
        contributor_id: int,
        program_id: Optional[int] = None,
    ) -> CooperativeContributor:
        """
        Resolve a cooperative contributor or raise 404.
        """
        query = (
            self.db.query(CooperativeContributor)
            .options(joinedload(CooperativeContributor.user))
            .filter(CooperativeContributor.id == contributor_id)
        )

        if program_id is not None:
            query = query.filter(CooperativeContributor.program_id == program_id)

        contributor = query.first()
        if not contributor:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Cooperative contributor not found.",
            )
        return contributor

    def _get_wallet_tx(self, wallet_tx_id: Optional[int]) -> Optional[CooperativeWalletTransaction]:
        """
        Resolve a wallet transaction when provided.
        """
        if wallet_tx_id is None:
            return None

        wallet_tx = (
            self.db.query(CooperativeWalletTransaction)
            .filter(CooperativeWalletTransaction.id == wallet_tx_id)
            .first()
        )
        if not wallet_tx:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Cooperative wallet transaction not found.",
            )
        return wallet_tx

    def _get_withdrawal_or_404(self, withdrawal_id: int) -> CooperativeWithdrawalRequest:
        """
        Resolve a withdrawal request or raise 404.
        """
        withdrawal = (
            self._base_query()
            .filter(CooperativeWithdrawalRequest.id == withdrawal_id)
            .first()
        )
        if not withdrawal:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Cooperative withdrawal request not found.",
            )
        return withdrawal

    # =========================================================================
    # Generic request helpers
    # =========================================================================

    def _generate_request_no(self, program_id: int) -> str:
        """
        Generate a simple request number for withdrawal requests.

        This is count-based and can be replaced later with a stronger sequence
        strategy if required.
        """
        count = (
            self.db.query(CooperativeRequest)
            .filter(CooperativeRequest.program_id == program_id)
            .count()
        )
        next_no = count + 1
        return f"COOP-WDR-{program_id}-{next_no:06d}"

    def _create_linked_request(
        self,
        *,
        withdrawal: CooperativeWithdrawalRequest,
        owner_user_id: Optional[int],
        contributor_id: Optional[int],
        title: Optional[str],
        description: Optional[str],
    ) -> CooperativeRequest:
        """
        Create and link the generic cooperative request envelope.

        Why this exists
        ---------------
        The withdrawal domain record stores business and financial information,
        while the linked `CooperativeRequest` stores shared approval workflow
        information used across all cooperative request types.
        """
        request_obj = CooperativeRequest(
            program_id=withdrawal.program_id,
            request_no=self._generate_request_no(withdrawal.program_id),
            request_type=CooperativeRequestType.WITHDRAWAL,
            status=CooperativeRequestStatus.DRAFT,
            title=title or f"Withdrawal Request #{withdrawal.id}",
            description=description or withdrawal.requested_reason,
            contributor_id=contributor_id,
            owner_user_id=owner_user_id,
        )
        self.db.add(request_obj)
        self.db.flush()

        withdrawal.request_id = request_obj.id
        self.db.flush()

        return request_obj

    # =========================================================================
    # Eligibility / snapshot helpers
    # =========================================================================

    def _build_financial_snapshots(
        self,
        *,
        contributor: CooperativeContributor,
    ) -> Dict[str, Decimal]:
        """
        Capture the contributor's current financial snapshot.

        Snapshot fields
        ---------------
        - available contribution balance
        - outstanding loan balance

        Why snapshots matter
        --------------------
        Withdrawal approval should be based on the contributor's state at the
        moment the withdrawal is initiated or reviewed. Storing snapshots makes
        the decision trail auditable even if balances change later.
        """
        available_contribution_balance = Decimal(contributor.contribution_balance_cached or 0)
        outstanding_loan_balance = Decimal(contributor.outstanding_loan_balance_cached or 0)

        return {
            "available_contribution_balance_snapshot": available_contribution_balance,
            "outstanding_loan_balance_snapshot": outstanding_loan_balance,
        }

    def _evaluate_eligibility(
        self,
        *,
        program: CooperativeProgram,
        contributor: CooperativeContributor,
        withdrawal_type: CooperativeWithdrawalType,
        requested_amount: Decimal,
        notice_date: Optional[date],
    ) -> Dict[str, Optional[object]]:
        """
        Evaluate withdrawal eligibility based on current program and contributor state.

        Rules currently enforced
        ------------------------
        1. Requested amount must not exceed contribution balance snapshot.
        2. If the program blocks withdrawal when an active/outstanding loan
           exists, the contributor must not have a positive outstanding loan
           balance.
        3. If the program enforces notice days and a notice date is supplied,
           the repository checks whether the notice lead time is sufficient.

        Notes
        -----
        - For FULL withdrawals, the same contribution-balance rule still applies
          because the withdrawal cannot exceed the available contribution basis.
        - You can tighten or extend these rules later without changing the route
          contract.
        """
        contribution_balance = Decimal(contributor.contribution_balance_cached or 0)
        outstanding_loan = Decimal(contributor.outstanding_loan_balance_cached or 0)

        if requested_amount <= 0:
            return {
                "is_eligible": False,
                "eligibility_note": "Requested amount must be greater than zero.",
            }

        if requested_amount > contribution_balance:
            return {
                "is_eligible": False,
                "eligibility_note": "Requested amount exceeds available contribution balance.",
            }

        if program.block_withdrawal_if_active_loan and outstanding_loan > 0:
            return {
                "is_eligible": False,
                "eligibility_note": "Withdrawal is blocked because the contributor has an outstanding loan balance.",
            }

        if (
            program.enforce_withdrawal_notice_days is not None
            and notice_date is not None
        ):
            today = date.today()
            days_notice = (notice_date - today).days
            if days_notice < program.enforce_withdrawal_notice_days:
                return {
                    "is_eligible": False,
                    "eligibility_note": (
                        f"Minimum withdrawal notice of "
                        f"{program.enforce_withdrawal_notice_days} day(s) is required."
                    ),
                }

        if withdrawal_type == CooperativeWithdrawalType.PARTIAL and not program.allow_partial_withdrawal:
            return {
                "is_eligible": False,
                "eligibility_note": "This cooperative program does not allow partial withdrawals.",
            }

        return {
            "is_eligible": True,
            "eligibility_note": "Withdrawal request is eligible based on current cooperative rules.",
        }

    def _validate_pre_submission_rules(self, withdrawal: CooperativeWithdrawalRequest) -> None:
        """
        Validate that the withdrawal is ready for workflow submission.

        Current pre-submission checks
        -----------------------------
        - withdrawal must still be eligible
        - requested amount must be present and positive
        """
        if not withdrawal.requested_amount or Decimal(withdrawal.requested_amount) <= 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="requested_amount must be greater than zero before submission.",
            )

        if withdrawal.is_eligible is False:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=withdrawal.eligibility_note or "Withdrawal request is not eligible for submission.",
            )

    # =========================================================================
    # Status synchronization helpers
    # =========================================================================

    def _sync_withdrawal_after_submit(
        self,
        *,
        withdrawal: CooperativeWithdrawalRequest,
        acted_by_user_id: Optional[int],
    ) -> None:
        """
        Synchronize withdrawal-domain fields after workflow submission.
        """
        withdrawal.status = CooperativeWithdrawalStatus.PENDING_APPROVAL
        withdrawal.submitted_by_user_id = acted_by_user_id

    def _sync_withdrawal_after_intermediate_approval(
        self,
        *,
        withdrawal: CooperativeWithdrawalRequest,
    ) -> None:
        """
        Synchronize withdrawal after a non-final workflow approval step.
        """
        withdrawal.status = CooperativeWithdrawalStatus.PENDING_APPROVAL

    def _sync_withdrawal_after_final_approval(
        self,
        *,
        withdrawal: CooperativeWithdrawalRequest,
        acted_by_user_id: Optional[int],
        approved_amount: Optional[Decimal] = None,
    ) -> None:
        """
        Synchronize withdrawal after final workflow approval.
        """
        if approved_amount is not None:
            withdrawal.approved_amount = approved_amount
        elif withdrawal.approved_amount is None:
            withdrawal.approved_amount = withdrawal.requested_amount

        withdrawal.status = CooperativeWithdrawalStatus.APPROVED
        withdrawal.approved_by_user_id = acted_by_user_id
        withdrawal.approved_at = _now()

    def _sync_withdrawal_after_rejection(self, *, withdrawal: CooperativeWithdrawalRequest) -> None:
        """
        Synchronize withdrawal after workflow rejection.
        """
        withdrawal.status = CooperativeWithdrawalStatus.REJECTED

    def _sync_withdrawal_after_return(self, *, withdrawal: CooperativeWithdrawalRequest) -> None:
        """
        Synchronize withdrawal after workflow return-for-correction.

        Note
        ----
        The withdrawal-domain enum does not include a dedicated RETURNED state.
        In this design, the domain record falls back to DRAFT so it can be
        edited and resubmitted, while the generic request status remains
        `RETURNED_FOR_CORRECTION`.
        """
        withdrawal.status = CooperativeWithdrawalStatus.DRAFT

    # =========================================================================
    # CRUD / domain operations
    # =========================================================================

    def create_withdrawal(self, *, payload, current_user: User) -> CooperativeWithdrawalRequest:
        """
        Create a withdrawal draft and its linked generic cooperative request.

        Flow
        ----
        1. validate program and contributor
        2. capture contribution and outstanding-loan snapshots
        3. evaluate eligibility
        4. create withdrawal in DRAFT
        5. create linked generic request in DRAFT
        """
        program = self._get_program(payload.program_id)
        contributor = self._get_contributor(
            contributor_id=payload.contributor_id,
            program_id=payload.program_id,
        )

        snapshots = self._build_financial_snapshots(contributor=contributor)
        eligibility = self._evaluate_eligibility(
            program=program,
            contributor=contributor,
            withdrawal_type=payload.withdrawal_type,
            requested_amount=payload.requested_amount,
            notice_date=payload.notice_date,
        )

        withdrawal = CooperativeWithdrawalRequest(
            program_id=payload.program_id,
            contributor_id=payload.contributor_id,
            withdrawal_type=payload.withdrawal_type,
            status=CooperativeWithdrawalStatus.DRAFT,
            requested_amount=payload.requested_amount,
            approved_amount=None,
            available_contribution_balance_snapshot=snapshots["available_contribution_balance_snapshot"],
            outstanding_loan_balance_snapshot=snapshots["outstanding_loan_balance_snapshot"],
            requested_reason=payload.requested_reason,
            notice_date=payload.notice_date,
            is_eligible=eligibility["is_eligible"],
            eligibility_note=eligibility["eligibility_note"],
        )
        self.db.add(withdrawal)
        self.db.flush()

        owner_user_id = current_user.id
        contributor_id = contributor.id

        self._create_linked_request(
            withdrawal=withdrawal,
            owner_user_id=owner_user_id,
            contributor_id=contributor_id,
            title=payload.request_title,
            description=payload.request_description,
        )

        self.db.flush()
        self.db.refresh(withdrawal)
        return self._get_withdrawal_or_404(withdrawal.id)

    def update_withdrawal(
        self,
        *,
        withdrawal_id: int,
        payload,
        current_user: User,
    ) -> CooperativeWithdrawalRequest:
        """
        Update a draft withdrawal request.

        Editable states
        ---------------
        - DRAFT

        The generic request may still be in DRAFT or RETURNED_FOR_CORRECTION,
        but the withdrawal-domain record itself only uses DRAFT as its editable
        fallback state after return.
        """
        _ = current_user

        withdrawal = self._get_withdrawal_or_404(withdrawal_id)

        if withdrawal.status != CooperativeWithdrawalStatus.DRAFT:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Only draft withdrawal requests can be edited.",
            )

        contributor = self._get_contributor(
            contributor_id=withdrawal.contributor_id,
            program_id=withdrawal.program_id,
        )
        program = self._get_program(withdrawal.program_id)

        new_withdrawal_type = (
            payload.withdrawal_type if payload.withdrawal_type is not None else withdrawal.withdrawal_type
        )
        new_requested_amount = (
            payload.requested_amount if payload.requested_amount is not None else withdrawal.requested_amount
        )
        new_notice_date = payload.notice_date if payload.notice_date is not None else withdrawal.notice_date

        # Apply field updates.
        if payload.withdrawal_type is not None:
            withdrawal.withdrawal_type = payload.withdrawal_type
        if payload.requested_amount is not None:
            withdrawal.requested_amount = payload.requested_amount
        if payload.requested_reason is not None:
            withdrawal.requested_reason = payload.requested_reason
        if payload.notice_date is not None:
            withdrawal.notice_date = payload.notice_date

        # Recompute snapshots and eligibility after edits, because the request
        # should reflect the latest business position before submission.
        snapshots = self._build_financial_snapshots(contributor=contributor)
        eligibility = self._evaluate_eligibility(
            program=program,
            contributor=contributor,
            withdrawal_type=new_withdrawal_type,
            requested_amount=new_requested_amount,
            notice_date=new_notice_date,
        )

        withdrawal.available_contribution_balance_snapshot = snapshots["available_contribution_balance_snapshot"]
        withdrawal.outstanding_loan_balance_snapshot = snapshots["outstanding_loan_balance_snapshot"]
        withdrawal.is_eligible = eligibility["is_eligible"]
        withdrawal.eligibility_note = eligibility["eligibility_note"]

        if withdrawal.request:
            if payload.request_title is not None:
                withdrawal.request.title = payload.request_title
            if payload.request_description is not None:
                withdrawal.request.description = payload.request_description

        self.db.flush()
        self.db.refresh(withdrawal)
        return self._get_withdrawal_or_404(withdrawal.id)

    def get_withdrawal(self, withdrawal_id: int) -> CooperativeWithdrawalRequest:
        """
        Retrieve a single withdrawal request by id.
        """
        return self._get_withdrawal_or_404(withdrawal_id)

    def list_withdrawals(
        self,
        *,
        program_id: Optional[int] = None,
        contributor_id: Optional[int] = None,
        status_value: Optional[CooperativeWithdrawalStatus] = None,
        skip: int = 0,
        limit: int = 100,
    ) -> List[CooperativeWithdrawalRequest]:
        """
        List withdrawal requests with optional filters.
        """
        query = self._base_query()

        if program_id is not None:
            query = query.filter(CooperativeWithdrawalRequest.program_id == program_id)

        if contributor_id is not None:
            query = query.filter(CooperativeWithdrawalRequest.contributor_id == contributor_id)

        if status_value is not None:
            query = query.filter(CooperativeWithdrawalRequest.status == status_value)

        return (
            query.order_by(CooperativeWithdrawalRequest.id.desc())
            .offset(skip)
            .limit(limit)
            .all()
        )

    # =========================================================================
    # Generic workflow delegation
    # =========================================================================

    def submit_withdrawal(
        self,
        *,
        withdrawal_id: int,
        flow_id: Optional[int],
        note: Optional[str],
        current_user: User,
    ) -> CooperativeWithdrawalRequest:
        """
        Submit the withdrawal into the generic cooperative workflow.
        """
        withdrawal = self._get_withdrawal_or_404(withdrawal_id)

        if withdrawal.request is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Withdrawal is not linked to a cooperative request.",
            )

        if withdrawal.status != CooperativeWithdrawalStatus.DRAFT:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Only draft withdrawal requests can be submitted.",
            )

        self._validate_pre_submission_rules(withdrawal)

        actor = WorkflowActor(user_id=current_user.id)

        submit_request_to_workflow(
            self.db,
            request_obj=withdrawal.request,
            actor=actor,
            flow_id=flow_id,
            domain_obj=withdrawal,
            extra_context={
                "requested_amount": float(withdrawal.requested_amount),
                "withdrawal_type": withdrawal.withdrawal_type.value,
                "is_eligible": withdrawal.is_eligible,
                "outstanding_loan_balance_snapshot": float(withdrawal.outstanding_loan_balance_snapshot or 0),
                "available_contribution_balance_snapshot": float(withdrawal.available_contribution_balance_snapshot or 0),
            },
            note=note,
            after_submit_sync=lambda db, request_obj, workflow: self._sync_withdrawal_after_submit(
                withdrawal=withdrawal,
                acted_by_user_id=current_user.id,
            ),
        )

        self.db.flush()
        return self._get_withdrawal_or_404(withdrawal.id)

    def approve_withdrawal_workflow_step(
        self,
        *,
        withdrawal_id: int,
        note: Optional[str],
        approved_amount: Optional[Decimal],
        current_user: User,
    ) -> CooperativeWithdrawalRequest:
        """
        Approve the current workflow step for a withdrawal request.
        """
        withdrawal = self._get_withdrawal_or_404(withdrawal_id)
        assert_request_is_actionable(withdrawal.request)

        actor = WorkflowActor(user_id=current_user.id)

        approve_current_step(
            self.db,
            request_obj=withdrawal.request,
            actor=actor,
            domain_obj=withdrawal,
            extra_context={},
            note=note,
            on_final_approved=lambda db, request_obj, workflow: self._sync_withdrawal_after_final_approval(
                withdrawal=withdrawal,
                acted_by_user_id=current_user.id,
                approved_amount=approved_amount,
            ),
            on_intermediate_advanced=lambda db, request_obj, workflow: self._sync_withdrawal_after_intermediate_approval(
                withdrawal=withdrawal,
            ),
        )

        self.db.flush()
        return self._get_withdrawal_or_404(withdrawal.id)

    def reject_withdrawal_workflow_step(
        self,
        *,
        withdrawal_id: int,
        note: str,
        current_user: User,
    ) -> CooperativeWithdrawalRequest:
        """
        Reject the current workflow step for a withdrawal request.
        """
        withdrawal = self._get_withdrawal_or_404(withdrawal_id)
        assert_request_is_actionable(withdrawal.request)

        actor = WorkflowActor(user_id=current_user.id)

        reject_current_step(
            self.db,
            request_obj=withdrawal.request,
            actor=actor,
            note=note,
            on_rejected=lambda db, request_obj, workflow: self._sync_withdrawal_after_rejection(
                withdrawal=withdrawal,
            ),
        )

        self.db.flush()
        return self._get_withdrawal_or_404(withdrawal.id)

    def return_withdrawal_for_correction(
        self,
        *,
        withdrawal_id: int,
        note: str,
        current_user: User,
    ) -> CooperativeWithdrawalRequest:
        """
        Return the withdrawal request for correction.
        """
        withdrawal = self._get_withdrawal_or_404(withdrawal_id)
        assert_request_is_actionable(withdrawal.request)

        actor = WorkflowActor(user_id=current_user.id)

        return_current_step_for_correction(
            self.db,
            request_obj=withdrawal.request,
            actor=actor,
            note=note,
            on_returned=lambda db, request_obj, workflow: self._sync_withdrawal_after_return(
                withdrawal=withdrawal,
            ),
        )

        self.db.flush()
        return self._get_withdrawal_or_404(withdrawal.id)

    def comment_on_withdrawal_workflow(
        self,
        *,
        withdrawal_id: int,
        note: str,
        current_user: User,
    ) -> CooperativeWithdrawalRequest:
        """
        Add a non-terminal workflow comment to the withdrawal's generic request.
        """
        withdrawal = self._get_withdrawal_or_404(withdrawal_id)

        actor = WorkflowActor(user_id=current_user.id)

        add_workflow_comment(
            self.db,
            request_obj=withdrawal.request,
            actor=actor,
            note=note,
        )

        self.db.flush()
        return self._get_withdrawal_or_404(withdrawal.id)

    # =========================================================================
    # Payment / payout handling
    # =========================================================================

    def record_payout(
        self,
        *,
        withdrawal_id: int,
        payout_reference: Optional[str],
        payout_wallet_tx_id: Optional[int],
        note: Optional[str],
        mark_processing_first: bool,
        current_user: User,
    ) -> CooperativeWithdrawalRequest:
        """
        Record withdrawal payout/payment completion.

        Flow
        ----
        1. validate withdrawal is approved
        2. optionally move through PROCESSING
        3. validate optional wallet transaction
        4. set payout reference and wallet linkage
        5. mark as PAID

        Why this method exists
        ----------------------
        Withdrawal approval and payout are separate concerns. Approval means the
        cooperative agrees to the withdrawal; payout means the financial
        settlement has actually happened.
        """
        _ = current_user

        withdrawal = self._get_withdrawal_or_404(withdrawal_id)

        if withdrawal.status not in {
            CooperativeWithdrawalStatus.APPROVED,
            CooperativeWithdrawalStatus.PROCESSING,
        }:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Only approved or processing withdrawal requests can be paid out.",
            )

        wallet_tx = self._get_wallet_tx(payout_wallet_tx_id)

        if wallet_tx is not None:
            # Ensure the linked wallet transaction belongs to the same program
            # and contributor when used as payout evidence/linkage.
            if wallet_tx.program_id != withdrawal.program_id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="payout_wallet_tx_id does not belong to the same cooperative program.",
                )

            if wallet_tx.contributor_id != withdrawal.contributor_id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="payout_wallet_tx_id does not belong to the same contributor.",
                )

        if mark_processing_first and withdrawal.status == CooperativeWithdrawalStatus.APPROVED:
            withdrawal.status = CooperativeWithdrawalStatus.PROCESSING

        withdrawal.payout_reference = payout_reference
        withdrawal.payout_wallet_tx_id = payout_wallet_tx_id
        withdrawal.paid_at = _now()
        withdrawal.status = CooperativeWithdrawalStatus.PAID

        self.db.flush()
        return self._get_withdrawal_or_404(withdrawal.id)

    def cancel_withdrawal(
        self,
        *,
        withdrawal_id: int,
        note: Optional[str],
        current_user: User,
    ) -> CooperativeWithdrawalRequest:
        """
        Cancel a withdrawal request where cancellation is still allowed.

        Allowed cancellation states
        ---------------------------
        - DRAFT
        - PENDING_APPROVAL
        - APPROVED

        Restriction
        -----------
        Once a withdrawal is paid, cancellation is no longer allowed here.
        """
        _ = note, current_user

        withdrawal = self._get_withdrawal_or_404(withdrawal_id)

        if withdrawal.status not in {
            CooperativeWithdrawalStatus.DRAFT,
            CooperativeWithdrawalStatus.PENDING_APPROVAL,
            CooperativeWithdrawalStatus.APPROVED,
        }:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="This withdrawal request cannot be cancelled in its current state.",
            )

        withdrawal.status = CooperativeWithdrawalStatus.CANCELLED

        if withdrawal.request:
            withdrawal.request.status = CooperativeRequestStatus.CANCELLED
            withdrawal.request.cancelled_at = _now()
            withdrawal.request.completed_at = _now()

            if withdrawal.request.workflow:
                withdrawal.request.workflow.status = CooperativeApprovalWorkflowStatus.CANCELLED
                withdrawal.request.workflow.completed_at = _now()
                withdrawal.request.workflow.current_step_id = None

        self.db.flush()
        return self._get_withdrawal_or_404(withdrawal.id)

    # =========================================================================
    # Approval details
    # =========================================================================

    def get_approval_details(self, withdrawal_id: int) -> Dict[str, object]:
        """
        Build generic workflow approval details for a withdrawal request.
        """
        withdrawal = self._get_withdrawal_or_404(withdrawal_id)

        if not withdrawal.request:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Withdrawal is not linked to a cooperative request.",
            )

        return build_cooperative_approval_details(
            self.db,
            request_obj=withdrawal.request,
            domain_obj=withdrawal,
            extra_context={
                "requested_amount": float(withdrawal.requested_amount),
                "withdrawal_type": withdrawal.withdrawal_type.value,
                "is_eligible": withdrawal.is_eligible,
            },
        )