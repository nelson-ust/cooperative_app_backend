from __future__ import annotations

"""
schemas/cooperative_loan_schemas.py

Pydantic schemas for the Cooperative Loan Management module.

This module defines the API contracts for:
- loan creation and update
- guarantor actions
- committee decisions
- loan computation
- repayment schedule generation
- repayment posting
- workflow submission / approval / rejection / return / comment
- employee non-member verification
- loan detail and listing responses
- generic approval details output

Key business interpretation captured in this schema
---------------------------------------------------
The requester is expected to propose a repayment plan that is convenient for
them, but that plan is not automatically final. It is a requested/preferred
repayment arrangement that is still subject to review and approval by the
appropriate stakeholders.

Because of that, this schema distinguishes between:
1. the requester's proposed repayment plan
2. the approved/computed repayment structure that is later derived and stored
   in the loan computation / repayment schedule records

Important implementation note
-----------------------------
The current SQLAlchemy `CooperativeLoan` model shown earlier does not yet expose
dedicated columns for storing a structured "requested repayment plan" object.
Therefore, the nested repayment-plan payload included here is part of the API
contract and should be persisted by the repository/service layer using one of
the following strategies until the database is extended:

- serialize into linked `CooperativeRequest.description`
- serialize into a request metadata/document structure
- introduce dedicated database fields later

This schema is therefore "API-ready" and "business-rule ready", but persistence
logic must be aligned in the repository/service implementation.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.all_models import (
    CooperativeLoanBorrowerType,
    CooperativeLoanDecision,
    CooperativeLoanGuarantorRequirementReason,
    CooperativeLoanGuarantorStatus,
    CooperativeLoanStatus,
)


# ============================================================================
# REPAYMENT PLAN REQUEST MODELS
# ============================================================================


class CooperativeLoanRequestedRepaymentPlanIn(BaseModel):
    """
    Requester's preferred repayment plan.

    Why this exists
    ---------------
    The requester is expected to state the repayment arrangement that is most
    convenient for them. That proposed arrangement is *not final*; it is
    subject to approval, computation, and policy validation.

    How this differs from final loan computation
    --------------------------------------------
    This schema captures the borrower's preference, such as:
    - when repayment should start
    - which day of the month is convenient
    - how many installments are preferred
    - what installment amount the requester is comfortable with
    - any explanatory note

    The final approved repayment structure may still differ after:
    - loan amount approval
    - interest computation
    - processing fee computation
    - committee or finance review
    - policy enforcement

    Persistence note
    ----------------
    Since the current database model does not yet contain dedicated columns for
    this structured object, the repository/service should temporarily persist it
    in a serialized form until the model is extended.
    """

    repayment_frequency: Literal["MONTHLY"] = Field(
        default="MONTHLY",
        description="Current schema supports monthly repayment plans.",
    )
    preferred_start_date: Optional[date] = Field(
        default=None,
        description="Preferred date the borrower would like repayment to start.",
    )
    preferred_first_payment_date: Optional[date] = Field(
        default=None,
        description="Preferred date for the first actual installment payment.",
    )
    preferred_installment_day: Optional[int] = Field(
        default=None,
        ge=1,
        le=31,
        description="Preferred day of the month for installment deductions/payments.",
    )
    preferred_number_of_installments: Optional[int] = Field(
        default=None,
        ge=1,
        le=12,
        description="Preferred number of installments proposed by the requester.",
    )
    preferred_installment_amount: Optional[Decimal] = Field(
        default=None,
        gt=0,
        description="Preferred installment amount the requester believes is comfortable.",
    )
    preferred_balloon_payment: Optional[Decimal] = Field(
        default=None,
        ge=0,
        description="Optional final lump-sum payment if the repayment arrangement includes one.",
    )
    salary_deduction_authorized: bool = Field(
        default=False,
        description="Whether the requester authorizes salary deduction where applicable.",
    )
    repayment_note: Optional[str] = Field(
        default=None,
        description="Free-text explanation supporting the requested repayment plan.",
    )

    @model_validator(mode="after")
    def validate_requested_repayment_plan(self):
        """
        Validate the internal consistency of the proposed repayment plan.

        Business reasoning
        ------------------
        - At least one meaningful repayment preference should be present.
        - If both preferred start date and first payment date are provided, the
          first payment date should not precede the preferred start date.
        """
        if not any(
            [
                self.preferred_start_date,
                self.preferred_first_payment_date,
                self.preferred_installment_day,
                self.preferred_number_of_installments,
                self.preferred_installment_amount,
                self.preferred_balloon_payment,
                self.repayment_note,
            ]
        ):
            raise ValueError(
                "At least one repayment plan preference must be provided."
            )

        if (
            self.preferred_start_date
            and self.preferred_first_payment_date
            and self.preferred_first_payment_date < self.preferred_start_date
        ):
            raise ValueError(
                "preferred_first_payment_date cannot be earlier than preferred_start_date."
            )

        return self


class CooperativeLoanRequestedRepaymentPlanOut(BaseModel):
    """
    Read model for the requester's proposed repayment plan.

    This is primarily useful for APIs that want to echo back the submitted
    repayment preference alongside the loan record.
    """

    repayment_frequency: str = "MONTHLY"
    preferred_start_date: Optional[date] = None
    preferred_first_payment_date: Optional[date] = None
    preferred_installment_day: Optional[int] = None
    preferred_number_of_installments: Optional[int] = None
    preferred_installment_amount: Optional[Decimal] = None
    preferred_balloon_payment: Optional[Decimal] = None
    salary_deduction_authorized: bool = False
    repayment_note: Optional[str] = None


# ============================================================================
# SHARED / NESTED REQUEST MODELS
# ============================================================================


class CooperativeLoanGuarantorBase(BaseModel):
    """
    Base payload for a guarantor row.

    Each guarantor is attached to a slot (`guarantor_no`), which aligns with
    the current database rule that allows up to two guarantors.
    """

    guarantor_no: int = Field(..., ge=1, le=2)
    guarantor_contributor_id: int = Field(..., gt=0)


class CooperativeLoanGuarantorCreate(CooperativeLoanGuarantorBase):
    """
    Payload for assigning a guarantor to a loan.
    """

    pass


class CooperativeLoanGuarantorReplaceIn(BaseModel):
    """
    Payload for replacing an existing guarantor slot with another contributor.
    """

    guarantor_no: int = Field(..., ge=1, le=2)
    replacement_guarantor_contributor_id: int = Field(..., gt=0)
    note: Optional[str] = None


class CooperativeLoanGuarantorResponseIn(BaseModel):
    """
    Payload for a guarantor response action.

    The route/action determines whether this is approval or rejection.
    """

    note: Optional[str] = None


class CooperativeLoanCommitteeDecisionIn(BaseModel):
    """
    Payload for recording a committee decision at the loan-domain level.
    """

    decision: CooperativeLoanDecision
    note: Optional[str] = None


class CooperativeLoanComputeIn(BaseModel):
    """
    Payload for loan term computation or recomputation.

    Why overrides exist
    -------------------
    In many approval processes, the approved amount may differ from the
    requested amount. These optional overrides allow recalculating the final
    payable structure based on the decision being considered.
    """

    principal_override: Optional[Decimal] = Field(default=None, gt=0)
    approved_amount_override: Optional[Decimal] = Field(default=None, gt=0)
    note: Optional[str] = None


class CooperativeLoanScheduleGenerateIn(BaseModel):
    """
    Payload for repayment schedule generation.
    """

    start_date: Optional[date] = None
    replace_existing: bool = False


class CooperativeLoanRepaymentCreate(BaseModel):
    """
    Payload for posting a repayment against a loan.

    Notes
    -----
    - `schedule_id` is optional because some repayment postings may be recorded
      first and linked later, depending on operational flow.
    - `verify_now` supports workflows where repayment verification is done at
      the point of posting.
    """

    amount_paid: Decimal = Field(..., gt=0)
    schedule_id: Optional[int] = Field(default=None, gt=0)
    payment_reference: Optional[str] = None
    evidence_s3_key: Optional[str] = None
    repayment_source: Optional[str] = None
    batch_reference: Optional[str] = None
    bulk_upload_reference: Optional[str] = None
    note: Optional[str] = None
    verify_now: bool = False


class CooperativeLoanDisburseIn(BaseModel):
    """
    Payload for disbursing an approved loan.

    `generate_schedule_if_missing` allows finance to ensure the repayment
    schedule exists as part of disbursement.
    """

    disbursement_reference: Optional[str] = None
    note: Optional[str] = None
    generate_schedule_if_missing: bool = True
    schedule_start_date: Optional[date] = None


class CooperativeLoanWorkflowSubmitIn(BaseModel):
    """
    Payload for submitting a loan into the generic cooperative workflow.

    `flow_id` is optional because the default approval flow for
    `CooperativeRequestType.LOAN` may be auto-resolved.
    """

    note: Optional[str] = None
    flow_id: Optional[int] = Field(default=None, gt=0)


class CooperativeLoanWorkflowApproveIn(BaseModel):
    """
    Payload for approving the current workflow step.

    `approved_amount` is optional because some workflows approve the request as
    submitted, while others explicitly revise the amount during approval.
    """

    note: Optional[str] = None
    approved_amount: Optional[Decimal] = Field(default=None, gt=0)


class CooperativeLoanWorkflowRejectIn(BaseModel):
    """
    Payload for rejecting a workflow step.

    A rejection note is required for traceability, audit, and feedback.
    """

    note: str = Field(..., min_length=1)


class CooperativeLoanWorkflowReturnIn(BaseModel):
    """
    Payload for returning a loan request for correction.
    """

    note: str = Field(..., min_length=1)


class CooperativeLoanWorkflowCommentIn(BaseModel):
    """
    Payload for adding a non-terminal comment in the workflow history.
    """

    note: str = Field(..., min_length=1)


class CooperativeLoanEmployeeNonMemberVerificationIn(BaseModel):
    """
    Payload for explicitly recording employee non-member verification.
    """

    note: Optional[str] = None


# ============================================================================
# CREATE / UPDATE PAYLOADS
# ============================================================================


class CooperativeLoanCreate(BaseModel):
    """
    Payload for creating a loan draft and its linked generic cooperative request.

    Business coverage
    -----------------
    This payload supports:
    - borrower selection / borrower identity
    - amount and tenure
    - material-loan vendor details
    - guarantor setup
    - employee non-member verification override
    - request title/description for the generic linked request
    - requester-proposed repayment plan

    Important note
    --------------
    The final approved repayment terms are not taken directly from the
    `requested_repayment_plan`. Instead, this object captures what the borrower
    is asking for, and the approved schedule is determined later through
    computation and approval.
    """

    program_id: int = Field(..., gt=0)
    loan_type_id: Optional[int] = Field(default=None, gt=0)

    borrower_type: CooperativeLoanBorrowerType
    borrower_contributor_id: Optional[int] = Field(default=None, gt=0)

    borrower_full_name: Optional[str] = None
    borrower_email: Optional[str] = None
    borrower_phone: Optional[str] = None

    currency_id: Optional[int] = Field(default=None, gt=0)
    amount_requested: Decimal = Field(..., gt=0)
    purpose: Optional[str] = None

    # This remains the main loan-level tenure field currently supported by the model.
    tenure_months: Optional[int] = Field(default=None, ge=1, le=12)

    # New structured repayment-plan request from the borrower.
    requested_repayment_plan: Optional[CooperativeLoanRequestedRepaymentPlanIn] = Field(
        default=None,
        description=(
            "Borrower's proposed repayment arrangement. This is a requested plan, "
            "not necessarily the final approved schedule."
        ),
    )

    is_material_loan: bool = False
    vendor_name: Optional[str] = None
    vendor_contact: Optional[str] = None
    vendor_bank_account_name: Optional[str] = None
    vendor_bank_account_number: Optional[str] = None
    vendor_bank_id: Optional[int] = Field(default=None, gt=0)
    vendor_invoice_document_url: Optional[str] = None
    vendor_quote_document_url: Optional[str] = None

    guarantors_required_override: Optional[bool] = None
    required_guarantors_count_override: Optional[int] = Field(default=None, ge=0, le=2)
    guarantor_requirement_reason_override: Optional[
        CooperativeLoanGuarantorRequirementReason
    ] = None

    requires_employee_non_member_verification_override: Optional[bool] = None

    guarantors: List[CooperativeLoanGuarantorCreate] = Field(default_factory=list)

    request_title: Optional[str] = None
    request_description: Optional[str] = None

    @field_validator("guarantors")
    @classmethod
    def validate_guarantors_unique_slots(
        cls,
        value: List[CooperativeLoanGuarantorCreate],
    ):
        """
        Ensure guarantor slots and contributors are unique.

        Why this validation exists
        --------------------------
        - the same guarantor slot cannot appear twice
        - the same contributor cannot be assigned to multiple guarantor slots
        """
        slots = [item.guarantor_no for item in value]
        if len(slots) != len(set(slots)):
            raise ValueError("Duplicate guarantor_no values are not allowed.")

        contributor_ids = [item.guarantor_contributor_id for item in value]
        if len(contributor_ids) != len(set(contributor_ids)):
            raise ValueError("Duplicate guarantor_contributor_id values are not allowed.")

        return value

    @model_validator(mode="after")
    def validate_repayment_plan_vs_tenure(self):
        """
        Ensure repayment-plan preferences remain logically consistent with tenure.

        Logic
        -----
        If both:
        - `tenure_months`
        - `requested_repayment_plan.preferred_number_of_installments`
        are provided, they should normally align in this current monthly-plan
        design.
        """
        if (
            self.tenure_months is not None
            and self.requested_repayment_plan is not None
            and self.requested_repayment_plan.preferred_number_of_installments is not None
            and self.requested_repayment_plan.preferred_number_of_installments
            != self.tenure_months
        ):
            raise ValueError(
                "preferred_number_of_installments should match tenure_months under the current monthly repayment design."
            )

        return self


class CooperativeLoanUpdate(BaseModel):
    """
    Payload for updating a draft or returned loan.

    This includes editable business fields as well as the borrower-requested
    repayment plan, since the requester may want to revise it before final
    submission or after return-for-correction.
    """

    loan_type_id: Optional[int] = Field(default=None, gt=0)

    borrower_full_name: Optional[str] = None
    borrower_email: Optional[str] = None
    borrower_phone: Optional[str] = None

    currency_id: Optional[int] = Field(default=None, gt=0)
    amount_requested: Optional[Decimal] = Field(default=None, gt=0)
    purpose: Optional[str] = None
    tenure_months: Optional[int] = Field(default=None, ge=1, le=12)

    requested_repayment_plan: Optional[CooperativeLoanRequestedRepaymentPlanIn] = Field(
        default=None,
        description="Updated borrower-proposed repayment plan, still subject to approval.",
    )

    is_material_loan: Optional[bool] = None
    vendor_name: Optional[str] = None
    vendor_contact: Optional[str] = None
    vendor_bank_account_name: Optional[str] = None
    vendor_bank_account_number: Optional[str] = None
    vendor_bank_id: Optional[int] = Field(default=None, gt=0)
    vendor_invoice_document_url: Optional[str] = None
    vendor_quote_document_url: Optional[str] = None

    request_title: Optional[str] = None
    request_description: Optional[str] = None


# ============================================================================
# RESPONSE MODELS
# ============================================================================


class CooperativeLoanGuarantorOut(BaseModel):
    """
    Read model for guarantor records linked to a loan.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    loan_id: int
    guarantor_no: int
    guarantor_contributor_id: int
    status: CooperativeLoanGuarantorStatus
    guarantor_membership_class_snapshot: Optional[str] = None
    guarantor_wallet_balance_snapshot: Optional[Decimal] = None
    assigned_at: datetime
    assigned_by_user_id: Optional[int] = None
    responded_at: Optional[datetime] = None
    response_note: Optional[str] = None
    approved_by_user_id: Optional[int] = None
    replaced_by_guarantor_id: Optional[int] = None


