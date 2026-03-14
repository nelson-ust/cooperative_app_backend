#schemas/cooperative_expense_schemas.py
from __future__ import annotations

"""
schemas/cooperative_expense_schemas.py

Pydantic schemas for the Cooperative Expense Management Module.

Purpose
-------
This module defines request and response schemas for cooperative expense
management workflows.

Covered model
-------------
- CooperativeExpense

Covered capabilities
--------------------
- expense creation
- receipt upload
- request/workflow linkage
- approval and rejection handling
- posting into wallet where appropriate
- tracking posted_wallet_tx_id
- expense lifecycle transitions
- finance reporting support

Design notes
------------
- ORM read schemas use `from_attributes=True`.
- Multipart helper schemas are included for receipt upload endpoints where
  the frontend sends `payload_json` as a form field.
- Request/workflow linkage is represented through `request_id`.
- Approval/rejection/posting actions are represented as explicit payloads.
- Reporting/filter schemas are included to support finance list/report screens.
"""

import json
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional

from fastapi import Form, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.all_models import (
    CooperativeExpenseSource,
    CooperativeExpenseStatus,
)


# ============================================================================
# SHARED HELPERS
# ============================================================================


def _clean_optional_string(value: Optional[str]) -> Optional[str]:
    """
    Normalize optional strings.

    Args:
        value: Optional input string.

    Returns:
        Stripped string or None.
    """
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def _normalize_decimal(value: Decimal) -> Decimal:
    """
    Normalize decimal values to two decimal-friendly semantics.

    Args:
        value: Decimal input.

    Returns:
        Decimal unchanged except for simple validation.
    """
    return value


# ============================================================================
# BASE SCHEMAS
# ============================================================================


class CooperativeExpenseBase(BaseModel):
    """
    Shared base payload for expense creation-like inputs.
    """

    program_id: int = Field(..., gt=0, description="Cooperative program ID.")
    expense_source: CooperativeExpenseSource = Field(
        default=CooperativeExpenseSource.DIRECT,
        description="Source/origin of the expense.",
    )
    category_id: Optional[int] = Field(
        None,
        gt=0,
        description="Optional expense category ID.",
    )
    amount: Decimal = Field(..., gt=0, description="Expense amount.")
    currency_id: Optional[int] = Field(
        None,
        gt=0,
        description="Optional currency ID.",
    )
    expense_date: date = Field(..., description="Expense date.")
    vendor_name: Optional[str] = Field(
        None,
        max_length=255,
        description="Optional vendor/supplier name.",
    )
    description: Optional[str] = Field(
        None,
        max_length=5000,
        description="Optional expense description.",
    )

    @field_validator("amount")
    @classmethod
    def validate_amount(cls, value: Decimal) -> Decimal:
        """
        Validate expense amount.

        Args:
            value: Decimal amount.

        Returns:
            Validated amount.

        Raises:
            ValueError: If amount is not positive.
        """
        value = _normalize_decimal(value)
        if value <= 0:
            raise ValueError("Expense amount must be greater than zero.")
        return value

    @field_validator("vendor_name", "description")
    @classmethod
    def clean_text(cls, value: Optional[str]) -> Optional[str]:
        """
        Normalize optional text fields.

        Args:
            value: Raw optional string.

        Returns:
            Cleaned string or None.
        """
        return _clean_optional_string(value)


# ============================================================================
# CREATE / UPDATE INPUTS
# ============================================================================


class CooperativeExpenseCreateIn(CooperativeExpenseBase):
    """
    Payload for creating an expense.

    Supports:
    - plain direct expense creation
    - optional request/workflow linkage
    - optional receipt document URL when the file is already uploaded
    """

    request_id: Optional[int] = Field(
        None,
        gt=0,
        description="Optional linked request/workflow request ID.",
    )
    receipt_document_url: Optional[str] = Field(
        None,
        max_length=5000,
        description="Optional stored receipt file URL/reference.",
    )

    @field_validator("receipt_document_url")
    @classmethod
    def clean_receipt_url(cls, value: Optional[str]) -> Optional[str]:
        """
        Normalize optional receipt reference.

        Args:
            value: Receipt URL/reference.

        Returns:
            Cleaned receipt reference or None.
        """
        return _clean_optional_string(value)


