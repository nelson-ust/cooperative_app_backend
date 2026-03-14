# #schemas/cooperative_contribution_schemas.py
# from __future__ import annotations

# """
# schemas/cooperative_contribution_schemas.py

# Pydantic schemas for Cooperative Contribution Management.

# This module covers the contribution-management flows required by the
# standalone cooperative application:

# 1. Employee payroll batch contribution import
# 2. Non-employee direct contribution submission with proof upload
# 3. Contribution verification / rejection
# 4. Contribution posting response payloads
# 5. Payment intent initialization
# 6. Payment reconciliation / webhook / manual verification
# 7. Query/list/report style response objects

# Design goals
# ------------
# - Keep request schemas strict and explicit.
# - Keep response schemas rich enough for admin and self-service clients.
# - Support both JSON and multipart flows.
# - Preserve payment-attempt lifecycle separately from posted contribution lifecycle.
# - Avoid embedding business logic in schemas beyond validation and normalization.

# Important domain rules reflected here
# -------------------------------------
# - Payroll contributions remain pending until Financial Secretary verification.
# - Direct contributions may carry uploaded evidence.
# - Verification approval should eventually lead to posting into:
#   - CooperativeWalletTransaction
#   - CooperativeMemberLedgerEntry
#   - contributor cached balances
# - Rejection never affects balances.
# - One payment attempt should fulfill at most one contribution.
# """

# import json
# from datetime import date, datetime
# from decimal import Decimal
# from typing import Any, Dict, List, Optional

# from fastapi import Form, HTTPException
# from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# from app.models.all_models import (
#     CooperativeContributionPaymentStatus,
#     CooperativeContributionSource,
#     CooperativeNotificationChannel,
#     CooperativePaymentGateway,
#     CooperativeVerificationStatus,
# )


# # ============================================================================
# # COMMON / SHARED
# # ============================================================================


# class ContributionBaseSchema(BaseModel):
#     """
#     Shared normalized fields for contribution payloads.

#     This is not meant to be used directly as a request or response payload,
#     but as a base to reduce duplication across related schemas.
#     """

#     program_id: int = Field(..., gt=0, description="Cooperative program ID.")
#     contributor_id: int = Field(..., gt=0, description="Contributor ID.")
#     currency_id: Optional[int] = Field(
#         None,
#         gt=0,
#         description="Currency ID for the contribution. Optional if program default is used.",
#     )
#     amount: Decimal = Field(
#         ...,
#         gt=0,
#         max_digits=18,
#         decimal_places=2,
#         description="Contribution amount.",
#         examples=["5000.00"],
#     )
#     period_start: date = Field(..., description="Contribution period start date.")
#     period_end: Optional[date] = Field(
#         None,
#         description="Contribution period end date. Optional for monthly fixed-period entries.",
#     )
#     payment_date: Optional[date] = Field(
#         None,
#         description="Date the payment was made or remitted.",
#     )
#     evidence_note: Optional[str] = Field(
#         None,
#         max_length=2000,
#         description="Optional note attached to submitted evidence or payment.",
#     )

#     @field_validator("amount")
#     @classmethod
#     def validate_amount(cls, value: Decimal) -> Decimal:
#         """
#         Ensure amount is strictly positive and normalized to two decimal places.
#         """
#         if value <= 0:
#             raise ValueError("Amount must be greater than zero.")
#         return value.quantize(Decimal("0.01"))

#     @model_validator(mode="after")
#     def validate_periods(self) -> "ContributionBaseSchema":
#         """
#         Ensure the period end, when supplied, does not come before period start.
#         """
#         if self.period_end and self.period_end < self.period_start:
#             raise ValueError("period_end cannot be earlier than period_start.")
#         return self


# # ============================================================================
# # PAYROLL BATCH IMPORT
# # ============================================================================


# class PayrollContributionLineIn(BaseModel):
#     """
#     One employee contribution line inside a payroll batch import.

#     Each line becomes one pending CooperativeContribution row after validation.
#     """

#     contributor_id: int = Field(..., gt=0, description="Target contributor ID.")
#     amount: Decimal = Field(..., gt=0, description="Contribution amount for this line.")
#     currency_id: Optional[int] = Field(None, gt=0, description="Optional currency ID.")
#     period_start: date = Field(..., description="Contribution period start date.")
#     period_end: Optional[date] = Field(None, description="Contribution period end date.")
#     payment_date: Optional[date] = Field(None, description="Payroll remittance/payment date.")
#     evidence_note: Optional[str] = Field(
#         None,
#         max_length=1000,
#         description="Optional note for the imported contribution line.",
#     )

#     @field_validator("amount")
#     @classmethod
#     def normalize_amount(cls, value: Decimal) -> Decimal:
#         if value <= 0:
#             raise ValueError("amount must be greater than zero.")
#         return value.quantize(Decimal("0.01"))

#     @model_validator(mode="after")
#     def validate_periods(self) -> "PayrollContributionLineIn":
#         if self.period_end and self.period_end < self.period_start:
#             raise ValueError("period_end cannot be earlier than period_start.")
#         return self


# class PayrollContributionBatchIn(BaseModel):
#     """
#     Request payload for bulk employee payroll contribution import.

#     A single request may contain many contribution lines. The service layer
#     will validate each contributor and create one pending contribution row
#     per valid line.
#     """

#     program_id: int = Field(..., gt=0, description="Cooperative program ID.")
#     batch_reference: str = Field(
#         ...,
#         min_length=2,
#         max_length=100,
#         description="Finance/payroll remittance batch reference.",
#     )
#     bulk_upload_reference: str = Field(
#         ...,
#         min_length=2,
#         max_length=100,
#         description="Unique bulk upload reference from import session or payroll file.",
#     )
#     lines: List[PayrollContributionLineIn] = Field(
#         ...,
#         min_length=1,
#         description="Contribution lines to import.",
#     )

#     @field_validator("batch_reference", "bulk_upload_reference")
#     @classmethod
#     def normalize_ref(cls, value: str) -> str:
#         cleaned = value.strip()
#         if not cleaned:
#             raise ValueError("Reference cannot be empty.")
#         return cleaned

