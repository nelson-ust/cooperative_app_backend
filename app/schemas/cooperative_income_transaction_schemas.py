# schemas/cooperative_income_transaction_schemas.py
from __future__ import annotations

"""
schemas/cooperative_income_transaction_schemas.py

Pydantic schemas for the Cooperative Income Transaction Module.

Purpose
-------
This module defines request and response schemas for cooperative income
transactions. The module supports the following use cases:

1. Record income transactions.
2. Optionally verify or reject income transactions.
3. Link income transactions to contributions or loans where relevant.
4. List and filter income transactions by:
   - date range
   - source/type
   - program
   - currency
   - verification status
5. Return summary/reporting payloads for dashboard and finance views.

Design notes
------------
The underlying SQLAlchemy model stores:
- program_id
- source_type
- amount
- currency_id
- transaction_date
- reference
- description
- verification_status
- verified_by_user_id
- verified_at
- created_by_user_id
- contribution_id
- loan_id

The service layer owns workflow orchestration and authorization checks.
This schema layer focuses on:
- request validation
- response shaping
- minor normalization rules
"""

from datetime import date, datetime
from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.all_models import (
    CooperativeIncomeSourceType,
    CooperativeVerificationStatus,
)


# ============================================================================
# HELPERS
# ============================================================================


def _clean_optional_text(value: Optional[str]) -> Optional[str]:
    """
    Normalize optional text fields.

    Args:
        value: Optional raw string.

    Returns:
        Trimmed string or None.
    """
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


# ============================================================================
# BASE / COMMON SCHEMAS
# ============================================================================


class CooperativeIncomeTransactionBase(BaseModel):
    """
    Shared normalized fields for income transaction payloads.
    """

    program_id: int = Field(..., gt=0, description="Cooperative program ID.")
    source_type: CooperativeIncomeSourceType = Field(
        ...,
        description="Income source/type classification.",
    )
    amount: Decimal = Field(
        ...,
        gt=0,
        max_digits=18,
        decimal_places=2,
        description="Income amount.",
    )
    currency_id: Optional[int] = Field(
        None,
        gt=0,
        description="Optional currency ID.",
    )
    transaction_date: date = Field(
        ...,
        description="Date the income transaction occurred.",
    )
    reference: Optional[str] = Field(
        None,
        max_length=100,
        description="Optional business reference or receipt/reference code.",
    )
    description: Optional[str] = Field(
        None,
        description="Optional descriptive note.",
    )
    contribution_id: Optional[int] = Field(
        None,
        gt=0,
        description="Optional linked contribution record.",
    )
    loan_id: Optional[int] = Field(
        None,
        gt=0,
        description="Optional linked loan record.",
    )
    verification_status: Optional[CooperativeVerificationStatus] = Field(
        None,
        description="Optional initial verification status.",
    )

    @field_validator("reference", "description")
    @classmethod
    def clean_text_fields(cls, value: Optional[str]) -> Optional[str]:
        """
        Strip whitespace from optional text fields.
        """
        return _clean_optional_text(value)

    @model_validator(mode="after")
    def validate_linkage_rules(self) -> "CooperativeIncomeTransactionBase":
        """
        Apply light domain validation for linkage-related source types.

        Rules enforced here
        -------------------
        - MEMBER_CONTRIBUTION should usually link to contribution_id
        - LOAN_PROCESSING_FEE / LOAN_INTEREST should usually link to loan_id

        These are implemented as strict checks because they help maintain
        reporting integrity and traceability.
        """
        if (
            self.source_type == CooperativeIncomeSourceType.MEMBER_CONTRIBUTION
            and self.contribution_id is None
        ):
            raise ValueError(
                "contribution_id is required when source_type is MEMBER_CONTRIBUTION."
            )

        if (
            self.source_type
            in {
                CooperativeIncomeSourceType.LOAN_PROCESSING_FEE,
                CooperativeIncomeSourceType.LOAN_INTEREST,
            }
            and self.loan_id is None
        ):
            raise ValueError(
                "loan_id is required when source_type is LOAN_PROCESSING_FEE or LOAN_INTEREST."
            )

        return self


# ============================================================================
# CREATE / UPDATE ACTION SCHEMAS
# ============================================================================


class CooperativeIncomeTransactionCreateIn(CooperativeIncomeTransactionBase):
    """
    Request schema for creating an income transaction.
    """

    pass


class CooperativeIncomeTransactionVerifyIn(BaseModel):
    """
    Request schema for verifying an income transaction.
    """

    note: Optional[str] = Field(
        None,
        description="Optional verification note for audit or reviewer context.",
    )

    @field_validator("note")
    @classmethod
    def clean_note(cls, value: Optional[str]) -> Optional[str]:
        """
        Normalize optional verification note.
        """
        return _clean_optional_text(value)


