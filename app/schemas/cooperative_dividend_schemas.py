from __future__ import annotations

"""
schemas/cooperative_dividend_schemas.py

Pydantic schemas for the Cooperative Dividend Module.

Purpose
-------
This module defines request and response schemas for:
- creating dividend runs
- calculating contribution basis
- generating contributor allocations
- updating payout options
- posting wallet credits where applicable
- managing dividend run lifecycle states

Models covered
--------------
- CooperativeDividendRun
- CooperativeDividendAllocation

Design notes
------------
1. Dividend runs are period-based and use verified member contributions
   within the supplied period as the contribution basis.
2. Allocations are created only for contributors with positive basis amounts.
3. Payout options are stored per allocation.
4. Posting to wallet is only applicable for payout options that should
   affect member wallet balances, e.g. WALLET_CREDIT / REINVEST.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.all_models import (
    CooperativeDividendPayoutOption,
    CooperativeDividendRunStatus,
)


def _clean_optional_text(value: Optional[str]) -> Optional[str]:
    """
    Normalize optional text by stripping whitespace and collapsing blanks.

    Args:
        value: Raw optional text value.

    Returns:
        Cleaned string or None.
    """
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


class CooperativeDividendRunCreateIn(BaseModel):
    """
    Request schema for creating a dividend run.

    Required fields:
    - program_id
    - period_start
    - period_end
    - distributable_amount

    Optional fields:
    - currency_id
    - note
    - default_payout_option

    Notes
    -----
    The initial run is created in DRAFT state. Allocations are not generated
    until the calculate endpoint/service method is invoked.
    """

    program_id: int = Field(..., gt=0)
    period_start: date
    period_end: date
    distributable_amount: Decimal = Field(..., gt=0, max_digits=18, decimal_places=2)
    currency_id: Optional[int] = Field(None, gt=0)
    note: Optional[str] = None
    default_payout_option: CooperativeDividendPayoutOption = Field(
        default=CooperativeDividendPayoutOption.WALLET_CREDIT
    )

    @field_validator("note")
    @classmethod
    def clean_note(cls, value: Optional[str]) -> Optional[str]:
        return _clean_optional_text(value)

    @model_validator(mode="after")
    def validate_period(self) -> "CooperativeDividendRunCreateIn":
        """
        Ensure period_start <= period_end.
        """
        if self.period_start > self.period_end:
            raise ValueError("period_start cannot be later than period_end.")
        return self


class CooperativeDividendRunUpdateIn(BaseModel):
    """
    Request schema for updating a mutable dividend run.

    Only allowed while run is still in DRAFT state.
    """

    distributable_amount: Optional[Decimal] = Field(
        None,
        gt=0,
        max_digits=18,
        decimal_places=2,
    )
    currency_id: Optional[int] = Field(None, gt=0)
    note: Optional[str] = None

    @field_validator("note")
    @classmethod
    def clean_note(cls, value: Optional[str]) -> Optional[str]:
        return _clean_optional_text(value)

    @model_validator(mode="after")
    def ensure_any_field_present(self) -> "CooperativeDividendRunUpdateIn":
        if (
            self.distributable_amount is None
            and self.currency_id is None
            and self.note is None
        ):
            raise ValueError("At least one field must be supplied for update.")
        return self


class CooperativeDividendCalculateIn(BaseModel):
    """
    Request schema for calculating allocations for a dividend run.

    This supports:
    - setting a default payout option for all generated allocations
    - optionally overriding total_income / total_expenses / net_surplus metadata

    The main financial split still uses verified contribution basis.
    """

    default_payout_option: CooperativeDividendPayoutOption = Field(
        default=CooperativeDividendPayoutOption.WALLET_CREDIT
    )
    total_income: Optional[Decimal] = Field(
        None,
        ge=0,
        max_digits=18,
        decimal_places=2,
    )
    total_expenses: Optional[Decimal] = Field(
        None,
        ge=0,
        max_digits=18,
        decimal_places=2,
    )
    note: Optional[str] = None

    @field_validator("note")
    @classmethod
    def clean_note(cls, value: Optional[str]) -> Optional[str]:
        return _clean_optional_text(value)


class CooperativeDividendAllocationPayoutUpdateItem(BaseModel):
    """
    Payload item for updating the payout option of an allocation.
    """

    allocation_id: int = Field(..., gt=0)
    payout_option: CooperativeDividendPayoutOption


class CooperativeDividendAllocationPayoutBulkUpdateIn(BaseModel):
    """
    Bulk update payload for allocation payout options.
    """

    items: List[CooperativeDividendAllocationPayoutUpdateItem] = Field(min_length=1)


class CooperativeDividendRunCancelIn(BaseModel):
    """
    Optional cancellation payload.
    """

    note: Optional[str] = None

    @field_validator("note")
    @classmethod
    def clean_note(cls, value: Optional[str]) -> Optional[str]:
        return _clean_optional_text(value)


class CooperativeDividendAllocationRead(BaseModel):
    """
    ORM-compatible read schema for CooperativeDividendAllocation.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    run_id: int
    contributor_id: int
    contribution_weight: Decimal
    contribution_amount_basis: Decimal
    dividend_amount: Decimal
    payout_option: CooperativeDividendPayoutOption
    posted_wallet_tx_id: Optional[int] = None