#     @model_validator(mode="after")
#     def ensure_non_empty_lines(self) -> "PayrollContributionBatchIn":
#         if not self.lines:
#             raise ValueError("At least one contribution line is required.")
#         return self


# class PayrollContributionBatchResult(BaseModel):
#     """
#     Summary result for a payroll batch import operation.
#     """

#     created_count: int = Field(..., ge=0)
#     skipped_count: int = Field(..., ge=0)
#     batch_reference: str
#     bulk_upload_reference: str
#     created_contribution_ids: List[int] = Field(default_factory=list)
#     skipped_reasons: List[str] = Field(default_factory=list)


# # ============================================================================
# # DIRECT CONTRIBUTION SUBMISSION
# # ============================================================================


# class DirectContributionCreateIn(ContributionBaseSchema):
#     """
#     JSON request payload for direct contribution submission.

#     This is primarily useful for service-to-service or internal API clients.
#     For file upload flows, see `DirectContributionMultipartIn`.
#     """

#     source: CooperativeContributionSource = Field(
#         default=CooperativeContributionSource.DIRECT_PAYMENT,
#         description="Contribution source for direct submission.",
#     )

#     @field_validator("source")
#     @classmethod
#     def validate_direct_source(
#         cls, value: CooperativeContributionSource
#     ) -> CooperativeContributionSource:
#         allowed = {
#             CooperativeContributionSource.DIRECT_PAYMENT,
#             CooperativeContributionSource.BANK_TRANSFER,
#             CooperativeContributionSource.PAYMENT_GATEWAY,
#             CooperativeContributionSource.ADJUSTMENT,
#         }
#         if value not in allowed:
#             raise ValueError("Invalid source for direct contribution submission.")
#         return value


# class DirectContributionMultipartIn(BaseModel):
#     """
#     Helper schema for parsing multipart form submissions.

#     Expected multipart field:
#         payload_json: JSON string representing `DirectContributionCreateIn`

#     Use:
#         payload = DirectContributionMultipartIn.as_form(payload_json)
#     """

#     payload_json: str

#     @classmethod
#     def as_form(cls, payload_json: str = Form(...)) -> "DirectContributionMultipartIn":
#         return cls(payload_json=payload_json)

#     def parse_payload(self) -> DirectContributionCreateIn:
#         """
#         Parse the JSON payload from multipart form-data into a strongly typed schema.
#         """
#         try:
#             data = json.loads(self.payload_json)
#         except json.JSONDecodeError as exc:
#             raise HTTPException(status_code=400, detail=f"Invalid payload_json: {exc}") from exc

#         try:
#             return DirectContributionCreateIn(**data)
#         except Exception as exc:
#             raise HTTPException(status_code=422, detail=str(exc)) from exc


# # ============================================================================
# # VERIFICATION / REJECTION / POSTING
# # ============================================================================


# class ContributionVerifyIn(BaseModel):
#     """
#     Request payload for verifying a pending contribution.

#     Notes:
#     - Only Financial Secretary should be allowed to perform this action.
#     - Approval can optionally include a note and payment verification metadata.
#     """

#     note: Optional[str] = Field(
#         None,
#         max_length=2000,
#         description="Optional note from verifier.",
#     )
#     create_payment_verification_record: bool = Field(
#         default=True,
#         description="Whether to create a CooperativePaymentVerification record on approval.",
#     )
#     payment_reference: Optional[str] = Field(
#         None,
#         max_length=150,
#         description="Optional payment reference supplied at verification time.",
#     )
#     payment_channel: Optional[str] = Field(
#         None,
#         max_length=100,
#         description="Optional payment channel such as bank transfer or cash deposit.",
#     )
#     gateway_name: Optional[str] = Field(
#         None,
#         max_length=100,
#         description="Optional gateway/provider name.",
#     )
#     gateway_event_id: Optional[str] = Field(
#         None,
#         max_length=150,
#         description="Optional external event ID from gateway or reconciliation feed.",
#     )


# class ContributionRejectIn(BaseModel):
#     """
#     Request payload for rejecting a pending contribution.
#     """

#     rejection_reason: str = Field(
#         ...,
#         min_length=3,
#         max_length=2000,
#         description="Reason for rejecting the contribution.",
#     )


# class ContributionPostResult(BaseModel):
#     """
#     Result returned after successful contribution posting.

#     This captures the financial records created during the posting step.
#     """

#     contribution_id: int
#     wallet_transaction_id: int
#     ledger_entry_id: int
#     contribution_balance_cached: Decimal
#     wallet_balance_cached: Decimal


# # ============================================================================
# # PAYMENT INTENT / RECONCILIATION
# # ============================================================================


# class ContributionPaymentIntentIn(BaseModel):
#     """
#     Request payload for initializing a contribution payment intent.

#     This intentionally does not create a verified contribution yet.
#     It creates a payment-attempt record that may later fulfill a real
#     CooperativeContribution after reconciliation.
#     """

#     program_id: int = Field(..., gt=0)
#     contributor_id: int = Field(..., gt=0)
#     gateway: CooperativePaymentGateway = Field(
#         default=CooperativePaymentGateway.PAYSTACK
#     )
#     currency_id: Optional[int] = Field(None, gt=0)
#     amount: Decimal = Field(..., gt=0)
#     period_start: date
#     period_end: Optional[date] = None
#     payment_date: Optional[date] = None
#     payer_email: Optional[str] = Field(None, max_length=255)
#     payer_phone: Optional[str] = Field(None, max_length=50)
#     evidence_note: Optional[str] = Field(None, max_length=2000)
#     source: CooperativeContributionSource = Field(
#         default=CooperativeContributionSource.PAYMENT_GATEWAY
#     )

#     @field_validator("amount")
#     @classmethod
#     def validate_amount(cls, value: Decimal) -> Decimal:
#         if value <= 0:
#             raise ValueError("amount must be greater than zero.")
#         return value.quantize(Decimal("0.01"))

#     @model_validator(mode="after")
#     def validate_periods(self) -> "ContributionPaymentIntentIn":
#         if self.period_end and self.period_end < self.period_start:
#             raise ValueError("period_end cannot be earlier than period_start.")
#         return self


