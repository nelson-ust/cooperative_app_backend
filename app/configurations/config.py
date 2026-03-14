
# #app/configuarions/looging_config.py
# #app/configuarions/logging_helpers.py


# #app/configuarions/config.py 
# import os
# from functools import lru_cache
# from typing import List, Optional


# def _get_env_bool(name: str, default: bool = False) -> bool:
#     value = os.getenv(name)
#     if value is None:
#         return default
#     return value.strip().lower() in {"1", "true", "yes", "on"}


# def _get_env_int(name: str, default: int) -> int:
#     value = os.getenv(name)
#     if value is None or value.strip() == "":
#         return default
#     return int(value)


# def _get_env_list(name: str, default: Optional[List[str]] = None, sep: str = ",") -> List[str]:
#     value = os.getenv(name)
#     if value is None or value.strip() == "":
#         return default[:] if default else []
#     return [item.strip() for item in value.split(sep) if item.strip()]


# class Settings:
#     """
#     Centralized application configuration.

#     All values are loaded from environment variables with safe defaults for local development.
#     """

#     # =========================================================================
#     # APP SETTINGS
#     # =========================================================================
#     APP_NAME: str = os.getenv("APP_NAME", "Cooperative App")
#     APP_ENV: str = os.getenv("APP_ENV", "development")
#     APP_DEBUG: bool = _get_env_bool("APP_DEBUG", True)
#     APP_VERSION: str = os.getenv("APP_VERSION", "1.0.0")
#     API_V1_PREFIX: str = os.getenv("API_V1_PREFIX", "/api/v1")

#     # =========================================================================
#     # SECURITY / JWT
#     # =========================================================================
#     SECRET_KEY: str = os.getenv("SECRET_KEY", "YOUR_SECRET_KEY_HERE")
#     ALGORITHM: str = os.getenv("ALGORITHM", "HS256")
#     ACCESS_TOKEN_EXPIRE_MINUTES: int = _get_env_int("ACCESS_TOKEN_EXPIRE_MINUTES", 1440)
#     REFRESH_TOKEN_EXPIRE_DAYS: int = _get_env_int("REFRESH_TOKEN_EXPIRE_DAYS", 7)

#     # OTP / 2FA
#     OTP_EXPIRE_MINUTES: int = _get_env_int("OTP_EXPIRE_MINUTES", 10)
#     OTP_LENGTH: int = _get_env_int("OTP_LENGTH", 6)
#     OTP_MAX_ATTEMPTS: int = _get_env_int("OTP_MAX_ATTEMPTS", 5)
#     OTP_RESEND_COOLDOWN_SECONDS: int = _get_env_int("OTP_RESEND_COOLDOWN_SECONDS", 60)
#     OTP_MAX_ATTEMPTS: int = _get_env_int("OTP_MAX_ATTEMPTS", 5)


#     # Password policy
#     PASSWORD_MIN_LENGTH: int = _get_env_int("PASSWORD_MIN_LENGTH", 8)

#     # =========================================================================
#     # DATABASE
#     # =========================================================================
#     POSTGRES_DATABASE_URL: str = (
#         os.getenv("POSTGRES_DATABASE_URL")
#         or os.getenv("DATABASE_URL")
#         or os.getenv("LOCAL_POSTGRES_URL")
#         or "postgresql+psycopg2://postgres:Admin123@localhost/cooperative_db"
#     )

#     DB_ECHO: bool = _get_env_bool("DB_ECHO", False)
#     DB_POOL_SIZE: int = _get_env_int("DB_POOL_SIZE", 20)
#     DB_MAX_OVERFLOW: int = _get_env_int("DB_MAX_OVERFLOW", 10)
#     DB_POOL_TIMEOUT: int = _get_env_int("DB_POOL_TIMEOUT", 30)
#     DB_POOL_RECYCLE: int = _get_env_int("DB_POOL_RECYCLE", 1800)

#     REQUIRE_LOCAL_HOST: bool = _get_env_bool("REQUIRE_LOCAL_HOST", True)

