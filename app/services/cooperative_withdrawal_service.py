from __future__ import annotations

"""
services/cooperative_withdrawal_service.py

Service layer for the Cooperative Withdrawal module.

Purpose
-------
This service provides the application-facing orchestration boundary for
withdrawal requests.

Why this layer exists
---------------------
Although most business orchestration currently resides in the repository, this
service remains valuable because it:

- keeps route handlers thin and clean
- provides a stable interface to the application layer
- creates a clean extension point for future additions such as:
  - notifications
  - analytics
  - audit enrichment
  - background jobs
  - cross-module callbacks

Current design
--------------
This service is intentionally thin and delegates most heavy logic directly to
the repository.
"""

from typing import Optional

from app.models.all_models import CooperativeWithdrawalStatus, User
from app.repositories.cooperative_withdrawal_repository import CooperativeWithdrawalRepository


class CooperativeWithdrawalService:
    """
    Application service for cooperative withdrawal operations.
    """

    def __init__(self, repository: CooperativeWithdrawalRepository):
        """
        Initialize the service with its repository dependency.
        """
        self.repository = repository

    # =========================================================================
    # Core domain operations
    # =========================================================================

    def create_withdrawal(self, payload, current_user: User):
        """
        Create a withdrawal draft and linked generic request.
        """
        return self.repository.create_withdrawal(payload=payload, current_user=current_user)

    def update_withdrawal(self, withdrawal_id: int, payload, current_user: User):
        """
        Update a draft withdrawal request.
        """
        return self.repository.update_withdrawal(
            withdrawal_id=withdrawal_id,
            payload=payload,
            current_user=current_user,
        )

    def get_withdrawal(self, withdrawal_id: int):
        """
        Retrieve a single withdrawal request by id.
        """
        return self.repository.get_withdrawal(withdrawal_id)

    def list_withdrawals(
        self,
        *,
        program_id: Optional[int] = None,
        contributor_id: Optional[int] = None,
        status_value: Optional[CooperativeWithdrawalStatus] = None,
        skip: int = 0,
        limit: int = 100,
    ):
        """
        List withdrawal requests with optional filters.
        """
        return self.repository.list_withdrawals(
            program_id=program_id,
            contributor_id=contributor_id,
            status_value=status_value,
            skip=skip,
            limit=limit,
        )

    # =========================================================================
    # Generic workflow actions
    # =========================================================================

    def submit_withdrawal(self, withdrawal_id: int, payload, current_user: User):
        """
        Submit the withdrawal request into the generic cooperative workflow.
        """
        return self.repository.submit_withdrawal(
            withdrawal_id=withdrawal_id,
            flow_id=payload.flow_id,
            note=payload.note,
            current_user=current_user,
        )

    def approve_withdrawal_workflow_step(self, withdrawal_id: int, payload, current_user: User):
        """
        Approve the current workflow step for the withdrawal request.
        """
        return self.repository.approve_withdrawal_workflow_step(
            withdrawal_id=withdrawal_id,
            note=payload.note,
            approved_amount=payload.approved_amount,
            current_user=current_user,
        )

    def reject_withdrawal_workflow_step(self, withdrawal_id: int, payload, current_user: User):
        """
        Reject the current workflow step for the withdrawal request.
        """
        return self.repository.reject_withdrawal_workflow_step(
            withdrawal_id=withdrawal_id,
            note=payload.note,
            current_user=current_user,
        )

    def return_withdrawal_for_correction(self, withdrawal_id: int, payload, current_user: User):
        """
        Return the withdrawal request for correction.
        """
        return self.repository.return_withdrawal_for_correction(
            withdrawal_id=withdrawal_id,
            note=payload.note,
            current_user=current_user,
        )

    def comment_on_withdrawal_workflow(self, withdrawal_id: int, payload, current_user: User):
        """
        Add a non-terminal workflow comment to the withdrawal request.
        """
        return self.repository.comment_on_withdrawal_workflow(
            withdrawal_id=withdrawal_id,
            note=payload.note,
            current_user=current_user,
        )

    # =========================================================================
    # Payout / cancellation
    # =========================================================================

    def record_payout(self, withdrawal_id: int, payload, current_user: User):
        """
        Record payout/payment completion for an approved withdrawal request.
        """
        return self.repository.record_payout(
            withdrawal_id=withdrawal_id,
            payout_reference=payload.payout_reference,
            payout_wallet_tx_id=payload.payout_wallet_tx_id,
            note=payload.note,
            mark_processing_first=payload.mark_processing_first,
            current_user=current_user,
        )

    def cancel_withdrawal(self, withdrawal_id: int, payload, current_user: User):
        """
        Cancel a withdrawal request where cancellation is allowed.
        """
        return self.repository.cancel_withdrawal(
            withdrawal_id=withdrawal_id,
            note=payload.note,
            current_user=current_user,
        )

    # =========================================================================
    # Approval details
    # =========================================================================

    def get_approval_details(self, withdrawal_id: int):
        """
        Retrieve focused approval details for the withdrawal request.
        """
        return self.repository.get_approval_details(withdrawal_id)