# class ContributionPaymentIntentOut(BaseModel):
#     """
#     Response payload for initialized payment intent.

#     The authorization URL/access code may come from the gateway integration.
#     For now this schema supports both real and placeholder initialization flows.
#     """

#     id: int
#     reference: str
#     gateway: CooperativePaymentGateway
#     status: CooperativeContributionPaymentStatus
#     amount: Decimal
#     authorization_url: Optional[str] = None
#     access_code: Optional[str] = None


# class ContributionPaymentManualVerifyIn(BaseModel):
#     """
#     Manual reconciliation / verification payload for a payment attempt.
#     """

#     payment_reference: str = Field(..., min_length=2, max_length=120)
#     gateway_status: str = Field(..., min_length=2, max_length=80)
#     amount_paid: Decimal = Field(..., gt=0)
#     gateway_amount_paid_subunit: Optional[int] = Field(None, ge=0)
#     payment_date: Optional[date] = None
#     note: Optional[str] = Field(None, max_length=2000)
#     create_real_contribution: bool = Field(
#         default=True,
#         description="Whether a successful payment should fulfill into a real contribution.",
#     )

#     @field_validator("payment_reference", "gateway_status")
#     @classmethod
#     def normalize_str(cls, value: str) -> str:
#         cleaned = value.strip()
#         if not cleaned:
#             raise ValueError("Value cannot be empty.")
#         return cleaned

#     @field_validator("amount_paid")
#     @classmethod
#     def validate_amount_paid(cls, value: Decimal) -> Decimal:
#         if value <= 0:
#             raise ValueError("amount_paid must be greater than zero.")
#         return value.quantize(Decimal("0.01"))


# class ContributionPaymentWebhookIn(BaseModel):
#     """
#     Generic webhook payload for gateway reconciliation.

#     This intentionally stays flexible because gateway payloads often vary.
#     You can later specialize this for Paystack or any other provider.
#     """

#     reference: str = Field(..., min_length=2, max_length=120)
#     gateway_status: str = Field(..., min_length=2, max_length=80)
#     amount_paid: Optional[Decimal] = Field(None, gt=0)
#     gateway_amount_paid_subunit: Optional[int] = Field(None, ge=0)
#     payment_date: Optional[date] = None
#     raw_payload: Optional[Dict[str, Any]] = Field(
#         default=None,
#         description="Optional raw gateway event body retained for audit/debug.",
#     )


# # ============================================================================
# # READ / LIST RESPONSES
# # ============================================================================


# class ContributionRead(BaseModel):
#     """
#     Full contribution read response.
#     """

#     model_config = ConfigDict(from_attributes=True)

#     id: int
#     program_id: int
#     contributor_id: int
#     source: CooperativeContributionSource
#     status: CooperativeVerificationStatus
#     currency_id: Optional[int]
#     amount: Decimal
#     period_start: date
#     period_end: Optional[date]
#     payment_date: Optional[date]
#     evidence_s3_key: Optional[str]
#     evidence_note: Optional[str]
#     batch_reference: Optional[str]
#     bulk_upload_reference: Optional[str]
#     created_by_user_id: Optional[int]
#     verified_by_user_id: Optional[int]
#     verified_at: Optional[datetime]


# class ContributionListResponse(BaseModel):
#     """
#     Paginated-style list response for contributions.
#     """

#     total: int
#     items: List[ContributionRead]


# class ContributionActionResponse(BaseModel):
#     """
#     Generic action response for contribution operations.
#     """

#     message: str
#     contribution: ContributionRead
#     post_result: Optional[ContributionPostResult] = None


# class ContributionPaymentRead(BaseModel):
#     """
#     Read response for payment intent/attempt records.
#     """

#     model_config = ConfigDict(from_attributes=True)

#     id: int
#     program_id: int
#     contributor_id: int
#     contribution_id: Optional[int]
#     gateway: CooperativePaymentGateway
#     reference: str
#     access_code: Optional[str]
#     authorization_url: Optional[str]
#     source: CooperativeContributionSource
#     status: CooperativeContributionPaymentStatus
#     currency_id: Optional[int]
#     amount: Decimal
#     amount_paid: Optional[Decimal]
#     gateway_amount_paid_subunit: Optional[int]
#     period_start: date
#     period_end: Optional[date]
#     payment_date: Optional[date]
#     evidence_note: Optional[str]
#     payer_email: Optional[str]
#     payer_phone: Optional[str]
#     gateway_status: Optional[str]


# class ContributionPaymentActionResponse(BaseModel):
#     """
#     Generic response for payment-intent and reconciliation actions.
#     """

#     message: str
#     payment: ContributionPaymentRead
#     fulfilled_contribution: Optional[ContributionRead] = None


# # ============================================================================
# # OPTIONAL NOTIFICATION / ADMIN UTILITY
# # ============================================================================


# class ContributionReviewerNotifyIn(BaseModel):
#     """
#     Optional helper payload for explicitly notifying a reviewer/admin after
#     a contribution submission.
#     """

#     program_id: int = Field(..., gt=0)
#     contribution_id: int = Field(..., gt=0)
#     reviewer_user_id: Optional[int] = Field(None, gt=0)
#     channel: CooperativeNotificationChannel = Field(
#         default=CooperativeNotificationChannel.IN_APP
#     )
#     subject: Optional[str] = Field(None, max_length=255)
#     message: str = Field(..., min_length=3)





#schemas/cooperative_contribution_schemas.py
from __future__ import annotations

"""
schemas/cooperative_contribution_schemas.py

Pydantic schemas for Cooperative Contribution Management.

Purpose
-------
This module defines all request and response schemas required for the
Contribution Management Module. The schemas are designed to support the
complete contribution lifecycle, including:

1. employee payroll batch contribution import
2. bulk contribution creation for selected employee contributors
3. non-employee direct contribution submission
4. multipart proof upload support
5. contribution verification and rejection
6. idempotent posting into wallet and ledger
7. cached balance recomputation responses
8. payment intent initialization
9. manual payment verification and reconciliation
10. webhook/callback payment reconciliation
11. download template generation for employee contributors yet to contribute
12. automatic notification payloads related to contribution creation/status changes

Design notes
------------
- These schemas follow the updated SQLAlchemy models exactly.
- Money fields are normalized to two decimal places.
- Date ranges are validated where applicable.
- Read schemas are ORM-compatible using `from_attributes=True`.
- Multipart support is provided through helper parsing schemas that convert
  a JSON string form field into the expected business payload.
- Some response schemas include operational summaries to make API responses
  practical for frontend/admin use.
"""