class CooperativeExpenseMultipartCreateForm(BaseModel):
    """
    Multipart helper for expense creation with receipt upload.

    Expected form field
    -------------------
    - payload_json: JSON string matching `CooperativeExpenseCreateIn`

    The actual file is expected separately in the route layer.
    """

    payload_json: str

    @classmethod
    def as_form(
        cls,
        payload_json: str = Form(...),
    ) -> "CooperativeExpenseMultipartCreateForm":
        """
        FastAPI form parser helper.

        Args:
            payload_json: JSON payload string from multipart form.

        Returns:
            Helper instance.
        """
        return cls(payload_json=payload_json)

    def parse_payload(self) -> "CooperativeExpenseCreateIn":
        """
        Parse payload_json into a validated create payload.

        Returns:
            Parsed create payload.

        Raises:
            HTTPException: If JSON is invalid or validation fails.
        """
        try:
            data = json.loads(self.payload_json)
        except json.JSONDecodeError as exc:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid payload_json: {exc}",
            ) from exc

        try:
            return CooperativeExpenseCreateIn(**data)
        except Exception as exc:
            raise HTTPException(
                status_code=422,
                detail=str(exc),
            ) from exc


class CooperativeExpenseUpdateIn(BaseModel):
    """
    Payload for updating mutable expense fields before final approval/posting.

    Notes
    -----
    - Intended for draft/submitted/pre-posted adjustment use cases.
    - At least one field should be supplied.
    """

    category_id: Optional[int] = Field(None, gt=0)
    amount: Optional[Decimal] = Field(None, gt=0)
    currency_id: Optional[int] = Field(None, gt=0)
    expense_date: Optional[date] = None
    vendor_name: Optional[str] = Field(None, max_length=255)
    description: Optional[str] = Field(None, max_length=5000)
    receipt_document_url: Optional[str] = Field(None, max_length=5000)
    is_active: Optional[bool] = None

    @field_validator("amount")
    @classmethod
    def validate_amount(cls, value: Optional[Decimal]) -> Optional[Decimal]:
        """
        Validate updated amount.

        Args:
            value: Optional amount.

        Returns:
            Validated amount or None.
        """
        if value is None:
            return None
        value = _normalize_decimal(value)
        if value <= 0:
            raise ValueError("Expense amount must be greater than zero.")
        return value

    @field_validator("vendor_name", "description", "receipt_document_url")
    @classmethod
    def clean_text(cls, value: Optional[str]) -> Optional[str]:
        """
        Normalize optional text fields.

        Args:
            value: Raw input.

        Returns:
            Cleaned string or None.
        """
        return _clean_optional_string(value)

    @model_validator(mode="after")
    def ensure_at_least_one_field(self) -> "CooperativeExpenseUpdateIn":
        """
        Ensure at least one field is provided for update.

        Returns:
            Self.

        Raises:
            ValueError: If no update field was supplied.
        """
        if (
            self.category_id is None
            and self.amount is None
            and self.currency_id is None
            and self.expense_date is None
            and self.vendor_name is None
            and self.description is None
            and self.receipt_document_url is None
            and self.is_active is None
        ):
            raise ValueError("At least one field must be provided for update.")
        return self


# ============================================================================
# ACTION INPUTS
# ============================================================================


class CooperativeExpenseApproveIn(BaseModel):
    """
    Payload for approving an expense.

    Approval typically moves the expense into APPROVED state and may prepare it
    for later posting.
    """

    note: Optional[str] = Field(
        None,
        max_length=5000,
        description="Optional approval note.",
    )

    @field_validator("note")
    @classmethod
    def clean_note(cls, value: Optional[str]) -> Optional[str]:
        """
        Normalize approval note.

        Args:
            value: Optional note.

        Returns:
            Cleaned note or None.
        """
        return _clean_optional_string(value)


class CooperativeExpenseRejectIn(BaseModel):
    """
    Payload for rejecting an expense.
    """

    reason: str = Field(
        ...,
        min_length=3,
        max_length=5000,
        description="Reason for rejection.",
    )

    @field_validator("reason")
    @classmethod
    def clean_reason(cls, value: str) -> str:
        """
        Normalize rejection reason.

        Args:
            value: Rejection reason.

        Returns:
            Cleaned rejection reason.
        """
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Rejection reason cannot be empty.")
        return cleaned