class CooperativeLoanCommitteeDecisionOut(BaseModel):
    """
    Read model for committee decisions.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    loan_id: int
    decided_by_user_id: Optional[int] = None
    decision: CooperativeLoanDecision
    note: Optional[str] = None
    decided_at: datetime


class CooperativeLoanComputationOut(BaseModel):
    """
    Read model for final computed loan terms.

    This represents the approved/computed loan structure, which may differ from
    the requester's proposed repayment plan.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    loan_id: int
    computed_by_user_id: Optional[int] = None
    computed_at: datetime
    principal: Decimal
    interest_rate: Decimal
    interest_amount: Decimal
    total_payable: Decimal
    tenure_months: int
    installment_amount: Decimal
    note: Optional[str] = None


class CooperativeLoanRepaymentScheduleOut(BaseModel):
    """
    Read model for generated repayment schedule rows.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    loan_id: int
    installment_no: int
    due_date: date
    amount_due: Decimal
    amount_paid: Decimal
    status: str
    paid_at: Optional[datetime] = None
    note: Optional[str] = None


class CooperativeLoanRepaymentOut(BaseModel):
    """
    Read model for repayment postings.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    loan_id: int
    schedule_id: Optional[int] = None
    amount_paid: Decimal
    paid_at: datetime
    payment_reference: Optional[str] = None
    evidence_s3_key: Optional[str] = None
    repayment_source: Optional[str] = None
    batch_reference: Optional[str] = None
    bulk_upload_reference: Optional[str] = None
    recorded_by_user_id: Optional[int] = None
    verified_by_user_id: Optional[int] = None
    verified_at: Optional[datetime] = None
    note: Optional[str] = None