import json
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional

from fastapi import Form, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.all_models import (
    CooperativeContributionPaymentStatus,
    CooperativeContributionSource,
    CooperativeNotificationChannel,
    CooperativeNotificationStatus,
    CooperativePaymentGateway,
    CooperativeVerificationStatus,
)


# ============================================================================
# SHARED HELPERS
# ============================================================================


def _normalize_money(value: Decimal | int | float | str) -> Decimal:
    """
    Normalize numeric input into a 2-decimal-place Decimal.

    Args:
        value: Any numeric-like input.

    Returns:
        Decimal quantized to 2 decimal places.
    """
    return Decimal(str(value)).quantize(Decimal("0.01"))


# ============================================================================
# SHARED / BASE SCHEMAS
# ============================================================================


class ContributionBaseSchema(BaseModel):
    """
    Shared base fields for contribution creation payloads.

    This base schema is used by several contribution input schemas to ensure
    consistent validation of common financial and date fields.
    """

    program_id: int = Field(..., gt=0, description="Cooperative program ID.")
    contributor_id: int = Field(..., gt=0, description="Contributor ID.")
    currency_id: Optional[int] = Field(
        None,
        gt=0,
        description="Optional currency ID. If omitted, a program default may be used.",
    )
    amount: Decimal = Field(
        ...,
        gt=0,
        description="Contribution amount.",
        examples=["5000.00"],
    )
    period_start: date = Field(..., description="Contribution period start date.")
    period_end: Optional[date] = Field(
        None,
        description="Optional contribution period end date.",
    )
    payment_date: Optional[date] = Field(
        None,
        description="Optional payment date.",
    )
    evidence_note: Optional[str] = Field(
        None,
        max_length=2000,
        description="Optional note, narration, or payment evidence comment.",
    )

    @field_validator("amount")
    @classmethod
    def validate_amount(cls, value: Decimal) -> Decimal:
        """
        Ensure contribution amount is positive and normalized.
        """
        if value <= 0:
            raise ValueError("Amount must be greater than zero.")
        return _normalize_money(value)

    @model_validator(mode="after")
    def validate_period_range(self) -> "ContributionBaseSchema":
        """
        Ensure the end date is not earlier than the start date.
        """
        if self.period_end and self.period_end < self.period_start:
            raise ValueError("period_end cannot be earlier than period_start.")
        return self


class ContributionActionResponse(BaseModel):
    """
    Generic response schema for contribution actions.

    This is used for operations such as:
    - create
    - verify
    - reject
    - submit
    """

    message: str = Field(..., description="Human-readable action result message.")
    contribution: "ContributionRead"
    post_result: Optional["ContributionPostResult"] = Field(
        None,
        description="Optional posting result when the contribution was posted to wallet/ledger.",
    )


class ContributionListResponse(BaseModel):
    """
    List response for contributions.
    """

    total: int = Field(..., ge=0, description="Total number of matching records.")
    items: List["ContributionRead"] = Field(
        default_factory=list,
        description="Contribution records.",
    )


# ============================================================================
# PAYROLL BATCH IMPORT SCHEMAS
# ============================================================================


class PayrollContributionLineIn(BaseModel):
    """
    One contribution line inside a payroll batch import.

    Each line maps to one intended contribution row.
    """

    contributor_id: int = Field(..., gt=0, description="Target contributor ID.")
    amount: Decimal = Field(..., gt=0, description="Contribution amount.")
    currency_id: Optional[int] = Field(None, gt=0, description="Optional currency ID.")
    period_start: date = Field(..., description="Contribution period start date.")
    period_end: Optional[date] = Field(None, description="Contribution period end date.")
    payment_date: Optional[date] = Field(
        None,
        description="Optional payroll payment date.",
    )
    evidence_note: Optional[str] = Field(
        None,
        max_length=1000,
        description="Optional note for the imported row.",
    )

    @field_validator("amount")
    @classmethod
    def normalize_amount(cls, value: Decimal) -> Decimal:
        """
        Validate and normalize the amount.
        """
        if value <= 0:
            raise ValueError("amount must be greater than zero.")
        return _normalize_money(value)

    @model_validator(mode="after")
    def validate_periods(self) -> "PayrollContributionLineIn":
        """
        Validate date ordering for the contribution period.
        """
        if self.period_end and self.period_end < self.period_start:
            raise ValueError("period_end cannot be earlier than period_start.")
        return self


class PayrollContributionBatchIn(BaseModel):
    """
    Payload for payroll batch contribution import.

    Business expectation
    --------------------
    - rows are imported as pending contributions
    - duplicates for the same contributor and period should be handled by the service
    """

    program_id: int = Field(..., gt=0, description="Cooperative program ID.")
    batch_reference: str = Field(
        ...,
        min_length=2,
        max_length=100,
        description="Payroll batch reference.",
    )
    bulk_upload_reference: str = Field(
        ...,
        min_length=2,
        max_length=100,
        description="Unique upload reference for this import session.",
    )
    lines: List[PayrollContributionLineIn] = Field(
        ...,
        min_length=1,
        description="Payroll contribution lines.",
    )

    @field_validator("batch_reference", "bulk_upload_reference")
    @classmethod
    def clean_reference(cls, value: str) -> str:
        """
        Ensure references are not blank after trimming.
        """
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Reference cannot be empty.")
        return cleaned


class PayrollContributionBatchResult(BaseModel):
    """
    Response summary for payroll batch import.
    """

    created_count: int = Field(..., ge=0)
    skipped_count: int = Field(..., ge=0)
    batch_reference: str
    bulk_upload_reference: str
    created_contribution_ids: List[int] = Field(default_factory=list)
    skipped_reasons: List[str] = Field(default_factory=list)


# ============================================================================
# BULK CONTRIBUTION FOR SELECTED EMPLOYEE CONTRIBUTORS
# ============================================================================