#     # =========================================================================
#     # AWS / S3
#     # =========================================================================
#     AWS_ACCESS_KEY_ID: Optional[str] = os.getenv("AWS_ACCESS_KEY_ID")
#     AWS_SECRET_ACCESS_KEY: Optional[str] = os.getenv("AWS_SECRET_ACCESS_KEY")
#     AWS_DEFAULT_REGION: str = os.getenv("AWS_DEFAULT_REGION", "eu-north-1")
#     AWS_S3_BUCKET_NAME: Optional[str] = os.getenv("AWS_S3_BUCKET_NAME")
#     AWS_S3_ENDPOINT_URL: Optional[str] = os.getenv("AWS_S3_ENDPOINT_URL")

#     # Optional folder prefixes
#     S3_CONTRIBUTION_EVIDENCE_PREFIX: str = os.getenv(
#         "S3_CONTRIBUTION_EVIDENCE_PREFIX", "cooperative/contributions"
#     )
#     S3_LOAN_REPAYMENT_EVIDENCE_PREFIX: str = os.getenv(
#         "S3_LOAN_REPAYMENT_EVIDENCE_PREFIX", "cooperative/loan_repayments"
#     )
#     S3_REQUEST_DOCUMENTS_PREFIX: str = os.getenv(
#         "S3_REQUEST_DOCUMENTS_PREFIX", "cooperative/request_documents"
#     )
#     S3_KYC_DOCUMENTS_PREFIX: str = os.getenv(
#         "S3_KYC_DOCUMENTS_PREFIX", "cooperative/kyc"
#     )

#     # =========================================================================
#     # EMAIL / SMTP
#     # =========================================================================
#     SMTP_SERVER: Optional[str] = os.getenv("SMTP_SERVER")
#     SMTP_PORT: int = _get_env_int("SMTP_PORT", 587)
#     SMTP_USERNAME: Optional[str] = os.getenv("SMTP_USERNAME")
#     SMTP_PASSWORD: Optional[str] = os.getenv("SMTP_PASSWORD")
#     SMTP_USE_TLS: bool = _get_env_bool("SMTP_USE_TLS", True)
#     SMTP_USE_SSL: bool = _get_env_bool("SMTP_USE_SSL", False)
#     DEFAULT_FROM_EMAIL: Optional[str] = os.getenv("DEFAULT_FROM_EMAIL", os.getenv("SMTP_USERNAME"))



#     # OTP_RESEND_COOLDOWN_SECONDS: int = _get_env_int("OTP_RESEND_COOLDOWN_SECONDS", 60)
#     # OTP_MAX_ATTEMPTS: int = _get_env_int("OTP_MAX_ATTEMPTS", 5)

#     # SMS_PROVIDER: Optional[str] = os.getenv("SMS_PROVIDER")
#     # SMS_API_KEY: Optional[str] = os.getenv("SMS_API_KEY")
#     # SMS_SENDER_ID: Optional[str] = os.getenv("SMS_SENDER_ID")

#     # =========================================================================
#     # OPTIONAL SMS / WHATSAPP
#     # =========================================================================
#     SMS_PROVIDER: Optional[str] = os.getenv("SMS_PROVIDER")
#     SMS_API_KEY: Optional[str] = os.getenv("SMS_API_KEY")
#     SMS_SENDER_ID: Optional[str] = os.getenv("SMS_SENDER_ID")
#     WHATSAPP_PROVIDER: Optional[str] = os.getenv("WHATSAPP_PROVIDER")
#     WHATSAPP_API_KEY: Optional[str] = os.getenv("WHATSAPP_API_KEY")

#     # =========================================================================
#     # CORS
#     # =========================================================================
#     BACKEND_CORS_ORIGINS: List[str] = _get_env_list(
#         "BACKEND_CORS_ORIGINS",
#         default=["*"],
#     )

#     # =========================================================================
#     # LOGGING
#     # =========================================================================
#     LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")
#     LOG_DIR: str = os.getenv("LOG_DIR", "logs")
#     LOG_FILE_NAME: str = os.getenv("LOG_FILE_NAME", "cooperative_app.log")

#     # =========================================================================
#     # TIMEZONE / APP DEFAULTS
#     # =========================================================================
#     APP_TIMEZONE: str = os.getenv("APP_TIMEZONE", "Africa/Lagos")
#     DEFAULT_CURRENCY_CODE: str = os.getenv("DEFAULT_CURRENCY_CODE", "NGN")