class CooperativeLoanEventOut(BaseModel):
    """
    Read model for loan lifecycle events.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    loan_id: int
    from_status: Optional[CooperativeLoanStatus] = None
    to_status: CooperativeLoanStatus
    action: str
    note: Optional[str] = None
    acted_by_user_id: Optional[int] = None
    acted_at: datetime


class CooperativeLoanOut(BaseModel):
    """
    Rich read model for a single loan.

    This response includes:
    - core loan fields
    - guarantors
    - committee decisions
    - computation
    - repayment schedule
    - repayments
    - events
    - optional generic approval details
    - optional requested repayment plan echo

    Implementation note
    -------------------
    Since the current ORM model does not natively expose a structured requested
    repayment plan field, `requested_repayment_plan` may need to be injected at
    serialization time by the service/repository layer if you choose to echo it.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    program_id: int
    request_id: Optional[int] = None
    loan_type_id: Optional[int] = None

    borrower_type: CooperativeLoanBorrowerType
    borrower_contributor_id: Optional[int] = None
    borrower_full_name: Optional[str] = None
    borrower_email: Optional[str] = None
    borrower_phone: Optional[str] = None

    borrower_member_type_snapshot: Optional[str] = None
    borrower_membership_class_snapshot: Optional[str] = None

    currency_id: Optional[int] = None
    amount_requested: Decimal
    approved_amount: Optional[Decimal] = None
    purpose: Optional[str] = None
    tenure_months: Optional[int] = None
    status: CooperativeLoanStatus

    # Borrower's preferred plan, not the final approved structure.
    requested_repayment_plan: Optional[CooperativeLoanRequestedRepaymentPlanOut] = None

    interest_rate: Optional[Decimal] = None
    processing_fee_amount: Optional[Decimal] = None
    total_payable: Optional[Decimal] = None
    installment_amount: Optional[Decimal] = None

    is_material_loan: bool
    vendor_name: Optional[str] = None
    vendor_contact: Optional[str] = None
    vendor_bank_account_name: Optional[str] = None
    vendor_bank_account_number: Optional[str] = None
    vendor_bank_id: Optional[int] = None
    vendor_invoice_document_url: Optional[str] = None
    vendor_quote_document_url: Optional[str] = None

    borrower_total_contributions_snapshot: Optional[Decimal] = None

    guarantors_required: bool
    required_guarantors_count: int
    guarantor_requirement_reason: CooperativeLoanGuarantorRequirementReason
    guarantor_requirement_evaluated_at: Optional[datetime] = None

    requires_employee_non_member_verification: bool
    employee_non_member_verified_by_user_id: Optional[int] = None
    employee_non_member_verified_at: Optional[datetime] = None

    submitted_at: Optional[datetime] = None
    submitted_by_user_id: Optional[int] = None
    disbursed_at: Optional[datetime] = None
    disbursed_by_user_id: Optional[int] = None
    disbursement_reference: Optional[str] = None

    guarantors: List[CooperativeLoanGuarantorOut] = Field(default_factory=list)
    committee_decisions: List[CooperativeLoanCommitteeDecisionOut] = Field(default_factory=list)
    computation: Optional[CooperativeLoanComputationOut] = None
    repayment_schedule: List[CooperativeLoanRepaymentScheduleOut] = Field(default_factory=list)
    repayments: List[CooperativeLoanRepaymentOut] = Field(default_factory=list)
    events: List[CooperativeLoanEventOut] = Field(default_factory=list)

    # Generic workflow approval details populated dynamically when needed.
    approval_details: Optional[Dict[str, Any]] = None


class CooperativeLoanListItem(BaseModel):
    """
    Lightweight response model for loan listing endpoints.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    program_id: int
    request_id: Optional[int] = None
    loan_type_id: Optional[int] = None
    borrower_type: CooperativeLoanBorrowerType
    borrower_contributor_id: Optional[int] = None
    borrower_full_name: Optional[str] = None
    amount_requested: Decimal
    approved_amount: Optional[Decimal] = None
    tenure_months: Optional[int] = None
    status: CooperativeLoanStatus
    submitted_at: Optional[datetime] = None
    disbursed_at: Optional[datetime] = None


class CooperativeLoanApprovalDetailsOut(BaseModel):
    """
    Response contract for generic workflow approval details linked to a loan.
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