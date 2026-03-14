# schemas/cooperative_revenue_event_schemas.py
from __future__ import annotations

"""
schemas/cooperative_revenue_event_schemas.py

Pydantic schemas for the Cooperative Revenue Event Module.

Purpose
-------
This module defines request and response schemas for revenue event operations.

Supported use cases
-------------------
1. Create revenue events.
2. List/filter revenue events.
3. Update revenue events.
4. Aggregate revenue by revenue_type, date, program, and currency.
5. Provide source-calculation previews for:
   - dividend run financial basis
   - profit distribution run financial basis

Design notes
------------
The underlying SQLAlchemy model currently stores:
- program_id
- revenue_type
- currency_id
- amount
- event_date
- reference
- note

This means:
- revenue events are generic financial events
- source calculations for dividend/profit distribution are derived from
  related run models rather than being directly foreign-keyed here
"""

from datetime import date, datetime
from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.all_models import (
    CooperativeDistributionStatus,
    CooperativeDividendRunStatus,
    CooperativeRevenueType,
)


# ============================================================================
# HELPERS
# ============================================================================


def _clean_optional_text(value: Optional[str]) -> Optional[str]:
    """
    Normalize optional text by trimming whitespace.

    Args:
        value: Optional string value.

    Returns:
        Trimmed value or None.
    """
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


# ============================================================================
# CREATE / UPDATE SCHEMAS
# ============================================================================


class CooperativeRevenueEventBase(BaseModel):
    """
    Shared normalized fields for revenue event payloads.
    """

    program_id: int = Field(..., gt=0)
    revenue_type: CooperativeRevenueType
    currency_id: Optional[int] = Field(None, gt=0)
    amount: Decimal = Field(..., gt=0, max_digits=18, decimal_places=2)
    event_date: date
    reference: Optional[str] = Field(None, max_length=100)
    note: Optional[str] = None

    @field_validator("reference", "note")
    @classmethod
    def clean_optional_strings(cls, value: Optional[str]) -> Optional[str]:
        """
        Strip whitespace from optional text fields.
        """
        return _clean_optional_text(value)


class CooperativeRevenueEventCreateIn(CooperativeRevenueEventBase):
    """
    Request schema for creating a revenue event.
    """

    pass


class CooperativeRevenueEventUpdateIn(BaseModel):
    """
    Request schema for updating a revenue event.

    All fields are optional so partial updates are supported.
    """

    revenue_type: Optional[CooperativeRevenueType] = None
    currency_id: Optional[int] = Field(None, gt=0)
    amount: Optional[Decimal] = Field(None, gt=0, max_digits=18, decimal_places=2)
    event_date: Optional[date] = None
    reference: Optional[str] = Field(None, max_length=100)
    note: Optional[str] = None

    @field_validator("reference", "note")
    @classmethod
    def clean_optional_strings(cls, value: Optional[str]) -> Optional[str]:
        """
        Strip whitespace from optional text fields.
        """
        return _clean_optional_text(value)

    @model_validator(mode="after")
    def ensure_any_field_present(self) -> "CooperativeRevenueEventUpdateIn":
        """
        Ensure the update payload contains at least one field.
        """
        if not any(
            getattr(self, field) is not None
            for field in ["revenue_type", "currency_id", "amount", "event_date", "reference", "note"]
        ):
            raise ValueError("At least one field must be supplied for update.")
        return self


# ============================================================================
# READ / LIST SCHEMAS
# ============================================================================


class CooperativeRevenueEventRead(BaseModel):
    """
    ORM-compatible read schema for revenue events.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    program_id: int
    revenue_type: CooperativeRevenueType
    currency_id: Optional[int] = None
    amount: Decimal
    event_date: date
    reference: Optional[str] = None
    note: Optional[str] = None
    date_created: Optional[datetime] = None
    date_modified: Optional[datetime] = None


class CooperativeRevenueEventListItem(BaseModel):
    """
    Richer list item schema for UI/reporting.
    """

    id: int
    program_id: int
    revenue_type: CooperativeRevenueType
    currency_id: Optional[int] = None
    currency_symbol: Optional[str] = None
    amount: Decimal
    event_date: date
    reference: Optional[str] = None
    note: Optional[str] = None


class CooperativeRevenueEventActionResponse(BaseModel):
    """
    Generic action response for create/update operations.
    """

    message: str
    revenue_event: CooperativeRevenueEventRead


class CooperativeRevenueEventListResponse(BaseModel):
    """
    Paginated list response for revenue events.
    """

    items: List[CooperativeRevenueEventListItem]
    total: int
    skip: int
    limit: int


# ============================================================================
# FILTER / REPORT SCHEMAS
# ============================================================================


class CooperativeRevenueEventFilter(BaseModel):
    """
    Filter schema for listing and reporting revenue events.
    """

    program_id: Optional[int] = Field(None, gt=0)
    revenue_type: Optional[CooperativeRevenueType] = None
    currency_id: Optional[int] = Field(None, gt=0)
    date_from: Optional[date] = None
    date_to: Optional[date] = None
    skip: int = Field(0, ge=0)
    limit: int = Field(100, ge=1, le=500)

    @model_validator(mode="after")
    def validate_date_range(self) -> "CooperativeRevenueEventFilter":
        """
        Ensure date range is valid.
        """
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError("date_from cannot be later than date_to.")
        return self


class RevenueTypeSummaryItem(BaseModel):
    """
    Revenue totals grouped by revenue type.
    """

    revenue_type: str
    count: int
    amount: Decimal


class RevenueCurrencySummaryItem(BaseModel):
    """
    Revenue totals grouped by currency.
    """

    currency_id: Optional[int] = None
    currency_symbol: Optional[str] = None
    count: int
    amount: Decimal


class RevenueMonthlyTrendItem(BaseModel):
    """
    Monthly revenue summary item.
    """

    period_label: str
    count: int
    amount: Decimal


class CooperativeRevenueEventSummaryResponse(BaseModel):
    """
    Aggregate summary response for revenue events.
    """

    program_id: Optional[int] = None
    revenue_type: Optional[CooperativeRevenueType] = None
    currency_id: Optional[int] = None
    date_from: Optional[date] = None
    date_to: Optional[date] = None

    total_count: int
    total_amount: Decimal
    revenue_type_breakdown: List[RevenueTypeSummaryItem]
    currency_breakdown: List[RevenueCurrencySummaryItem]
    monthly_trend: List[RevenueMonthlyTrendItem]


# ============================================================================
# SOURCE CALCULATION SCHEMAS
# ============================================================================


class CooperativeDividendRevenueCalculationResponse(BaseModel):
    """
    Calculation preview for dividend-source financial basis.

    This is derived from CooperativeDividendRun, not stored on the
    revenue event row itself.
    """

    dividend_run_id: int
    program_id: int
    status: CooperativeDividendRunStatus
    currency_id: Optional[int] = None
    period_start: date
    period_end: date
    total_income: Decimal
    total_expenses: Decimal
    net_surplus: Decimal
    distributable_amount: Decimal
    note: Optional[str] = None


class CooperativeProfitDistributionRevenueCalculationResponse(BaseModel):
    """
    Calculation preview for profit-distribution-source financial basis.

    This is derived from CooperativeProfitDistributionRun, not stored on the
    revenue event row itself.
    """

    profit_distribution_run_id: int
    program_id: int
    status: CooperativeDistributionStatus
    currency_id: Optional[int] = None
    period_start: date
    period_end: date
    total_revenue: Decimal
    total_profit: Decimal
    distributable_profit: Decimal
    note: Optional[str] = None