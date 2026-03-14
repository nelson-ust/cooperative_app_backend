from __future__ import annotations

"""
schemas/cooperative_profit_distribution_schemas.py

Pydantic schemas for the Cooperative Profit Distribution Module.

Purpose
-------
This module defines request and response schemas for:
- creating profit distribution runs
- calculating contribution weights
- allocating distributable profit across contributors
- optionally posting allocations to member wallets
- listing runs and reporting posting history

Models covered
--------------
- CooperativeProfitDistributionRun
- CooperativeProfitDistributionLine

Design notes
------------
1. Profit distribution runs are period-based.
2. Contribution weights are derived from verified contributions within the run period.
3. Each eligible contributor receives one line in the run.
4. Posting to wallet is optional and happens at run-post time.
5. Because the current model does not include a payout option per line,
   posting behavior is handled as a posting-time service decision.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.all_models import CooperativeDistributionStatus


def _clean_optional_text(value: Optional[str]) -> Optional[str]:
    """
    Normalize optional text by trimming whitespace and collapsing blanks.

    Args:
        value: Raw optional text value.

    Returns:
        Cleaned string or None.
    """
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


class CooperativeProfitDistributionRunCreateIn(BaseModel):
    """
    Request schema for creating a profit distribution run.

    The run is created in DRAFT state. Lines are not generated until
    the calculate endpoint/service method is invoked.
    """

    program_id: int = Field(..., gt=0)
    period_start: date
    period_end: date
    distributable_profit: Decimal = Field(..., gt=0, max_digits=18, decimal_places=2)
    currency_id: Optional[int] = Field(None, gt=0)
    note: Optional[str] = None

    @field_validator("note")
    @classmethod
    def clean_note(cls, value: Optional[str]) -> Optional[str]:
        return _clean_optional_text(value)

    @model_validator(mode="after")
    def validate_period(self) -> "CooperativeProfitDistributionRunCreateIn":
        if self.period_start > self.period_end:
            raise ValueError("period_start cannot be later than period_end.")
        return self


class CooperativeProfitDistributionRunUpdateIn(BaseModel):
    """
    Request schema for updating a mutable profit distribution run.

    Only allowed while run is still in DRAFT state.
    """

    distributable_profit: Optional[Decimal] = Field(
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
    def ensure_any_field_present(self) -> "CooperativeProfitDistributionRunUpdateIn":
        if (
            self.distributable_profit is None
            and self.currency_id is None
            and self.note is None
        ):
            raise ValueError("At least one field must be supplied for update.")
        return self


class CooperativeProfitDistributionCalculateIn(BaseModel):
    """
    Request schema for calculating profit distribution lines.

    Optional financial context fields can be provided to enrich the run:
    - total_revenue
    - total_profit
    - note
    """

    total_revenue: Optional[Decimal] = Field(
        None,
        ge=0,
        max_digits=18,
        decimal_places=2,
    )
    total_profit: Optional[Decimal] = Field(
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


class CooperativeProfitDistributionPostIn(BaseModel):
    """
    Request schema for posting a profit distribution run.

    Attributes:
        post_to_wallet: When true, each line is posted as a wallet credit.
        note: Optional posting note.
    """

    post_to_wallet: bool = Field(default=True)
    note: Optional[str] = None

    @field_validator("note")
    @classmethod
    def clean_note(cls, value: Optional[str]) -> Optional[str]:
        return _clean_optional_text(value)


class CooperativeProfitDistributionCancelIn(BaseModel):
    """
    Optional cancellation payload.
    """

    note: Optional[str] = None

    @field_validator("note")
    @classmethod
    def clean_note(cls, value: Optional[str]) -> Optional[str]:
        return _clean_optional_text(value)


class CooperativeProfitDistributionLineRead(BaseModel):
    """
    ORM-compatible read schema for CooperativeProfitDistributionLine.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    run_id: int
    contributor_id: int
    contribution_weight: Decimal
    contributed_amount: Decimal
    profit_share_amount: Decimal
    posted_wallet_tx_id: Optional[int] = None


class CooperativeProfitDistributionRunRead(BaseModel):
    """
    ORM-compatible read schema for CooperativeProfitDistributionRun.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    program_id: int
    period_start: date
    period_end: date
    currency_id: Optional[int] = None
    total_contributions: Optional[Decimal] = None
    total_revenue: Optional[Decimal] = None
    total_profit: Optional[Decimal] = None
    distributable_profit: Decimal
    status: CooperativeDistributionStatus
    prepared_by_user_id: Optional[int] = None
    posted_by_user_id: Optional[int] = None
    posted_at: Optional[datetime] = None
    note: Optional[str] = None
    date_created: Optional[datetime] = None
    date_updated: Optional[datetime] = None


class CooperativeProfitDistributionRunDetailsResponse(BaseModel):
    """
    Detailed response for one profit distribution run with lines.
    """

    run: CooperativeProfitDistributionRunRead
    lines: List[CooperativeProfitDistributionLineRead]
    total_lines: int
    total_allocated_amount: Decimal
    total_posted_lines: int


class CooperativeProfitDistributionRunListItem(BaseModel):
    """
    Compact list item for run listing.
    """

    id: int
    program_id: int
    period_start: date
    period_end: date
    currency_id: Optional[int] = None
    total_contributions: Optional[Decimal] = None
    distributable_profit: Decimal
    status: CooperativeDistributionStatus
    total_lines: int = 0
    total_allocated_amount: Decimal = Field(default=Decimal("0.00"))
    total_posted_lines: int = 0
    posted_at: Optional[datetime] = None


class CooperativeProfitDistributionRunListResponse(BaseModel):
    """
    Paginated list response for profit distribution runs.
    """

    items: List[CooperativeProfitDistributionRunListItem]
    total: int
    skip: int
    limit: int


class CooperativeProfitDistributionActionResponse(BaseModel):
    """
    Generic action response for create/update/calculate/post/cancel operations.
    """

    message: str
    run: CooperativeProfitDistributionRunRead


class CooperativeProfitDistributionFilter(BaseModel):
    """
    Filter schema for listing runs.
    """

    program_id: Optional[int] = Field(None, gt=0)
    status: Optional[CooperativeDistributionStatus] = None
    period_start_from: Optional[date] = None
    period_end_to: Optional[date] = None
    skip: int = Field(0, ge=0)
    limit: int = Field(100, ge=1, le=500)


class CooperativeProfitDistributionSummaryResponse(BaseModel):
    """
    Aggregate summary for profit distribution runs.
    """

    program_id: Optional[int] = None
    status: Optional[CooperativeDistributionStatus] = None

    total_runs: int
    total_distributable_profit: Decimal
    total_contributions: Decimal
    total_posted_amount: Decimal
    draft_runs: int
    posted_runs: int
    cancelled_runs: int


class CooperativeProfitDistributionRunCancelIn(BaseModel):
    """
    Optional cancellation payload for a profit distribution run.
    """

    note: Optional[str] = None

    @field_validator("note")
    @classmethod
    def clean_note(cls, value: Optional[str]) -> Optional[str]:
        return _clean_optional_text(value)    