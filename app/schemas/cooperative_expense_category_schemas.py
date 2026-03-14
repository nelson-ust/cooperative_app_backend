#schemas/cooperative_expense_category_schemas.py
from __future__ import annotations

"""
schemas/cooperative_expense_category_schemas.py

Pydantic schemas for the Cooperative Expense Category Module.

Purpose
-------
This module defines the request and response schemas used for managing
cooperative expense categories.

Covered model
-------------
- CooperativeExpenseCategory

Covered capabilities
--------------------
- create expense category
- update expense category
- fetch expense category by ID
- list expense categories by program
- delete/deactivate expense category
- lightweight category listing for expense creation screens

Design notes
------------
- ORM read schemas use `from_attributes=True`.
- Uniqueness validation by program is enforced in the service layer.
- The delete operation is represented as a soft deactivation pattern in the
  route/service response, while actual persistence behavior is handled by the
  repository.
"""

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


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


class CooperativeExpenseCategoryBase(BaseModel):
    """
    Shared base schema for expense category payloads.
    """

    program_id: int = Field(..., gt=0, description="Cooperative program ID.")
    code: str = Field(..., min_length=1, max_length=50, description="Category code.")
    name: str = Field(..., min_length=1, max_length=255, description="Category name.")
    description: Optional[str] = Field(
        None,
        max_length=5000,
        description="Optional category description.",
    )

    @field_validator("code")
    @classmethod
    def validate_code(cls, value: str) -> str:
        """
        Normalize category code.

        Args:
            value: Raw code.

        Returns:
            Uppercased stripped code.
        """
        cleaned = value.strip().upper()
        if not cleaned:
            raise ValueError("Category code cannot be empty.")
        return cleaned

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        """
        Normalize category name.

        Args:
            value: Raw name.

        Returns:
            Stripped name.
        """
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Category name cannot be empty.")
        return cleaned

    @field_validator("description")
    @classmethod
    def validate_description(cls, value: Optional[str]) -> Optional[str]:
        """
        Normalize description.

        Args:
            value: Optional description.

        Returns:
            Stripped description or None.
        """
        return _clean_optional_string(value)


class CooperativeExpenseCategoryCreateIn(CooperativeExpenseCategoryBase):
    """
    Payload for creating an expense category.
    """

    pass


class CooperativeExpenseCategoryUpdateIn(BaseModel):
    """
    Payload for updating an expense category.

    Notes
    -----
    - All fields are optional.
    - At least one field should be supplied by the caller.
    """

    code: Optional[str] = Field(None, min_length=1, max_length=50)
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    description: Optional[str] = Field(None, max_length=5000)
    is_active: Optional[bool] = Field(
        None,
        description="Optional explicit active/inactive toggle.",
    )

    @field_validator("code")
    @classmethod
    def validate_code(cls, value: Optional[str]) -> Optional[str]:
        """
        Normalize optional code.

        Args:
            value: Raw code.

        Returns:
            Normalized code or None.
        """
        if value is None:
            return None
        cleaned = value.strip().upper()
        if not cleaned:
            raise ValueError("Category code cannot be empty.")
        return cleaned

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: Optional[str]) -> Optional[str]:
        """
        Normalize optional name.

        Args:
            value: Raw name.

        Returns:
            Normalized name or None.
        """
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Category name cannot be empty.")
        return cleaned

    @field_validator("description")
    @classmethod
    def validate_description(cls, value: Optional[str]) -> Optional[str]:
        """
        Normalize optional description.

        Args:
            value: Optional description.

        Returns:
            Stripped description or None.
        """
        return _clean_optional_string(value)

    @model_validator(mode="after")
    def validate_at_least_one_field(self) -> "CooperativeExpenseCategoryUpdateIn":
        """
        Ensure at least one field is supplied for update.

        Returns:
            Self if valid.

        Raises:
            ValueError: If no updatable field is provided.
        """
        if (
            self.code is None
            and self.name is None
            and self.description is None
            and self.is_active is None
        ):
            raise ValueError(
                "At least one of code, name, description, or is_active must be provided."
            )
        return self


class CooperativeExpenseCategoryRead(BaseModel):
    """
    ORM-compatible read schema for CooperativeExpenseCategory.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    is_active: bool
    date_created: datetime
    date_updated: Optional[datetime] = None
    date_deleted: Optional[datetime] = None

    program_id: int
    code: str
    name: str
    description: Optional[str] = None


class CooperativeExpenseCategoryOptionRead(BaseModel):
    """
    Lightweight read schema for category dropdown/select inputs during
    expense creation.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    description: Optional[str] = None


class CooperativeExpenseCategoryListResponse(BaseModel):
    """
    Paginated/list response for expense categories.
    """

    total: int = Field(..., ge=0)
    items: List[CooperativeExpenseCategoryRead] = Field(default_factory=list)


class CooperativeExpenseCategoryOptionListResponse(BaseModel):
    """
    Lightweight category list response for expense creation screens.
    """

    total: int = Field(..., ge=0)
    items: List[CooperativeExpenseCategoryOptionRead] = Field(default_factory=list)


class CooperativeExpenseCategoryActionResponse(BaseModel):
    """
    Generic action response for category create/update/delete operations.
    """

    message: str
    category: CooperativeExpenseCategoryRead