class CooperativeDividendRunRead(BaseModel):
    """
    ORM-compatible read schema for CooperativeDividendRun.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    program_id: int
    period_start: date
    period_end: date
    status: CooperativeDividendRunStatus
    currency_id: Optional[int] = None
    total_contributions_basis: Optional[Decimal] = None
    total_income: Optional[Decimal] = None
    total_expenses: Optional[Decimal] = None
    net_surplus: Optional[Decimal] = None
    distributable_amount: Decimal
    prepared_by_user_id: Optional[int] = None
    posted_by_user_id: Optional[int] = None
    posted_at: Optional[datetime] = None
    note: Optional[str] = None
    date_created: Optional[datetime] = None
    date_updated: Optional[datetime] = None


class CooperativeDividendRunDetailsResponse(BaseModel):
    """
    Detailed response for one dividend run with allocations.
    """

    run: CooperativeDividendRunRead
    allocations: List[CooperativeDividendAllocationRead]
    total_allocations: int
    total_allocated_amount: Decimal


class CooperativeDividendRunListItem(BaseModel):
    """
    Compact list item for dividend run listing.
    """

    id: int
    program_id: int
    period_start: date
    period_end: date
    status: CooperativeDividendRunStatus
    currency_id: Optional[int] = None
    total_contributions_basis: Optional[Decimal] = None
    distributable_amount: Decimal
    total_allocations: int = 0
    total_allocated_amount: Decimal = Field(default=Decimal("0.00"))
    posted_at: Optional[datetime] = None


class CooperativeDividendRunListResponse(BaseModel):
    """
    Paginated list response for dividend runs.
    """

    items: List[CooperativeDividendRunListItem]
    total: int
    skip: int
    limit: int


class CooperativeDividendActionResponse(BaseModel):
    """
    Generic action response for create/update/calculate/post/cancel actions.
    """

    message: str
    run: CooperativeDividendRunRead


class CooperativeDividendFilter(BaseModel):
    """
    Filter schema for listing dividend runs.
    """

    program_id: Optional[int] = Field(None, gt=0)
    status: Optional[CooperativeDividendRunStatus] = None
    period_start_from: Optional[date] = None
    period_end_to: Optional[date] = None
    skip: int = Field(0, ge=0)
    limit: int = Field(100, ge=1, le=500)


class CooperativeDividendSummaryResponse(BaseModel):
    """
    Aggregate summary for dividend runs.
    """

    program_id: Optional[int] = None
    status: Optional[CooperativeDividendRunStatus] = None

    total_runs: int
    total_distributable_amount: Decimal
    total_contributions_basis: Decimal
    total_posted_amount: Decimal
    draft_runs: int
    calculated_runs: int
    posted_runs: int
    cancelled_runs: int