class SelectedEmployeeContributionLineIn(BaseModel):
    """
    One input line for bulk contribution creation for selected employee contributors.

    This is useful when finance/admin users manually choose contributors from a UI
    and create contribution rows without uploading a payroll file.
    """

    contributor_id: int = Field(..., gt=0, description="Selected contributor ID.")
    amount: Decimal = Field(..., gt=0, description="Contribution amount.")
    period_start: date = Field(..., description="Contribution period start date.")
    currency_id: Optional[int] = Field(None, gt=0, description="Optional currency ID.")
    period_end: Optional[date] = Field(None, description="Optional period end date.")
    payment_date: Optional[date] = Field(None, description="Optional payment date.")
    evidence_note: Optional[str] = Field(
        None,
        max_length=1000,
        description="Optional evidence note.",
    )
    batch_reference: Optional[str] = Field(
        None,
        max_length=100,
        description="Optional batch reference override.",
    )
    bulk_upload_reference: Optional[str] = Field(
        None,
        max_length=100,
        description="Optional upload reference override.",
    )
    status: Optional[CooperativeVerificationStatus] = Field(
        None,
        description="Optional status override. Typically defaults to PENDING.",
    )
    source: Optional[CooperativeContributionSource] = Field(
        None,
        description="Optional contribution source override.",
    )

    @field_validator("amount")
    @classmethod
    def validate_amount(cls, value: Decimal) -> Decimal:
        """
        Validate and normalize the contribution amount.
        """
        if value <= 0:
            raise ValueError("amount must be greater than zero.")
        return _normalize_money(value)

    @model_validator(mode="after")
    def validate_dates(self) -> "SelectedEmployeeContributionLineIn":
        """
        Validate contribution period range.
        """
        if self.period_end and self.period_end < self.period_start:
            raise ValueError("period_end cannot be earlier than period_start.")
        return self


class BulkSelectedEmployeeContributionIn(BaseModel):
    """
    Request payload for bulk creation of contribution rows for selected employees.
    """

    program_id: int = Field(..., gt=0, description="Cooperative program ID.")
    default_currency_id: Optional[int] = Field(
        None,
        gt=0,
        description="Default currency ID for lines that do not specify one.",
    )
    default_batch_reference: Optional[str] = Field(
        None,
        max_length=100,
        description="Default batch reference for all lines.",
    )
    default_bulk_upload_reference: Optional[str] = Field(
        None,
        max_length=100,
        description="Default bulk upload reference for all lines.",
    )
    default_status: CooperativeVerificationStatus = Field(
        default=CooperativeVerificationStatus.PENDING,
        description="Default status for created lines.",
    )
    selected_lines: List[SelectedEmployeeContributionLineIn] = Field(
        ...,
        min_length=1,
        description="Selected employee contribution lines.",
    )


class BulkSelectedEmployeeContributionResult(BaseModel):
    """
    Response summary for bulk contribution creation for selected employees.
    """

    created_count: int
    skipped_count: int
    created_contribution_ids: List[int]
    skipped_reasons: List[str]


# ============================================================================
# DIRECT CONTRIBUTION SUBMISSION SCHEMAS
# ============================================================================


class DirectContributionCreateIn(ContributionBaseSchema):
    """
    Request payload for direct contribution submission.

    Intended use
    ------------
    This is primarily used for self-service or manual non-payroll contribution
    submissions, especially for non-employee contributors.
    """

    source: CooperativeContributionSource = Field(
        default=CooperativeContributionSource.DIRECT_PAYMENT,
        description="Contribution source for direct submissions.",
    )

    @field_validator("source")
    @classmethod
    def validate_direct_source(
        cls,
        value: CooperativeContributionSource,
    ) -> CooperativeContributionSource:
        """
        Restrict direct submission to appropriate sources.
        """
        allowed_sources = {
            CooperativeContributionSource.DIRECT_PAYMENT,
            CooperativeContributionSource.BANK_TRANSFER,
            CooperativeContributionSource.PAYMENT_GATEWAY,
            CooperativeContributionSource.ADJUSTMENT,
        }
        if value not in allowed_sources:
            raise ValueError("Invalid source for direct contribution submission.")
        return value


class DirectContributionMultipartForm(BaseModel):
    """
    Multipart helper schema for direct contribution submission with proof upload.

    Expected multipart field:
        payload_json -> JSON string matching DirectContributionCreateIn
    """

    payload_json: str

    @classmethod
    def as_form(cls, payload_json: str = Form(...)) -> "DirectContributionMultipartForm":
        """
        FastAPI form parser helper for multipart requests.
        """
        return cls(payload_json=payload_json)

    def parse_payload(self) -> DirectContributionCreateIn:
        """
        Deserialize the JSON string into the actual direct contribution payload.

        Raises:
            HTTPException: When JSON is invalid or schema validation fails.
        """
        try:
            data = json.loads(self.payload_json)
        except json.JSONDecodeError as exc:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid payload_json: {exc}",
            ) from exc

        try:
            return DirectContributionCreateIn(**data)
        except Exception as exc:
            raise HTTPException(
                status_code=422,
                detail=str(exc),
            ) from exc


# ============================================================================
# VERIFY / REJECT / POST SCHEMAS
# ============================================================================


class ContributionVerifyIn(BaseModel):
    """
    Request payload for verifying a pending contribution.
    """

    note: Optional[str] = Field(
        None,
        max_length=2000,
        description="Optional verifier note.",
    )
    create_payment_verification_record: bool = Field(
        default=True,
        description="Whether to create a CooperativePaymentVerification row.",
    )
    payment_reference: Optional[str] = Field(
        None,
        max_length=150,
        description="Optional payment reference associated with the verification.",
    )
    payment_channel: Optional[str] = Field(
        None,
        max_length=100,
        description="Optional payment channel description.",
    )
    gateway_name: Optional[str] = Field(
        None,
        max_length=100,
        description="Optional payment gateway name.",
    )
    gateway_event_id: Optional[str] = Field(
        None,
        max_length=150,
        description="Optional payment gateway event identifier.",
    )


