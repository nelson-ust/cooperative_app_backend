from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class BankBase(BaseModel):
    """
    Shared bank schema fields.
    """

    name: str = Field(
        ...,
        min_length=2,
        max_length=255,
        description="Official name of the bank.",
        examples=["Access Bank Plc"],
    )

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Bank name cannot be empty.")
        return cleaned


class BankCreate(BankBase):
    """
    Schema for creating a bank.
    """


class BankUpdate(BaseModel):
    """
    Schema for updating a bank.
    """

    name: Optional[str] = Field(
        default=None,
        min_length=2,
        max_length=255,
        description="Updated bank name.",
    )
    is_active: Optional[bool] = Field(
        default=None,
        description="Set to false to soft deactivate or true to reactivate.",
    )

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return value
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Bank name cannot be empty.")
        return cleaned


class BankRead(BankBase):
    """
    Schema returned for bank reads.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    is_active: bool
    date_created: datetime
    date_updated: Optional[datetime] = None
    date_deleted: Optional[datetime] = None


class BankListResponse(BaseModel):
    """
    Paginated bank list response.
    """

    items: list[BankRead]
    total: int
    skip: int
    limit: int


class BankActionResponse(BaseModel):
    """
    Standard action response for bank state changes.
    """

    message: str
    bank: BankRead