#     # =========================================================================
#     # PAYMENT GATEWAY
#     # =========================================================================
#     PAYSTACK_SECRET_KEY: Optional[str] = os.getenv("PAYSTACK_SECRET_KEY")
#     PAYSTACK_PUBLIC_KEY: Optional[str] = os.getenv("PAYSTACK_PUBLIC_KEY")
#     PAYSTACK_CALLBACK_URL: Optional[str] = os.getenv("PAYSTACK_CALLBACK_URL")
#     PAYSTACK_WEBHOOK_SECRET: Optional[str] = os.getenv("PAYSTACK_WEBHOOK_SECRET")

#     # =========================================================================
#     # SCHEDULER / BACKGROUND TASKS
#     # =========================================================================
#     ENABLE_SCHEDULER: bool = _get_env_bool("ENABLE_SCHEDULER", False)

#     # =========================================================================
#     # DERIVED HELPERS
#     # =========================================================================
#     @property
#     def database_url(self) -> str:
#         """
#         Normalized SQLAlchemy database URL.
#         Converts old-style postgres:// URLs if present.
#         """
#         url = self.POSTGRES_DATABASE_URL
#         if url.startswith("postgres://"):
#             url = url.replace("postgres://", "postgresql://", 1)
#         return url

#     @property
#     def is_development(self) -> bool:
#         return self.APP_ENV.lower() == "development"

#     @property
#     def is_production(self) -> bool:
#         return self.APP_ENV.lower() == "production"

#     @property
#     def log_file_path(self) -> str:
#         return os.path.join(self.LOG_DIR, self.LOG_FILE_NAME)

#     def validate_critical_settings(self) -> None:
#         """
#         Optional runtime validation for important settings.
#         Call this at startup if you want strict configuration checks.
#         """
#         if not self.SECRET_KEY or self.SECRET_KEY == "YOUR_SECRET_KEY_HERE":
#             if self.is_production:
#                 raise ValueError("SECRET_KEY must be set in production.")

#         if self.is_production and not self.POSTGRES_DATABASE_URL:
#             raise ValueError("POSTGRES_DATABASE_URL must be set in production.")


# @lru_cache
# def get_settings() -> Settings:
#     return Settings()


# settings = get_settings()



"""
app/configurations/config.py

Centralized application settings for the Cooperative App.

Purpose
-------
This module provides a single source of truth for configuration values used
across the application, including:

- application metadata
- JWT/authentication settings
- OTP settings
- database connection settings
- AWS/S3 settings
- SMTP/email settings
- SMS/WhatsApp integration settings
- CORS settings
- logging settings
- payment gateway settings
- scheduler flags

Design Notes
------------
1. The module explicitly loads values from the `.env` file using `python-dotenv`.
   This is important because plain `os.getenv()` only reads environment variables
   that already exist in the process environment.

2. A lightweight `Settings` object is used instead of a Pydantic settings model,
   matching the current structure of your project.

3. `get_settings()` is cached with `lru_cache` so configuration is instantiated
   once and reused throughout the app.

4. Helper functions are provided for booleans, integers, and comma-separated lists
   so environment values are parsed consistently and safely.

Expected .env Example
---------------------
SMTP_SERVER=smtp.office365.com
SMTP_PORT=587
SMTP_USERNAME=workspace@ccfng.org
SMTP_PASSWORD=your_password
SMTP_USE_TLS=true
SMTP_USE_SSL=false
DEFAULT_FROM_EMAIL=workspace@ccfng.org
"""

from __future__ import annotations

import os
from functools import lru_cache
from typing import List, Optional

from dotenv import load_dotenv


# ---------------------------------------------------------------------------
# LOAD ENV FILE
# ---------------------------------------------------------------------------
# Explicitly load variables from `.env` into process environment.
# Without this, os.getenv() will only see variables already exported by shell.
load_dotenv()


# ---------------------------------------------------------------------------
# INTERNAL PARSING HELPERS
# ---------------------------------------------------------------------------

