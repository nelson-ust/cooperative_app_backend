from __future__ import annotations

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class RoleMiniRead(BaseModel):
    """
    Minimal role projection used inside user responses.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    description: Optional[str] = None


class UserBase(BaseModel):
    """
    Shared user fields.

    Used as the base for create, update, and read schemas.
    """

    first_name: str = Field(..., min_length=1, max_length=150)
    last_name: str = Field(..., min_length=1, max_length=150)
    other_names: Optional[str] = Field(default=None, max_length=150)
    email: EmailStr
    phone_number: Optional[str] = Field(default=None, max_length=50)

    @field_validator("first_name", "last_name", "other_names")
    @classmethod
    def strip_names(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return value
        cleaned = value.strip()
        return cleaned or None

    @field_validator("phone_number")
    @classmethod
    def strip_phone_number(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return value
        cleaned = value.strip()
        return cleaned or None


class UserCreate(UserBase):
    """
    Payload for creating a new user.

    Notes:
    - password is required on create
    - optional role_codes can be passed to assign initial roles
    """

    password: str = Field(..., min_length=8, max_length=128)
    is_verified: bool = False
    is_superuser: bool = False
    role_codes: List[str] = Field(default_factory=list)

    @field_validator("role_codes")
    @classmethod
    def normalize_role_codes(cls, value: List[str]) -> List[str]:
        return [item.strip().upper() for item in value if item and item.strip()]


class UserUpdate(BaseModel):
    """
    Partial update payload for user updates.
    """

    first_name: Optional[str] = Field(default=None, min_length=1, max_length=150)
    last_name: Optional[str] = Field(default=None, min_length=1, max_length=150)
    other_names: Optional[str] = Field(default=None, max_length=150)
    email: Optional[EmailStr] = None
    phone_number: Optional[str] = Field(default=None, max_length=50)
    password: Optional[str] = Field(default=None, min_length=8, max_length=128)
    is_verified: Optional[bool] = None
    is_superuser: Optional[bool] = None
    is_active: Optional[bool] = None

    @field_validator("first_name", "last_name", "other_names")
    @classmethod
    def strip_names(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return value
        cleaned = value.strip()
        return cleaned or None

    @field_validator("phone_number")
    @classmethod
    def strip_phone_number(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return value
        cleaned = value.strip()
        return cleaned or None


class UserRead(BaseModel):
    """
    Full user read schema with core account information.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    first_name: str
    last_name: str
    other_names: Optional[str] = None
    email: EmailStr
    phone_number: Optional[str] = None
    is_verified: bool
    is_superuser: bool
    is_active: bool
    last_login_at: Optional[datetime] = None
    date_created: datetime
    date_updated: Optional[datetime] = None
    date_deleted: Optional[datetime] = None


class UserWithRolesRead(UserRead):
    """
    User read schema that includes assigned roles.
    """

    roles: List[RoleMiniRead] = Field(default_factory=list)


class UserListResponse(BaseModel):
    """
    Paginated/list response wrapper for user listing endpoints.
    """

    total: int
    items: List[UserWithRolesRead]


class UserRoleAssignmentIn(BaseModel):
    """
    Payload for assigning a role to a user.
    """

    role_code: str = Field(..., min_length=2, max_length=100)

    @field_validator("role_code")
    @classmethod
    def normalize_role_code(cls, value: str) -> str:
        return value.strip().upper()


class UserRoleRemovalIn(BaseModel):
    """
    Payload for removing a role from a user.
    """

    role_code: str = Field(..., min_length=2, max_length=100)

    @field_validator("role_code")
    @classmethod
    def normalize_role_code(cls, value: str) -> str:
        return value.strip().upper()


class UserActionResponse(BaseModel):
    """
    Generic response for user actions that return a message and user payload.
    """

    message: str
    user: UserWithRolesRead


class TokenData(BaseModel):
    """
    Internal token payload schema used during JWT decoding.
    """

    sub: str
    exp: Optional[int] = None
    typ: Optional[str] = None