class ContributionRejectIn(BaseModel):
    """
    Request payload for rejecting a contribution.
    """

    rejection_reason: str = Field(
        ...,
        min_length=3,
        max_length=2000,
        description="Reason for rejecting the contribution.",
    )


class ContributionPostResult(BaseModel):
    """
    Result payload for successful financial posting of a verified contribution.

    This captures the side effects of idempotent posting into:
    - CooperativeWalletTransaction
    - CooperativeMemberLedgerEntry
    - contributor cached balance updates
    """

    contribution_id: int
    wallet_transaction_id: int
    ledger_entry_id: int
    contribution_balance_cached: Decimal
    wallet_balance_cached: Decimal

    @field_validator("contribution_balance_cached", "wallet_balance_cached")
    @classmethod
    def normalize_balances(cls, value: Decimal) -> Decimal:
        """
        Normalize cached balance values.
        """
        return _normalize_money(value)


# ============================================================================
# PAYMENT INTENT / RECONCILIATION SCHEMAS
# ============================================================================


class ContributionPaymentIntentIn(BaseModel):
    """
    Request payload for initializing a contribution payment intent.

    Important
    ---------
    This creates a payment attempt record, not a verified contribution row.
    """

    program_id: int = Field(..., gt=0)
    contributor_id: int = Field(..., gt=0)
    gateway: CooperativePaymentGateway = Field(
        default=CooperativePaymentGateway.PAYSTACK,
        description="Payment gateway to initialize.",
    )
    currency_id: Optional[int] = Field(None, gt=0)
    amount: Decimal = Field(..., gt=0)
    period_start: date
    period_end: Optional[date] = None
    payment_date: Optional[date] = None
    payer_email: Optional[str] = Field(None, max_length=255)
    payer_phone: Optional[str] = Field(None, max_length=50)
    evidence_note: Optional[str] = Field(None, max_length=2000)
    source: CooperativeContributionSource = Field(
        default=CooperativeContributionSource.PAYMENT_GATEWAY
    )

    @field_validator("amount")
    @classmethod
    def validate_amount(cls, value: Decimal) -> Decimal:
        """
        Validate and normalize payment amount.
        """
        if value <= 0:
            raise ValueError("amount must be greater than zero.")
        return _normalize_money(value)

    @model_validator(mode="after")
    def validate_periods(self) -> "ContributionPaymentIntentIn":
        """
        Ensure valid date range.
        """
        if self.period_end and self.period_end < self.period_start:
            raise ValueError("period_end cannot be earlier than period_start.")
        return self


class ContributionPaymentIntentOut(BaseModel):
    """
    Response payload for initialized payment intent.
    """

    id: int
    reference: str
    gateway: CooperativePaymentGateway
    status: CooperativeContributionPaymentStatus
    amount: Decimal
    authorization_url: Optional[str] = None
    access_code: Optional[str] = None

    @field_validator("amount")
    @classmethod
    def normalize_amount(cls, value: Decimal) -> Decimal:
        """
        Normalize response amount.
        """
        return _normalize_money(value)


class ContributionPaymentManualVerifyIn(BaseModel):
    """
    Request payload for manual payment verification/reconciliation.
    """

    payment_reference: str = Field(..., min_length=2, max_length=120)
    gateway_status: str = Field(..., min_length=2, max_length=80)
    amount_paid: Decimal = Field(..., gt=0)
    gateway_amount_paid_subunit: Optional[int] = Field(None, ge=0)
    payment_date: Optional[date] = None
    note: Optional[str] = Field(None, max_length=2000)
    create_real_contribution: bool = Field(
        default=True,
        description="Whether a successful payment should be fulfilled into a real contribution.",
    )

    @field_validator("amount_paid")
    @classmethod
    def validate_amount_paid(cls, value: Decimal) -> Decimal:
        """
        Validate and normalize the paid amount.
        """
        if value <= 0:
            raise ValueError("amount_paid must be greater than zero.")
        return _normalize_money(value)


class ContributionPaymentWebhookIn(BaseModel):
    """
    Generic webhook/callback reconciliation payload.

    This is intentionally flexible so it can support gateway webhook handling
    before deeper provider-specific normalization.
    """

    reference: str = Field(..., min_length=2, max_length=120)
    gateway_status: str = Field(..., min_length=2, max_length=80)
    amount_paid: Optional[Decimal] = Field(None, gt=0)
    gateway_amount_paid_subunit: Optional[int] = Field(None, ge=0)
    payment_date: Optional[date] = None
    raw_payload: Optional[Dict[str, Any]] = None

    @field_validator("amount_paid")
    @classmethod
    def normalize_optional_amount(cls, value: Optional[Decimal]) -> Optional[Decimal]:
        """
        Normalize amount when provided.
        """
        if value is None:
            return None
        return _normalize_money(value)


# ============================================================================
# DOWNLOAD TEMPLATE / EXPORT SCHEMAS
# ============================================================================


class EmployeeYetToContributeTemplateRequest(BaseModel):
    """
    Request payload for generating the employee contribution template.

    This template is intended for finance/admin users to download and use for
    bulk contribution preparation or upload.
    """

    program_id: int = Field(..., gt=0, description="Cooperative program ID.")
    period_start: date = Field(..., description="Target contribution period start date.")
    include_default_amount: bool = Field(
        True,
        description="Whether to include suggested default contribution amounts.",
    )
    contributor_ids: Optional[List[int]] = Field(
        None,
        description="Optional contributor subset filter.",
    )
    include_inactive_users: bool = Field(
        False,
        description="Whether contributors with inactive linked users should be included.",
    )

    @field_validator("contributor_ids")
    @classmethod
    def validate_contributor_ids(
        cls,
        value: Optional[List[int]],
    ) -> Optional[List[int]]:
        """
        Ensure all provided contributor IDs are positive.
        """
        if value is None:
            return value
        for item in value:
            if item <= 0:
                raise ValueError("All contributor_ids must be greater than zero.")
        return value


