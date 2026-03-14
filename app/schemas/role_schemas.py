from __future__ import annotations

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class RoleBase(BaseModel):
    """
    Shared role fields.

    This base schema is used by create, update, and read schemas to keep
    validation rules centralized and consistent across the API layer.
    """

    code: str = Field(
        ...,
        min_length=2,
        max_length=100,
        description="Machine-readable unique role code, usually uppercase snake case.",
        examples=["FINANCIAL_SECRETARY"],
    )
    name: str = Field(
        ...,
        min_length=2,
        max_length=150,
        description="Human-readable unique role name.",
        examples=["Financial Secretary"],
    )
    description: Optional[str] = Field(
        default=None,
        max_length=5000,
        description="Optional longer explanation of what the role is used for.",
        examples=["Can verify contributions and loan repayments."],
    )

    @field_validator("code")
    @classmethod
    def validate_code(cls, value: str) -> str:
        """
        Normalize and validate the role code.

        The service layer also normalizes codes, but keeping this validator here
        helps reject obviously bad input early.
        """
        cleaned = value.strip().upper().replace("-", "_").replace(" ", "_")
        if not cleaned:
            raise ValueError("Role code cannot be empty.")
        return cleaned

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        """
        Normalize role name input.
        """
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Role name cannot be empty.")
        return cleaned


class RoleCreate(RoleBase):
    """
    Payload for creating a new role.

    Example use cases:
    - create a new business role such as AUDITOR
    - create a custom role for future cooperative workflow assignments
    """

    pass


class RoleUpdate(BaseModel):
    """
    Partial update payload for an existing role.

    All fields are optional so callers can patch just the fields they want
    to change.
    """

    code: Optional[str] = Field(
        default=None,
        min_length=2,
        max_length=100,
        description="Updated role code.",
    )
    name: Optional[str] = Field(
        default=None,
        min_length=2,
        max_length=150,
        description="Updated display name.",
    )
    description: Optional[str] = Field(
        default=None,
        max_length=5000,
        description="Updated description.",
    )
    is_active: Optional[bool] = Field(
        default=None,
        description="Optional activation flag for the role.",
    )

    @field_validator("code")
    @classmethod
    def validate_code(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return value
        cleaned = value.strip().upper().replace("-", "_").replace(" ", "_")
        if not cleaned:
            raise ValueError("Role code cannot be empty.")
        return cleaned

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return value
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Role name cannot be empty.")
        return cleaned


class RoleRead(BaseModel):
    """
    Response schema for a role record.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    description: Optional[str]
    is_active: bool
    date_created: datetime
    date_updated: Optional[datetime]
    date_deleted: Optional[datetime]


class RoleListResponse(BaseModel):
    """
    Response wrapper for role listing endpoints.

    This gives the client both the returned items and the total count, which
    is useful for pagination or admin UIs.
    """

    total: int
    items: List[RoleRead]


class RoleStatusResponse(BaseModel):
    """
    Simple action response for activate/deactivate/delete style endpoints.
    """

    message: str
    role: RoleRead