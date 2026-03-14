from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class CurrencyBase(BaseModel):
    """
    Shared currency schema fields.
    """

    symbol: str = Field(
        ...,
        min_length=1,
        max_length=10,
        description="Currency symbol or short code.",
        examples=["₦", "$", "USD"],
    )
    description: Optional[str] = Field(
        default=None,
        max_length=255,
        description="Friendly currency description.",
        examples=["Naira", "US Dollar"],
    )

    @field_validator("symbol")
    @classmethod
    def validate_symbol(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Currency symbol cannot be empty.")
        return cleaned

    @field_validator("description")
    @classmethod
    def validate_description(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return value
        cleaned = value.strip()
        return cleaned or None


class CurrencyCreate(CurrencyBase):
    """
    Schema for creating a currency.
    """


class CurrencyUpdate(BaseModel):
    """
    Schema for updating a currency.
    """

    symbol: Optional[str] = Field(default=None, min_length=1, max_length=10)
    description: Optional[str] = Field(default=None, max_length=255)
    is_active: Optional[bool] = None

    @field_validator("symbol")
    @classmethod
    def validate_symbol(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return value
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Currency symbol cannot be empty.")
        return cleaned

    @field_validator("description")
    @classmethod
    def validate_description(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return value
        cleaned = value.strip()
        return cleaned or None


class CurrencyRead(CurrencyBase):
    """
    Schema returned for currency reads.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    is_active: bool
    date_created: datetime
    date_updated: Optional[datetime] = None
    date_deleted: Optional[datetime] = None


class CurrencyListResponse(BaseModel):
    """
    Paginated currency list response.
    """

    items: list[CurrencyRead]
    total: int
    skip: int
    limit: int


class CurrencyActionResponse(BaseModel):
    """
    Standard action response for currency state changes.
    """

    message: str
    currency: CurrencyRead