class EmployeeYetToContributeTemplateRow(BaseModel):
    """
    One export/template row for an employee contributor who has not yet contributed.
    """

    contributor_id: int
    membership_no: str
    member_type: str
    member_status: str
    membership_class: str
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    other_names: Optional[str] = None
    full_name: Optional[str] = None
    email: Optional[str] = None
    phone_number: Optional[str] = None
    organization_staff_code: Optional[str] = None
    former_staff_code: Optional[str] = None
    former_department: Optional[str] = None
    former_designation: Optional[str] = None
    joined_on: Optional[date] = None
    monthly_contribution_amount: Optional[Decimal] = None
    suggested_amount: Optional[Decimal] = None
    period_start: date
    period_end: Optional[date] = None
    payment_date: Optional[date] = None
    batch_reference: Optional[str] = None
    bulk_upload_reference: Optional[str] = None
    evidence_note: Optional[str] = None

    @field_validator("monthly_contribution_amount", "suggested_amount")
    @classmethod
    def normalize_optional_money(
        cls,
        value: Optional[Decimal],
    ) -> Optional[Decimal]:
        """
        Normalize money fields where present.
        """
        if value is None:
            return None
        return _normalize_money(value)


class EmployeeYetToContributeTemplateResponse(BaseModel):
    """
    Response payload for template preview/list endpoints.
    """

    total: int
    items: List[EmployeeYetToContributeTemplateRow]


# ============================================================================
# CONTRIBUTION READ / RESPONSE SCHEMAS
# ============================================================================


class ContributionRead(BaseModel):
    """
    Full contribution read schema compatible with ORM objects.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    is_active: bool
    date_created: datetime
    date_updated: Optional[datetime] = None
    date_deleted: Optional[datetime] = None

    program_id: int
    contributor_id: int
    source: CooperativeContributionSource
    status: CooperativeVerificationStatus
    currency_id: Optional[int] = None
    amount: Decimal
    period_start: date
    period_end: Optional[date] = None
    payment_date: Optional[date] = None
    evidence_s3_key: Optional[str] = None
    evidence_note: Optional[str] = None
    batch_reference: Optional[str] = None
    bulk_upload_reference: Optional[str] = None
    created_by_user_id: Optional[int] = None
    verified_by_user_id: Optional[int] = None
    verified_at: Optional[datetime] = None

    @field_validator("amount")
    @classmethod
    def normalize_amount(cls, value: Decimal) -> Decimal:
        """
        Normalize the contribution amount.
        """
        return _normalize_money(value)


class ContributionMinimalRead(BaseModel):
    """
    Lightweight contribution read schema for embedded or summary use.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    contributor_id: int
    amount: Decimal
    status: CooperativeVerificationStatus
    source: CooperativeContributionSource
    period_start: date
    payment_date: Optional[date] = None

    @field_validator("amount")
    @classmethod
    def normalize_amount(cls, value: Decimal) -> Decimal:
        """
        Normalize contribution amount.
        """
        return _normalize_money(value)


# ============================================================================
# PAYMENT READ / RESPONSE SCHEMAS
# ============================================================================


class ContributionPaymentRead(BaseModel):
    """
    Full contribution payment record read schema.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    is_active: bool
    date_created: datetime
    date_updated: Optional[datetime] = None
    date_deleted: Optional[datetime] = None

    program_id: int
    contributor_id: int
    contribution_id: Optional[int] = None
    gateway: CooperativePaymentGateway
    reference: str
    access_code: Optional[str] = None
    authorization_url: Optional[str] = None
    gateway_customer_code: Optional[str] = None
    source: CooperativeContributionSource
    status: CooperativeContributionPaymentStatus
    currency_id: Optional[int] = None
    amount: Decimal
    amount_paid: Optional[Decimal] = None
    gateway_amount_paid_subunit: Optional[int] = None
    period_start: date
    period_end: Optional[date] = None
    payment_date: Optional[date] = None
    evidence_note: Optional[str] = None
    payer_email: Optional[str] = None
    payer_phone: Optional[str] = None
    gateway_status: Optional[str] = None
    paid_at: Optional[datetime] = None
    initialized_at: Optional[datetime] = None
    verification_attempted_at: Optional[datetime] = None
    verified_at: Optional[datetime] = None
    webhook_received_at: Optional[datetime] = None
    callback_received_at: Optional[datetime] = None
    gateway_response_json: Optional[Dict[str, Any]] = None
    initialization_payload_json: Optional[Dict[str, Any]] = None
    metadata_json: Optional[Dict[str, Any]] = None
    failure_reason: Optional[str] = None
    created_by_user_id: Optional[int] = None
    fulfilled_by_user_id: Optional[int] = None

    @field_validator("amount", "amount_paid")
    @classmethod
    def normalize_money_fields(
        cls,
        value: Optional[Decimal],
    ) -> Optional[Decimal]:
        """
        Normalize payment money fields.
        """
        if value is None:
            return None
        return _normalize_money(value)


class ContributionPaymentActionResponse(BaseModel):
    """
    Generic response for payment-related contribution actions.
    """

    message: str
    payment: ContributionPaymentRead
    fulfilled_contribution: Optional[ContributionRead] = None


# ============================================================================
# PAYMENT VERIFICATION READ SCHEMAS
# ============================================================================


class PaymentVerificationRead(BaseModel):
    """
    Read schema for CooperativePaymentVerification.

    This is useful for admin/audit or internal verification tracking responses.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    is_active: bool
    date_created: datetime
    date_updated: Optional[datetime] = None
    date_deleted: Optional[datetime] = None

    program_id: int
    purpose: str
    verification_status: CooperativeVerificationStatus
    contributor_id: Optional[int] = None
    amount: Decimal
    currency_id: Optional[int] = None
    payment_reference: Optional[str] = None
    payment_channel: Optional[str] = None
    gateway_name: Optional[str] = None
    gateway_event_id: Optional[str] = None
    evidence_url: Optional[str] = None
    note: Optional[str] = None
    contribution_id: Optional[int] = None
    loan_repayment_id: Optional[int] = None
    verified_by_user_id: Optional[int] = None
    verified_at: Optional[datetime] = None
    rejection_reason: Optional[str] = None

    @field_validator("amount")
    @classmethod
    def normalize_amount(cls, value: Decimal) -> Decimal:
        """
        Normalize verification amount.
        """
        return _normalize_money(value)