class CooperativeExpensePostIn(BaseModel):
    """
    Payload for posting an approved expense into wallet where appropriate.

    Notes
    -----
    - Posting is expected to create and link `posted_wallet_tx_id`.
    - `payout_reference` or external finance reference can be captured here
      through `note` until a dedicated field is introduced if needed.
    """

    note: Optional[str] = Field(
        None,
        max_length=5000,
        description="Optional posting note/reference.",
    )

    @field_validator("note")
    @classmethod
    def clean_note(cls, value: Optional[str]) -> Optional[str]:
        """
        Normalize posting note.

        Args:
            value: Optional note.

        Returns:
            Cleaned note or None.
        """
        return _clean_optional_string(value)


class CooperativeExpenseStatusTransitionIn(BaseModel):
    """
    Generic lifecycle transition payload.

    Intended for workflow/service internals or admin operations that explicitly
    move an expense from one status to another.
    """

    to_status: CooperativeExpenseStatus
    note: Optional[str] = Field(None, max_length=5000)

    @field_validator("note")
    @classmethod
    def clean_note(cls, value: Optional[str]) -> Optional[str]:
        """
        Normalize transition note.

        Args:
            value: Optional note.

        Returns:
            Cleaned note or None.
        """
        return _clean_optional_string(value)


# ============================================================================
# READ SCHEMAS
# ============================================================================


class CooperativeExpenseRead(BaseModel):
    """
    ORM-compatible read schema for CooperativeExpense.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    is_active: bool
    date_created: datetime
    date_updated: Optional[datetime] = None
    date_deleted: Optional[datetime] = None

    program_id: int
    request_id: Optional[int] = None
    expense_source: CooperativeExpenseSource
    category_id: Optional[int] = None
    status: CooperativeExpenseStatus
    amount: Decimal
    currency_id: Optional[int] = None
    expense_date: date
    vendor_name: Optional[str] = None
    description: Optional[str] = None
    receipt_document_url: Optional[str] = None
    posted_wallet_tx_id: Optional[int] = None
    created_by_user_id: Optional[int] = None
    posted_by_user_id: Optional[int] = None
    posted_at: Optional[datetime] = None


class CooperativeExpenseSummaryRead(BaseModel):
    """
    Lightweight expense read model for list/report screens.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    program_id: int
    category_id: Optional[int] = None
    status: CooperativeExpenseStatus
    amount: Decimal
    currency_id: Optional[int] = None
    expense_date: date
    vendor_name: Optional[str] = None
    posted_wallet_tx_id: Optional[int] = None


class CooperativeExpenseActionResponse(BaseModel):
    """
    Generic action response for create/update/approve/reject/post actions.
    """

    message: str
    expense: CooperativeExpenseRead


class CooperativeExpenseListResponse(BaseModel):
    """
    Paginated expense list response.
    """

    total: int = Field(..., ge=0)
    items: List[CooperativeExpenseRead] = Field(default_factory=list)


class CooperativeExpenseSummaryListResponse(BaseModel):
    """
    Lightweight paginated expense list response for reporting screens.
    """

    total: int = Field(..., ge=0)
    items: List[CooperativeExpenseSummaryRead] = Field(default_factory=list)


# ============================================================================
# RECEIPT ATTACHMENT SCHEMAS
# ============================================================================


class CooperativeExpenseReceiptAttachIn(BaseModel):
    """
    Payload for attaching a receipt to an existing expense.

    This is useful after separate file upload/storage.
    """

    receipt_document_url: str = Field(..., min_length=3, max_length=5000)

    @field_validator("receipt_document_url")
    @classmethod
    def clean_receipt_url(cls, value: str) -> str:
        """
        Normalize receipt reference.

        Args:
            value: Raw receipt URL/reference.

        Returns:
            Cleaned receipt reference.
        """
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("receipt_document_url cannot be empty.")
        return cleaned