class CooperativeIncomeTransactionRejectIn(BaseModel):
    """
    Request schema for rejecting an income transaction.
    """

    reason: str = Field(
        ...,
        min_length=1,
        description="Reason for rejection.",
    )

    @field_validator("reason")
    @classmethod
    def clean_reason(cls, value: str) -> str:
        """
        Normalize rejection reason.
        """
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("reason cannot be blank.")
        return cleaned


# ============================================================================
# READ / LIST SCHEMAS
# ============================================================================


class CooperativeIncomeTransactionRead(BaseModel):
    """
    ORM-compatible read schema for CooperativeIncomeTransaction.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    program_id: int
    source_type: CooperativeIncomeSourceType
    amount: Decimal
    currency_id: Optional[int] = None
    transaction_date: date
    reference: Optional[str] = None
    description: Optional[str] = None

    verification_status: Optional[CooperativeVerificationStatus] = None
    verified_by_user_id: Optional[int] = None
    verified_at: Optional[datetime] = None
    created_by_user_id: Optional[int] = None

    contribution_id: Optional[int] = None
    loan_id: Optional[int] = None

    date_created: Optional[datetime] = None
    date_modified: Optional[datetime] = None


class CooperativeIncomeTransactionActionResponse(BaseModel):
    """
    Generic action response for create/verify/reject operations.
    """

    message: str
    income_transaction: CooperativeIncomeTransactionRead


class CooperativeIncomeTransactionListItem(BaseModel):
    """
    Richer list-item schema for list/report responses.
    """

    id: int
    program_id: int
    source_type: CooperativeIncomeSourceType
    amount: Decimal
    currency_id: Optional[int] = None
    currency_symbol: Optional[str] = None

    transaction_date: date
    reference: Optional[str] = None
    description: Optional[str] = None

    verification_status: Optional[CooperativeVerificationStatus] = None
    verified_by_user_id: Optional[int] = None
    verified_at: Optional[datetime] = None
    created_by_user_id: Optional[int] = None

    contribution_id: Optional[int] = None
    loan_id: Optional[int] = None


class CooperativeIncomeTransactionListResponse(BaseModel):
    """
    Paginated list response for income transactions.
    """

    items: List[CooperativeIncomeTransactionListItem]
    total: int
    skip: int
    limit: int


# ============================================================================
# FILTER / REPORT SCHEMAS
# ============================================================================


class CooperativeIncomeTransactionFilter(BaseModel):
    """
    Filter schema for listing and reporting income transactions.
    """

    program_id: Optional[int] = Field(None, gt=0)
    currency_id: Optional[int] = Field(None, gt=0)
    source_type: Optional[CooperativeIncomeSourceType] = None
    verification_status: Optional[CooperativeVerificationStatus] = None
    date_from: Optional[date] = None
    date_to: Optional[date] = None
    skip: int = Field(0, ge=0)
    limit: int = Field(100, ge=1, le=500)

    @model_validator(mode="after")
    def validate_date_range(self) -> "CooperativeIncomeTransactionFilter":
        """
        Ensure the date range is logical.
        """
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError("date_from cannot be later than date_to.")
        return self


class IncomeTransactionStatusCountItem(BaseModel):
    """
    Count of transactions by verification status.
    """

    status: str
    count: int
    amount: Decimal


class IncomeTransactionSourceSummaryItem(BaseModel):
    """
    Summary grouped by source type.
    """

    source_type: str
    count: int
    amount: Decimal


class IncomeTransactionCurrencySummaryItem(BaseModel):
    """
    Summary grouped by currency.
    """

    currency_id: Optional[int] = None
    currency_symbol: Optional[str] = None
    count: int
    amount: Decimal


class IncomeTransactionMonthlyTrendItem(BaseModel):
    """
    Monthly summary entry for reporting.
    """

    period_label: str
    count: int
    amount: Decimal


class CooperativeIncomeTransactionSummaryResponse(BaseModel):
    """
    Aggregate reporting response for income transactions.
    """

    program_id: Optional[int] = None
    currency_id: Optional[int] = None
    source_type: Optional[CooperativeIncomeSourceType] = None
    verification_status: Optional[CooperativeVerificationStatus] = None
    date_from: Optional[date] = None
    date_to: Optional[date] = None

    total_count: int
    total_amount: Decimal
    verified_amount: Decimal
    pending_amount: Decimal
    rejected_amount: Decimal

    status_breakdown: List[IncomeTransactionStatusCountItem]
    source_breakdown: List[IncomeTransactionSourceSummaryItem]
    currency_breakdown: List[IncomeTransactionCurrencySummaryItem]
    monthly_trend: List[IncomeTransactionMonthlyTrendItem]