# ============================================================================
# WALLET / LEDGER POSTING READ SCHEMAS
# ============================================================================


class WalletTransactionRead(BaseModel):
    """
    Read schema for the wallet transaction side-effect of contribution posting.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    program_id: int
    contributor_id: int
    tx_type: str
    direction: str
    amount: Decimal
    currency_id: Optional[int] = None
    reference_table: Optional[str] = None
    reference_id: Optional[int] = None
    narration: Optional[str] = None
    balance_before: Optional[Decimal] = None
    balance_after: Optional[Decimal] = None
    created_by_user_id: Optional[int] = None

    @field_validator("amount", "balance_before", "balance_after")
    @classmethod
    def normalize_money_fields(
        cls,
        value: Optional[Decimal],
    ) -> Optional[Decimal]:
        """
        Normalize wallet monetary fields.
        """
        if value is None:
            return None
        return _normalize_money(value)


class MemberLedgerEntryRead(BaseModel):
    """
    Read schema for the member ledger side-effect of contribution posting.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    program_id: int
    contributor_id: int
    entry_date: date
    tx_type: str
    direction: str
    amount: Decimal
    balance_before: Optional[Decimal] = None
    balance_after: Optional[Decimal] = None
    reference_table: Optional[str] = None
    reference_id: Optional[int] = None
    reference_no: Optional[str] = None
    narration: Optional[str] = None
    created_by_user_id: Optional[int] = None

    @field_validator("amount", "balance_before", "balance_after")
    @classmethod
    def normalize_money_fields(
        cls,
        value: Optional[Decimal],
    ) -> Optional[Decimal]:
        """
        Normalize ledger monetary fields.
        """
        if value is None:
            return None
        return _normalize_money(value)


class CachedBalanceRecomputeResponse(BaseModel):
    """
    Response schema for contributor cached balance recomputation.
    """

    contributor_id: int
    contribution_balance_cached: Decimal
    wallet_balance_cached: Decimal
    outstanding_loan_balance_cached: Optional[Decimal] = None

    @field_validator(
        "contribution_balance_cached",
        "wallet_balance_cached",
        "outstanding_loan_balance_cached",
    )
    @classmethod
    def normalize_money_fields(
        cls,
        value: Optional[Decimal],
    ) -> Optional[Decimal]:
        """
        Normalize cached balance fields.
        """
        if value is None:
            return None
        return _normalize_money(value)


# ============================================================================
# NOTIFICATION SCHEMAS
# ============================================================================


class ContributionNotificationRead(BaseModel):
    """
    Read schema for a contribution-related CooperativeNotification record.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    program_id: int
    contributor_id: Optional[int] = None
    user_id: Optional[int] = None
    channel: CooperativeNotificationChannel
    status: CooperativeNotificationStatus
    subject: Optional[str] = None
    message: str
    reference_table: Optional[str] = None
    reference_id: Optional[int] = None
    scheduled_at: Optional[datetime] = None
    sent_at: Optional[datetime] = None
    read_at: Optional[datetime] = None
    error_message: Optional[str] = None


class ContributionReviewerNotifyIn(BaseModel):
    """
    Explicit payload for creating a reviewer/admin notification.

    This can be used when a contribution submission needs to notify a finance
    reviewer or admin through in-app/email/SMS channels.
    """

    program_id: int = Field(..., gt=0)
    contribution_id: int = Field(..., gt=0)
    reviewer_user_id: Optional[int] = Field(None, gt=0)
    channel: CooperativeNotificationChannel = Field(
        default=CooperativeNotificationChannel.IN_APP
    )
    subject: Optional[str] = Field(None, max_length=255)
    message: str = Field(..., min_length=3)


class ContributionNotificationActionResponse(BaseModel):
    """
    Response schema for contribution notification actions.
    """

    message: str
    notification: ContributionNotificationRead


# ============================================================================
# MULTIPART / BULK FILE-STYLE HELPER SCHEMAS
# ============================================================================


class PayrollContributionBatchMultipartForm(BaseModel):
    """
    Optional multipart helper for payroll batch import when the frontend sends
    JSON as a form field alongside file metadata or other multipart fields.

    Expected multipart field:
        payload_json -> JSON string matching PayrollContributionBatchIn
    """

    payload_json: str

    @classmethod
    def as_form(cls, payload_json: str = Form(...)) -> "PayrollContributionBatchMultipartForm":
        """
        FastAPI multipart helper parser.
        """
        return cls(payload_json=payload_json)

    def parse_payload(self) -> PayrollContributionBatchIn:
        """
        Deserialize the form JSON string into PayrollContributionBatchIn.
        """
        try:
            data = json.loads(self.payload_json)
        except json.JSONDecodeError as exc:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid payload_json: {exc}",
            ) from exc

        try:
            return PayrollContributionBatchIn(**data)
        except Exception as exc:
            raise HTTPException(
                status_code=422,
                detail=str(exc),
            ) from exc


class BulkSelectedEmployeeContributionMultipartForm(BaseModel):
    """
    Optional multipart helper for bulk selected-employee contribution creation.

    Expected multipart field:
        payload_json -> JSON string matching BulkSelectedEmployeeContributionIn
    """

    payload_json: str

    @classmethod
    def as_form(
        cls,
        payload_json: str = Form(...),
    ) -> "BulkSelectedEmployeeContributionMultipartForm":
        """
        FastAPI multipart helper parser.
        """
        return cls(payload_json=payload_json)

    def parse_payload(self) -> BulkSelectedEmployeeContributionIn:
        """
        Deserialize the form JSON string into BulkSelectedEmployeeContributionIn.
        """
        try:
            data = json.loads(self.payload_json)
        except json.JSONDecodeError as exc:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid payload_json: {exc}",
            ) from exc

        try:
            return BulkSelectedEmployeeContributionIn(**data)
        except Exception as exc:
            raise HTTPException(
                status_code=422,
                detail=str(exc),
            ) from exc


# ============================================================================
# FORWARD REF REBUILD
# ============================================================================

ContributionActionResponse.model_rebuild()
ContributionListResponse.model_rebuild()
ContributionPaymentActionResponse.model_rebuild()
ContributionNotificationActionResponse.model_rebuild()

