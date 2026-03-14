# from __future__ import annotations

# from datetime import datetime, timedelta, timezone
# from typing import Any, Dict, Optional

# from jose import JWTError, jwt
# from passlib.context import CryptContext

# from app.configurations.config import settings

# pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


# def verify_password(plain_password: str, hashed_password: str) -> bool:
#     """
#     Verify a plaintext password against a stored password hash.
#     """
#     return pwd_context.verify(plain_password, hashed_password)


# def get_password_hash(password: str) -> str:
#     """
#     Hash a password for secure storage.
#     """
#     return pwd_context.hash(password)


# def create_access_token(
#     subject: str,
#     expires_delta: Optional[timedelta] = None,
#     extra_claims: Optional[Dict[str, Any]] = None,
# ) -> str:
#     """
#     Create a signed JWT access token.

#     Args:
#         subject: Usually the user's email.
#         expires_delta: Optional expiry override.
#         extra_claims: Optional claims like role hints or token type.
#     """
#     if expires_delta is None:
#         expires_delta = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)

#     expire = datetime.now(timezone.utc) + expires_delta

#     payload: Dict[str, Any] = {
#         "sub": subject,
#         "exp": expire,
#         "typ": "access",
#     }
#     if extra_claims:
#         payload.update(extra_claims)

#     return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


# def create_refresh_token(
#     subject: str,
#     expires_delta: Optional[timedelta] = None,
#     extra_claims: Optional[Dict[str, Any]] = None,
# ) -> str:
#     """
#     Create a signed JWT refresh token.
#     """
#     if expires_delta is None:
#         expires_delta = timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)

#     expire = datetime.now(timezone.utc) + expires_delta

#     payload: Dict[str, Any] = {
#         "sub": subject,
#         "exp": expire,
#         "typ": "refresh",
#     }
#     if extra_claims:
#         payload.update(extra_claims)

#     return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


# def decode_token(token: str) -> Dict[str, Any]:
#     """
#     Decode and validate a JWT token.

#     Raises:
#         JWTError if decoding or validation fails.
#     """
#     return jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])


from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from jose import JWTError, jwt
from passlib.context import CryptContext

from app.configurations.config import settings

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


# def verify_password(plain_password: str, hashed_password: str) -> bool:
#     return pwd_context.verify(plain_password, hashed_password)


# def get_password_hash(password: str) -> str:
#     return pwd_context.hash(password)

def get_password_hash(password: str) -> str:
    """
    Hash a plain-text password using bcrypt.

    Important:
    bcrypt only supports passwords up to 72 bytes.
    """
    if password is None:
        raise ValueError("Password cannot be None.")

    password = password.strip()

    if not password:
        raise ValueError("Password cannot be empty.")

    if len(password.encode("utf-8")) > 72:
        raise ValueError(
            "Password is too long for bcrypt. It must not exceed 72 bytes."
        )

    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """
    Verify a plain-text password against a bcrypt hash.
    """
    if plain_password is None or hashed_password is None:
        return False

    if len(plain_password.encode("utf-8")) > 72:
        return False

    return pwd_context.verify(plain_password, hashed_password)

def create_access_token(
    subject: str,
    expires_delta: Optional[timedelta] = None,
    extra_claims: Optional[Dict[str, Any]] = None,
) -> str:
    if expires_delta is None:
        expires_delta = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)

    expire = datetime.now(timezone.utc) + expires_delta
    payload: Dict[str, Any] = {"sub": subject, "exp": expire, "typ": "access"}

    if extra_claims:
        payload.update(extra_claims)

    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def create_refresh_token(
    subject: str,
    expires_delta: Optional[timedelta] = None,
    extra_claims: Optional[Dict[str, Any]] = None,
) -> str:
    if expires_delta is None:
        expires_delta = timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)

    expire = datetime.now(timezone.utc) + expires_delta
    payload: Dict[str, Any] = {"sub": subject, "exp": expire, "typ": "refresh"}

    if extra_claims:
        payload.update(extra_claims)

    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def decode_token(token: str) -> Dict[str, Any]:
    return jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])


# ---------------------------------------------------------------------
# OTP HELPERS
# ---------------------------------------------------------------------

def generate_otp(length: int = 6) -> str:
    """
    Generate a numeric OTP.

    Example output:
        '483901'
    """
    if length < 4:
        length = 4
    return "".join(secrets.choice("0123456789") for _ in range(length))


def hash_otp(otp: str) -> str:
    """
    Hash OTP before storing in the database.

    SHA-256 is acceptable here because OTPs are:
    - short-lived
    - single-use
    - not reused as passwords

    Password-style hashing is also possible, but usually unnecessary for
    short-lived OTP challenge rows.
    """
    return hashlib.sha256(otp.encode("utf-8")).hexdigest()


def verify_otp(plain_otp: str, otp_hash: str) -> bool:
    """
    Compare provided OTP to stored hash.
    """
    return hash_otp(plain_otp) == otp_hash


def get_otp_expiry(minutes: Optional[int] = None) -> datetime:
    """
    Compute OTP expiration timestamp in UTC.
    """
    ttl = minutes if minutes is not None else settings.OTP_EXPIRE_MINUTES
    return datetime.now(timezone.utc) + timedelta(minutes=ttl)


def build_token_hint(otp: str) -> str:
    """
    Return masked hint for support/debug display.

    Example:
        12**** if OTP is 123456
    """
    if len(otp) <= 2:
        return "*" * len(otp)
    return otp[:2] + ("*" * (len(otp) - 2))