class CooperativeExpenseReceiptMultipartForm(BaseModel):
    """
    Multipart helper for receipt attachment to an existing expense.

    Expected form field
    -------------------
    - payload_json: JSON string matching `CooperativeExpenseReceiptAttachIn`
    """

    payload_json: str

    @classmethod
    def as_form(
        cls,
        payload_json: str = Form(...),
    ) -> "CooperativeExpenseReceiptMultipartForm":
        """
        FastAPI form parser helper.

        Args:
            payload_json: Multipart JSON field.

        Returns:
            Helper instance.
        """
        return cls(payload_json=payload_json)

    def parse_payload(self) -> "CooperativeExpenseReceiptAttachIn":
        """
        Parse payload_json into validated receipt attachment payload.

        Returns:
            Parsed attachment payload.

        Raises:
            HTTPException: On invalid JSON or validation error.
        """
        try:
            data = json.loads(self.payload_json)
        except json.JSONDecodeError as exc:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid payload_json: {exc}",
            ) from exc

        try:
            return CooperativeExpenseReceiptAttachIn(**data)
        except Exception as exc:
            raise HTTPException(
                status_code=422,
                detail=str(exc),
            ) from exc


# ============================================================================
# LIFECYCLE / REPORTING SUPPORT
# ============================================================================


class CooperativeExpenseLifecycleEntryRead(BaseModel):
    """
    Lightweight lifecycle entry representation for UI timelines.

    This schema is useful when the service later maps action-log-like transitions
    or derives lifecycle events from status/posting timestamps.
    """

    event: str
    status: CooperativeExpenseStatus
    occurred_at: Optional[datetime] = None
    note: Optional[str] = None
    actor_user_id: Optional[int] = None


class CooperativeExpenseDetailResponse(BaseModel):
    """
    Rich expense detail response.

    Supports:
    - single expense fetch
    - lifecycle/timeline display
    - reporting-oriented detail pages
    """

    expense: CooperativeExpenseRead
    lifecycle: List[CooperativeExpenseLifecycleEntryRead] = Field(default_factory=list)


class CooperativeExpenseReportFilterIn(BaseModel):
    """
    Structured finance/reporting filter schema.

    Supports finance reporting screens and export endpoints.
    """

    program_id: int = Field(..., gt=0)
    category_id: Optional[int] = Field(None, gt=0)
    status: Optional[CooperativeExpenseStatus] = None
    expense_source: Optional[CooperativeExpenseSource] = None
    currency_id: Optional[int] = Field(None, gt=0)
    request_id: Optional[int] = Field(None, gt=0)
    posted_only: Optional[bool] = Field(
        None,
        description="If true, only posted expenses; if false, only unposted; if null, all.",
    )
    date_from: Optional[date] = None
    date_to: Optional[date] = None
    search: Optional[str] = Field(
        None,
        max_length=255,
        description="Optional vendor/description search term.",
    )
    skip: int = Field(default=0, ge=0)
    limit: int = Field(default=100, ge=1, le=500)

    @field_validator("search")
    @classmethod
    def clean_search(cls, value: Optional[str]) -> Optional[str]:
        """
        Normalize search string.

        Args:
            value: Optional search string.

        Returns:
            Cleaned search or None.
        """
        return _clean_optional_string(value)

    @model_validator(mode="after")
    def validate_date_range(self) -> "CooperativeExpenseReportFilterIn":
        """
        Validate report date range.

        Returns:
            Self.

        Raises:
            ValueError: If date_from > date_to.
        """
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError("date_from cannot be later than date_to.")
        return self


class CooperativeExpenseReportTotalsRead(BaseModel):
    """
    Aggregate totals for finance reporting.
    """

    total_count: int = 0
    total_amount: Decimal = Decimal("0")
    posted_count: int = 0
    posted_amount: Decimal = Decimal("0")
    approved_count: int = 0
    approved_amount: Decimal = Decimal("0")
    rejected_count: int = 0
    rejected_amount: Decimal = Decimal("0")


class CooperativeExpenseReportResponse(BaseModel):
    """
    Finance reporting response for expenses.
    """

    filters: CooperativeExpenseReportFilterIn
    totals: CooperativeExpenseReportTotalsRead
    items: List[CooperativeExpenseSummaryRead] = Field(default_factory=list)


'''
Help me implement the services/cooperative_expense_service.py


Help me implement the routes/cooperative_expense_routes.py
'''