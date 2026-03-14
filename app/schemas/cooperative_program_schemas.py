from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class CurrencyMiniRead(BaseModel):
    """
    Minimal currency projection used within cooperative program responses.

    The cooperative program currently stores only a foreign key to the base
    currency. Returning a compact nested object improves admin UI rendering by
    avoiding a second lookup just to show the selected symbol/description.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    symbol: str
    description: Optional[str] = None


class CooperativeProgramPolicySettingsRead(BaseModel):
    """
    Read model for cooperative program policy settings.

    Why this schema exists
    ----------------------
    The `CooperativeProgram` model mixes both identity fields (code, name,
    description) and operational policy fields (interest, withdrawal behavior,
    dividend behavior, and base currency). In many admin experiences, the UI
    needs to display or refresh only the policy block. This schema gives the API
    a clean, reusable response contract for that use case.
    """

    allow_non_member_employees: bool
    allow_external_non_members: bool

    member_interest_rate: Decimal
    non_member_interest_rate: Decimal

    enforce_withdrawal_notice_days: Optional[int] = None
    allow_partial_withdrawal: bool
    block_withdrawal_if_active_loan: bool

    dividend_enabled: bool
    dividend_note: Optional[str] = None

    base_currency_id: Optional[int] = None
    base_currency: Optional[CurrencyMiniRead] = None


class CooperativeProgramBase(BaseModel):
    """
    Shared program fields used by create and read-oriented models.

    The schema mirrors the program table definition and exposes the policy
    settings that drive downstream cooperative operations.
    """

    code: str = Field(..., min_length=1, max_length=50)
    name: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = None

    allow_non_member_employees: bool = True
    allow_external_non_members: bool = False

    member_interest_rate: Decimal = Field(
        default=Decimal("0"),
        ge=Decimal("0"),
        max_digits=10,
        decimal_places=6,
    )
    non_member_interest_rate: Decimal = Field(
        default=Decimal("0"),
        ge=Decimal("0"),
        max_digits=10,
        decimal_places=6,
    )

    enforce_withdrawal_notice_days: Optional[int] = Field(default=None, ge=0)
    allow_partial_withdrawal: bool = True
    block_withdrawal_if_active_loan: bool = True

    dividend_enabled: bool = True
    dividend_note: Optional[str] = None

    base_currency_id: Optional[int] = Field(default=None, ge=1)

    @field_validator("code")
    @classmethod
    def normalize_code(cls, value: str) -> str:
        """
        Normalize program code before validation proceeds.

        Rules:
        - trim whitespace
        - require non-empty content after trimming
        - uppercase value to make uniqueness checks deterministic
        """
        cleaned = value.strip().upper()
        if not cleaned:
            raise ValueError("Program code cannot be blank.")
        return cleaned

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        """Trim the program name and ensure it is not blank."""
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Program name cannot be blank.")
        return cleaned

    @field_validator("description", "dividend_note")
    @classmethod
    def strip_optional_text(cls, value: Optional[str]) -> Optional[str]:
        """
        Convert optional text fields to clean values.

        Blank strings are treated as `None` so the database does not end up with
        meaningless whitespace-only content.
        """
        if value is None:
            return value
        cleaned = value.strip()
        return cleaned or None


class CooperativeProgramCreate(CooperativeProgramBase):
    """
    Payload for creating a new cooperative program.

    A cooperative program acts as the top-level scope for cooperative members,
    contributions, loans, withdrawals, revenue events, and dividend runs.
    """


class CooperativeProgramUpdate(BaseModel):
    """
    Partial update payload for cooperative programs.

    Every field is optional to support PATCH semantics.
    """

    code: Optional[str] = Field(default=None, min_length=1, max_length=50)
    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    description: Optional[str] = None

    allow_non_member_employees: Optional[bool] = None
    allow_external_non_members: Optional[bool] = None

    member_interest_rate: Optional[Decimal] = Field(
        default=None,
        ge=Decimal("0"),
        max_digits=10,
        decimal_places=6,
    )
    non_member_interest_rate: Optional[Decimal] = Field(
        default=None,
        ge=Decimal("0"),
        max_digits=10,
        decimal_places=6,
    )

    enforce_withdrawal_notice_days: Optional[int] = Field(default=None, ge=0)
    allow_partial_withdrawal: Optional[bool] = None
    block_withdrawal_if_active_loan: Optional[bool] = None

    dividend_enabled: Optional[bool] = None
    dividend_note: Optional[str] = None

    base_currency_id: Optional[int] = Field(default=None, ge=1)
    is_active: Optional[bool] = None

    @field_validator("code")
    @classmethod
    def normalize_code(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return value
        cleaned = value.strip().upper()
        if not cleaned:
            raise ValueError("Program code cannot be blank.")
        return cleaned

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return value
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Program name cannot be blank.")
        return cleaned

    @field_validator("description", "dividend_note")
    @classmethod
    def strip_optional_text(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return value
        cleaned = value.strip()
        return cleaned or None


class CooperativeProgramRead(CooperativeProgramBase):
    """
    Full cooperative program read model.

    This response intentionally includes:
    - the flattened operational fields for simple forms/tables
    - a nested `policy_settings` block for admin screens that want a grouped
      policy projection
    - `base_currency` for display-friendly API output
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    is_active: bool
    date_created: datetime
    date_updated: Optional[datetime] = None
    date_deleted: Optional[datetime] = None

    base_currency: Optional[CurrencyMiniRead] = None
    policy_settings: CooperativeProgramPolicySettingsRead


class CooperativeProgramListResponse(BaseModel):
    """
    List response wrapper for cooperative program listing endpoints.
    """

    total: int
    items: List[CooperativeProgramRead]


class CooperativeProgramActionResponse(BaseModel):
    """
    Generic response model for actions that return a message and program payload.
    """

    message: str
    program: CooperativeProgramRead
