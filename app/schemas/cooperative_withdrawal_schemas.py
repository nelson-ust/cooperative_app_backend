from __future__ import annotations

"""
schemas/cooperative_withdrawal_schemas.py

Pydantic schemas for the Cooperative Withdrawal module.

Purpose
-------
This module defines the API request/response contracts for managing
`CooperativeWithdrawalRequest` records and their interaction with the generic
cooperative approval workflow.

Business coverage
-----------------
The withdrawal module supports:
- withdrawal request draft creation
- eligibility evaluation
- contribution balance snapshot capture
- outstanding loan balance snapshot capture
- workflow submission / approval / rejection / return
- payout processing and wallet linkage
- lifecycle status reporting

Key design principle
--------------------
A withdrawal request is both:
1. a domain record (`CooperativeWithdrawalRequest`)
2. a generic approval request (`CooperativeRequest`)

The domain record stores the financial and business state of the withdrawal,
while the generic request/workflow layer stores the shared approval progression.

Lifecycle interpretation
------------------------
At the withdrawal-domain level, the main states are:
- DRAFT
- SUBMITTED
- PENDING_APPROVAL
- APPROVED
- REJECTED
- PROCESSING
- PAID
- CANCELLED

At the generic workflow level, the shared request/workflow layer may express:
- DRAFT
- SUBMITTED
- IN_REVIEW
- APPROVED
- REJECTED
- RETURNED
- CANCELLED

The repository/service layer is responsible for synchronizing these two views.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.all_models import CooperativeWithdrawalStatus, CooperativeWithdrawalType


class CooperativeWithdrawalCreate(BaseModel):
    """
    Input schema for creating a withdrawal draft.

    This creates the domain withdrawal record and its linked generic
    `CooperativeRequest` in draft state.

    Required business inputs
    ------------------------
    - program id
    - contributor id
    - withdrawal type
    - requested amount

    Optional business inputs
    ------------------------
    - requested reason
    - notice date
    - request title / description for the generic request envelope
    """

    program_id: int = Field(..., gt=0)
    contributor_id: int = Field(..., gt=0)
    withdrawal_type: CooperativeWithdrawalType
    requested_amount: Decimal = Field(..., gt=0)
    requested_reason: Optional[str] = None
    notice_date: Optional[date] = None

    request_title: Optional[str] = Field(
        default=None,
        description="Optional title for the linked generic cooperative request.",
    )
    request_description: Optional[str] = Field(
        default=None,
        description="Optional description for the linked generic cooperative request.",
    )

    @model_validator(mode="after")
    def validate_notice_date_logic(self):
        """
        Validate optional notice date logic.

        Current behavior
        ----------------
        No hard date comparison is enforced here because the cooperative program
        may define its own notice-day policy. The repository will enforce those
        business rules where applicable.
        """
        return self


class CooperativeWithdrawalUpdate(BaseModel):
    """
    Partial-update schema for a withdrawal draft or returned request.

    This supports editing the request before submission or after return-for-
    correction.
    """

    withdrawal_type: Optional[CooperativeWithdrawalType] = None
    requested_amount: Optional[Decimal] = Field(default=None, gt=0)
    requested_reason: Optional[str] = None
    notice_date: Optional[date] = None

    request_title: Optional[str] = None
    request_description: Optional[str] = None


class CooperativeWithdrawalSubmitIn(BaseModel):
    """
    Input schema for submitting a withdrawal request into the generic workflow.
    """

    note: Optional[str] = None
    flow_id: Optional[int] = Field(
        default=None,
        gt=0,
        description="Optional explicit cooperative approval flow id.",
    )


class CooperativeWithdrawalApproveIn(BaseModel):
    """
    Input schema for approving the current workflow step for a withdrawal.

    `approved_amount` is optional because some approval stages may preserve the
    originally requested amount, while others may revise it.
    """

    note: Optional[str] = None
    approved_amount: Optional[Decimal] = Field(default=None, gt=0)


class CooperativeWithdrawalRejectIn(BaseModel):
    """
    Input schema for rejecting a withdrawal request.
    """

    note: str = Field(..., min_length=1)


class CooperativeWithdrawalReturnIn(BaseModel):
    """
    Input schema for returning a withdrawal request for correction.
    """

    note: str = Field(..., min_length=1)


class CooperativeWithdrawalCommentIn(BaseModel):
    """
    Input schema for adding a non-terminal workflow comment.
    """

    note: str = Field(..., min_length=1)


class CooperativeWithdrawalPayoutIn(BaseModel):
    """
    Input schema for recording withdrawal payout/payment.

    Purpose
    -------
    Once a withdrawal reaches an approved state and payment is processed, this
    payload is used to mark the request as paid and optionally link the payout
    to a wallet transaction.

    Fields
    ------
    payout_reference:
        External or internal payout/payment reference.
    payout_wallet_tx_id:
        Optional linked `CooperativeWalletTransaction.id`.
    note:
        Optional payout-processing note.
    mark_processing_first:
        Whether the repository should move the withdrawal through PROCESSING
        before finalizing as PAID.
    """

    payout_reference: Optional[str] = None
    payout_wallet_tx_id: Optional[int] = Field(default=None, gt=0)
    note: Optional[str] = None
    mark_processing_first: bool = True


class CooperativeWithdrawalCancelIn(BaseModel):
    """
    Input schema for cancelling a withdrawal request.
    """

    note: Optional[str] = None


class CooperativeWithdrawalApprovalDetailsOut(BaseModel):
    """
    Focused approval-details payload for workflow UI components.
    """

    request_id: int
    request_no: str
    request_type: str
    request_status: str
    workflow_status: Optional[str] = None
    submitted_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    step_count: int
    completed_steps: int
    progress_percentage: float
    is_completed: bool
    approval_history: List[Dict[str, Any]] = Field(default_factory=list)
    current_step: Optional[Dict[str, Any]] = None
    next_step: Optional[Dict[str, Any]] = None


class CooperativeWithdrawalListItemOut(BaseModel):
    """
    Lightweight list-item response for withdrawal listing endpoints.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    program_id: int
    contributor_id: int
    request_id: Optional[int] = None
    withdrawal_type: CooperativeWithdrawalType
    status: CooperativeWithdrawalStatus
    requested_amount: Decimal
    approved_amount: Optional[Decimal] = None
    is_eligible: Optional[bool] = None
    notice_date: Optional[date] = None
    approved_at: Optional[datetime] = None
    paid_at: Optional[datetime] = None


class CooperativeWithdrawalOut(BaseModel):
    """
    Rich read model for a single withdrawal request.

    This combines:
    - core withdrawal business fields
    - linked generic request details
    - approval details
    - payout linkage
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    program_id: int
    contributor_id: int
    request_id: Optional[int] = None

    withdrawal_type: CooperativeWithdrawalType
    status: CooperativeWithdrawalStatus

    requested_amount: Decimal
    approved_amount: Optional[Decimal] = None

    available_contribution_balance_snapshot: Optional[Decimal] = None
    outstanding_loan_balance_snapshot: Optional[Decimal] = None

    requested_reason: Optional[str] = None
    notice_date: Optional[date] = None

    is_eligible: Optional[bool] = None
    eligibility_note: Optional[str] = None

    submitted_by_user_id: Optional[int] = None
    approved_by_user_id: Optional[int] = None

    approved_at: Optional[datetime] = None
    paid_at: Optional[datetime] = None
    payout_reference: Optional[str] = None
    payout_wallet_tx_id: Optional[int] = None

    is_active: bool
    date_created: datetime
    date_updated: Optional[datetime] = None

    approval_details: Optional[Dict[str, Any]] = None