def _clean_env(value: Optional[str], default: Optional[str] = None) -> Optional[str]:
    """
    Normalize raw environment variable string values.

    This helper:
    - falls back to a default when value is missing
    - strips surrounding whitespace
    - strips accidental surrounding single/double quotes

    Args:
        value: Raw environment variable value.
        default: Fallback value if environment variable is missing.

    Returns:
        Cleaned string value or None.
    """
    raw = value if value is not None else default
    if raw is None:
        return None
    return raw.strip().strip('"').strip("'").strip()


def _get_env_bool(name: str, default: bool = False) -> bool:
    """
    Read a boolean environment variable safely.

    Truthy values:
    - 1
    - true
    - yes
    - on

    Args:
        name: Environment variable name.
        default: Fallback boolean value.

    Returns:
        Parsed boolean value.
    """
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _get_env_int(name: str, default: int) -> int:
    """
    Read an integer environment variable safely.

    Args:
        name: Environment variable name.
        default: Fallback integer value.

    Returns:
        Parsed integer value.
    """
    value = os.getenv(name)
    if value is None or value.strip() == "":
        return default
    return int(value)


def _get_env_list(
    name: str,
    default: Optional[List[str]] = None,
    sep: str = ",",
) -> List[str]:
    """
    Read a delimited list from environment variables.

    Example:
        BACKEND_CORS_ORIGINS=http://localhost:3000,https://example.com

    Args:
        name: Environment variable name.
        default: Fallback list if variable is missing/empty.
        sep: Delimiter used in the environment variable.

    Returns:
        A cleaned list of string values.
    """
    value = os.getenv(name)
    if value is None or value.strip() == "":
        return default[:] if default else []
    return [item.strip() for item in value.split(sep) if item.strip()]


# ---------------------------------------------------------------------------
# SETTINGS OBJECT
# ---------------------------------------------------------------------------

