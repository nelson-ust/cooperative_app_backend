# from __future__ import annotations

# from datetime import datetime
# from typing import Optional

# from pydantic import BaseModel, EmailStr, Field, field_validator


# class LoginRequest(BaseModel):
#     """
#     First-factor login request.

#     The client supplies:
#     - email or phone
#     - password

#     The backend validates password, then creates and sends OTP.
#     """

#     identifier: str = Field(..., min_length=3, max_length=255)
#     password: str = Field(..., min_length=8, max_length=128)

#     @field_validator("identifier")
#     @classmethod
#     def normalize_identifier(cls, value: str) -> str:
#         return value.strip()


# class LoginChallengeResponse(BaseModel):
#     """
#     Response after successful password validation and OTP creation.
#     """

#     message: str
#     challenge_id: int
#     identifier_type: str
#     identifier_value: str
#     expires_at: datetime


# class OtpVerifyRequest(BaseModel):
#     """
#     Second-factor OTP verification request.
#     """

#     challenge_id: int = Field(..., gt=0)
#     otp: str = Field(..., min_length=4, max_length=10)

#     @field_validator("otp")
#     @classmethod
#     def normalize_otp(cls, value: str) -> str:
#         return value.strip()


# class TokenResponse(BaseModel):
#     """
#     JWT response returned after successful OTP verification.
#     """

#     access_token: str
#     refresh_token: str
#     token_type: str = "bearer"
#     user_id: int
#     email: EmailStr
#     is_verified: bool
#     is_superuser: bool


# class RefreshTokenRequest(BaseModel):
#     refresh_token: str


# class AuthMeResponse(BaseModel):
#     id: int
#     email: EmailStr
#     first_name: str
#     last_name: str
#     other_names: Optional[str] = None
#     is_verified: bool
#     is_superuser: bool
#     is_active: bool



from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class LoginRequest(BaseModel):
    """
    First-factor login request.

    The client provides:
    - email or phone number as the identifier
    - password

    The backend validates the password first, then creates and delivers
    an OTP challenge as the second authentication factor.
    """

    identifier: str = Field(
        ...,
        min_length=3,
        max_length=255,
        description="Email address or phone number used for login.",
        examples=["user@example.com", "+2348012345678"],
    )
    password: str = Field(
        ...,
        min_length=8,
        max_length=128,
        description="User account password.",
        examples=["StrongPassword123!"],
    )

    @field_validator("identifier")
    @classmethod
    def normalize_identifier(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Identifier cannot be empty.")
        return cleaned

    @field_validator("password")
    @classmethod
    def normalize_password(cls, value: str) -> str:
        if not value or not value.strip():
            raise ValueError("Password cannot be empty.")
        return value


class LoginChallengeResponse(BaseModel):
    """
    Response returned after successful password validation and OTP generation.

    This does not yet authenticate the user fully. It only confirms that:
    - the first factor succeeded
    - an OTP challenge has been created
    - the user should proceed to OTP verification
    """

    message: str = Field(..., description="Human-readable status message.")
    challenge_id: int = Field(..., gt=0, description="Database ID of the OTP challenge.")
    identifier_type: Literal["EMAIL", "PHONE"] = Field(
        ...,
        description="Resolved identifier type used for the challenge.",
    )
    identifier_value: str = Field(
        ...,
        description="Normalized identifier value used for the challenge.",
    )
    expires_at: datetime = Field(
        ...,
        description="UTC timestamp at which the OTP challenge expires.",
    )


class OtpVerifyRequest(BaseModel):
    """
    Second-factor OTP verification request.

    The client submits:
    - the OTP challenge ID
    - the OTP code received via email or SMS
    """

    challenge_id: int = Field(
        ...,
        gt=0,
        description="Database ID of the OTP challenge to verify.",
    )
    otp: str = Field(
        ...,
        min_length=4,
        max_length=10,
        description="One-time password sent to the user.",
        examples=["483901"],
    )

    @field_validator("otp")
    @classmethod
    def normalize_otp(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("OTP cannot be empty.")
        if not cleaned.isdigit():
            raise ValueError("OTP must contain digits only.")
        return cleaned


class TokenResponse(BaseModel):
    """
    Token response returned after successful OTP verification
    or refresh-token exchange.
    """

    access_token: str = Field(..., description="JWT access token.")
    refresh_token: str = Field(..., description="JWT refresh token.")
    token_type: Literal["bearer"] = Field(
        default="bearer",
        description="Authentication token type.",
    )
    user_id: int = Field(..., gt=0, description="Authenticated user ID.")
    email: EmailStr = Field(..., description="Authenticated user email.")
    is_verified: bool = Field(..., description="Whether the user account is verified.")
    is_superuser: bool = Field(..., description="Whether the user has superuser privileges.")


class RefreshTokenRequest(BaseModel):
    """
    Request payload for access-token refresh.
    """

    refresh_token: str = Field(
        ...,
        min_length=10,
        description="Previously issued JWT refresh token.",
    )

    @field_validator("refresh_token")
    @classmethod
    def validate_refresh_token(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Refresh token cannot be empty.")
        return cleaned


class ResendOtpRequest(BaseModel):
    """
    Request payload for resending an OTP challenge.
    """

    challenge_id: int = Field(
        ...,
        gt=0,
        description="Existing OTP challenge ID for which a new OTP should be issued.",
    )


class ResendOtpResponse(BaseModel):
    """
    Response returned after successful OTP resend.
    """

    message: str = Field(..., description="Human-readable resend status message.")
    challenge_id: int = Field(..., gt=0, description="New OTP challenge ID.")
    identifier_type: Literal["EMAIL", "PHONE"] = Field(
        ...,
        description="Resolved identifier type used for delivery.",
    )
    identifier_value: str = Field(
        ...,
        description="Normalized identifier value used for the OTP challenge.",
    )
    expires_at: datetime = Field(
        ...,
        description="UTC timestamp at which the resent OTP expires.",
    )
    delivery_channel: Literal["EMAIL", "SMS"] = Field(
        ...,
        description="Actual delivery channel used for the OTP.",
    )


class AuthMeResponse(BaseModel):
    """
    Response for returning the currently authenticated user's profile summary.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int = Field(..., gt=0)
    email: EmailStr
    first_name: str = Field(..., min_length=1, max_length=150)
    last_name: str = Field(..., min_length=1, max_length=150)
    other_names: Optional[str] = Field(default=None, max_length=150)
    is_verified: bool
    is_superuser: bool
    is_active: bool


class AuthErrorResponse(BaseModel):
    """
    Optional standard error response schema for auth endpoints.

    This is useful for OpenAPI documentation consistency.
    """

    detail: str