class Settings:
    """
    Centralized application configuration.

    All values are loaded from environment variables with safe defaults
    for local development and structured organization for maintainability.
    """

    # =========================================================================
    # APP SETTINGS
    # =========================================================================
    APP_NAME: str = _clean_env(os.getenv("APP_NAME"), "Cooperative App") or "Cooperative App"
    APP_ENV: str = _clean_env(os.getenv("APP_ENV"), "development") or "development"
    APP_DEBUG: bool = _get_env_bool("APP_DEBUG", True)
    APP_VERSION: str = _clean_env(os.getenv("APP_VERSION"), "1.0.0") or "1.0.0"
    API_V1_PREFIX: str = _clean_env(os.getenv("API_V1_PREFIX"), "/api/v1") or "/api/v1"

    # =========================================================================
    # SECURITY / JWT
    # =========================================================================
    SECRET_KEY: str = _clean_env(os.getenv("SECRET_KEY"), "YOUR_SECRET_KEY_HERE") or "YOUR_SECRET_KEY_HERE"
    ALGORITHM: str = _clean_env(os.getenv("ALGORITHM"), "HS256") or "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = _get_env_int("ACCESS_TOKEN_EXPIRE_MINUTES", 1440)
    REFRESH_TOKEN_EXPIRE_DAYS: int = _get_env_int("REFRESH_TOKEN_EXPIRE_DAYS", 7)

    # OTP / 2FA
    OTP_EXPIRE_MINUTES: int = _get_env_int("OTP_EXPIRE_MINUTES", 10)
    OTP_LENGTH: int = _get_env_int("OTP_LENGTH", 6)
    OTP_MAX_ATTEMPTS: int = _get_env_int("OTP_MAX_ATTEMPTS", 5)
    OTP_RESEND_COOLDOWN_SECONDS: int = _get_env_int("OTP_RESEND_COOLDOWN_SECONDS", 60)

    # Password policy
    PASSWORD_MIN_LENGTH: int = _get_env_int("PASSWORD_MIN_LENGTH", 8)

    # =========================================================================
    # DATABASE
    # =========================================================================
    POSTGRES_DATABASE_URL: str = (
        _clean_env(os.getenv("POSTGRES_DATABASE_URL"))
        or _clean_env(os.getenv("DATABASE_URL"))
        or _clean_env(os.getenv("LOCAL_POSTGRES_URL"))
        or "postgresql+psycopg2://postgres:Admin123@localhost/cooperative_db"
    )

    DB_ECHO: bool = _get_env_bool("DB_ECHO", False)
    DB_POOL_SIZE: int = _get_env_int("DB_POOL_SIZE", 20)
    DB_MAX_OVERFLOW: int = _get_env_int("DB_MAX_OVERFLOW", 10)
    DB_POOL_TIMEOUT: int = _get_env_int("DB_POOL_TIMEOUT", 30)
    DB_POOL_RECYCLE: int = _get_env_int("DB_POOL_RECYCLE", 1800)
    REQUIRE_LOCAL_HOST: bool = _get_env_bool("REQUIRE_LOCAL_HOST", True)

    # =========================================================================
    # AWS / S3
    # =========================================================================
    AWS_ACCESS_KEY_ID: Optional[str] = _clean_env(os.getenv("AWS_ACCESS_KEY_ID"))
    AWS_SECRET_ACCESS_KEY: Optional[str] = _clean_env(os.getenv("AWS_SECRET_ACCESS_KEY"))
    AWS_DEFAULT_REGION: str = _clean_env(os.getenv("AWS_DEFAULT_REGION"), "eu-north-1") or "eu-north-1"
    AWS_S3_BUCKET_NAME: Optional[str] = _clean_env(os.getenv("AWS_S3_BUCKET_NAME"))
    AWS_S3_ENDPOINT_URL: Optional[str] = _clean_env(os.getenv("AWS_S3_ENDPOINT_URL"))

    S3_CONTRIBUTION_EVIDENCE_PREFIX: str = (
        _clean_env(os.getenv("S3_CONTRIBUTION_EVIDENCE_PREFIX"), "cooperative/contributions")
        or "cooperative/contributions"
    )
    S3_LOAN_REPAYMENT_EVIDENCE_PREFIX: str = (
        _clean_env(os.getenv("S3_LOAN_REPAYMENT_EVIDENCE_PREFIX"), "cooperative/loan_repayments")
        or "cooperative/loan_repayments"
    )
    S3_REQUEST_DOCUMENTS_PREFIX: str = (
        _clean_env(os.getenv("S3_REQUEST_DOCUMENTS_PREFIX"), "cooperative/request_documents")
        or "cooperative/request_documents"
    )
    S3_KYC_DOCUMENTS_PREFIX: str = (
        _clean_env(os.getenv("S3_KYC_DOCUMENTS_PREFIX"), "cooperative/kyc")
        or "cooperative/kyc"
    )

    # =========================================================================
    # EMAIL / SMTP
    # =========================================================================
    SMTP_SERVER: Optional[str] = _clean_env(os.getenv("SMTP_SERVER"))
    SMTP_PORT: int = _get_env_int("SMTP_PORT", 587)
    SMTP_USERNAME: Optional[str] = _clean_env(os.getenv("SMTP_USERNAME"))
    SMTP_PASSWORD: Optional[str] = _clean_env(os.getenv("SMTP_PASSWORD"))

    SMTP_USE_TLS: bool = _get_env_bool("SMTP_USE_TLS", True)
    SMTP_USE_SSL: bool = _get_env_bool("SMTP_USE_SSL", False)
    SMTP_USE_STARTTLS: bool = _get_env_bool("SMTP_USE_STARTTLS", SMTP_USE_TLS)

    SMTP_TIMEOUT: int = _get_env_int("SMTP_TIMEOUT", 20)
    SMTP_RETRIES: int = _get_env_int("SMTP_RETRIES", 2)
    SMTP_DEBUG: bool = _get_env_bool("SMTP_DEBUG", False)

    DEFAULT_FROM_EMAIL: Optional[str] = (
        _clean_env(os.getenv("DEFAULT_FROM_EMAIL"))
        or _clean_env(os.getenv("FROM_EMAIL"))
        or _clean_env(os.getenv("SMTP_USERNAME"))
    )
    FROM_EMAIL: Optional[str] = (
        _clean_env(os.getenv("FROM_EMAIL"))
        or _clean_env(os.getenv("DEFAULT_FROM_EMAIL"))
        or _clean_env(os.getenv("SMTP_USERNAME"))
    )

    # =========================================================================
    # OPTIONAL SMS / WHATSAPP
    # =========================================================================
    SMS_PROVIDER: Optional[str] = _clean_env(os.getenv("SMS_PROVIDER"))
    SMS_API_KEY: Optional[str] = _clean_env(os.getenv("SMS_API_KEY"))
    SMS_SENDER_ID: Optional[str] = _clean_env(os.getenv("SMS_SENDER_ID"))
    WHATSAPP_PROVIDER: Optional[str] = _clean_env(os.getenv("WHATSAPP_PROVIDER"))
    WHATSAPP_API_KEY: Optional[str] = _clean_env(os.getenv("WHATSAPP_API_KEY"))

    # =========================================================================
    # CORS
    # =========================================================================
    BACKEND_CORS_ORIGINS: List[str] = _get_env_list(
        "BACKEND_CORS_ORIGINS",
        default=["*"],
    )

    # =========================================================================
    # LOGGING
    # =========================================================================
    LOG_LEVEL: str = _clean_env(os.getenv("LOG_LEVEL"), "INFO") or "INFO"
    LOG_DIR: str = _clean_env(os.getenv("LOG_DIR"), "logs") or "logs"
    LOG_FILE_NAME: str = _clean_env(os.getenv("LOG_FILE_NAME"), "cooperative_app.log") or "cooperative_app.log"

    # =========================================================================
    # TIMEZONE / APP DEFAULTS
    # =========================================================================
    APP_TIMEZONE: str = _clean_env(os.getenv("APP_TIMEZONE"), "Africa/Lagos") or "Africa/Lagos"
    DEFAULT_CURRENCY_CODE: str = _clean_env(os.getenv("DEFAULT_CURRENCY_CODE"), "NGN") or "NGN"

    # =========================================================================
    # PAYMENT GATEWAY
    # =========================================================================
    PAYSTACK_SECRET_KEY: Optional[str] = _clean_env(os.getenv("PAYSTACK_SECRET_KEY"))
    PAYSTACK_PUBLIC_KEY: Optional[str] = _clean_env(os.getenv("PAYSTACK_PUBLIC_KEY"))
    PAYSTACK_CALLBACK_URL: Optional[str] = _clean_env(os.getenv("PAYSTACK_CALLBACK_URL"))
    PAYSTACK_WEBHOOK_SECRET: Optional[str] = _clean_env(os.getenv("PAYSTACK_WEBHOOK_SECRET"))

    # =========================================================================
    # SCHEDULER / BACKGROUND TASKS
    # =========================================================================
    ENABLE_SCHEDULER: bool = _get_env_bool("ENABLE_SCHEDULER", False)

    # =========================================================================
    # DERIVED HELPERS
    # =========================================================================
    @property
    def database_url(self) -> str:
        """
        Return a normalized SQLAlchemy database URL.

        This converts legacy `postgres://` URLs to `postgresql://` format,
        which is the preferred form for SQLAlchemy.
        """
        url = self.POSTGRES_DATABASE_URL
        if url.startswith("postgres://"):
            url = url.replace("postgres://", "postgresql://", 1)
        return url

    @property
    def is_development(self) -> bool:
        """
        True when the current environment is development.
        """
        return self.APP_ENV.lower() == "development"

    @property
    def is_production(self) -> bool:
        """
        True when the current environment is production.
        """
        return self.APP_ENV.lower() == "production"

    @property
    def log_file_path(self) -> str:
        """
        Return the full application log file path.
        """
        return os.path.join(self.LOG_DIR, self.LOG_FILE_NAME)

    def validate_critical_settings(self) -> None:
        """
        Validate critical configuration required for safe startup.

        Raises:
            ValueError: If required production settings are missing.
        """
        if not self.SECRET_KEY or self.SECRET_KEY == "YOUR_SECRET_KEY_HERE":
            if self.is_production:
                raise ValueError("SECRET_KEY must be set in production.")

        if self.is_production and not self.POSTGRES_DATABASE_URL:
            raise ValueError("POSTGRES_DATABASE_URL must be set in production.")


@lru_cache
def get_settings() -> Settings:
    """
    Return a cached Settings instance.

    Using caching ensures the settings object is built once and reused,
    preventing repeated environment parsing across the application.
    """
    return Settings()


settings = get_settings()