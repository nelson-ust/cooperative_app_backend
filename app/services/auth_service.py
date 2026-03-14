from __future__ import annotations

import datetime
from typing import Optional

from jose import JWTError

from app.auth.security import (
    build_token_hint,
    create_access_token,
    create_refresh_token,
    decode_token,
    generate_otp,
    get_otp_expiry,
    hash_otp,
    verify_otp,
    verify_password,
)
from app.configurations.config import settings
from app.mail_utils.smtp_util import send_otp_via_best_available_channel
from app.models.all_models import CooperativeIdentifierType
from app.repositories.auth_repository import AuthRepository
from app.schemas.auth_schemas import (
    LoginChallengeResponse,
    LoginRequest,
    OtpVerifyRequest,
    RefreshTokenRequest,
    ResendOtpRequest,
    ResendOtpResponse,
    TokenResponse,
)


class AuthService:
    """
    Service layer for OTP-secured authentication.

    Supported flow
    --------------
    1. User submits identifier (email/phone) + password.
    2. Password is validated.
    3. Existing active OTP challenges for the same user/session context are revoked.
    4. A new OTP is generated, hashed, and stored as a challenge.
    5. OTP is delivered through best available channel (email, then SMS fallback).
    6. User submits challenge_id + OTP.
    7. OTP is validated, single-use enforced, challenge marked used.
    8. Access and refresh tokens are issued.
    """

    def __init__(self, auth_repository: AuthRepository) -> None:
        self.auth_repository = auth_repository

    # ------------------------------------------------------------------
    # HELPERS
    # ------------------------------------------------------------------

    @staticmethod
    def _utcnow() -> datetime.datetime:
        return datetime.datetime.utcnow()

    @staticmethod
    def _normalize_identifier(identifier: str) -> str:
        return identifier.strip()

    @staticmethod
    def _normalize_email(value: str) -> str:
        return value.strip().lower()

    @staticmethod
    def _normalize_phone(value: str) -> str:
        return value.strip()

    def _detect_identifier_type(self, identifier: str) -> CooperativeIdentifierType:
        if "@" in identifier:
            return CooperativeIdentifierType.EMAIL
        return CooperativeIdentifierType.PHONE

    def _resolve_user_from_identifier(
        self,
        identifier: str,
    ):
        """
        Resolve user and normalized identifier context from a submitted login identifier.
        """
        cleaned = self._normalize_identifier(identifier)
        identifier_type = self._detect_identifier_type(cleaned)

        if identifier_type == CooperativeIdentifierType.EMAIL:
            normalized_identifier = self._normalize_email(cleaned)
            user = self.auth_repository.get_user_by_email(normalized_identifier)
        else:
            normalized_identifier = self._normalize_phone(cleaned)
            user = self.auth_repository.get_user_by_phone(normalized_identifier)

        return user, identifier_type, normalized_identifier

    def _validate_user_can_login(self, user) -> None:
        if not user:
            raise ValueError("Invalid login credentials.")

        if not user.is_active:
            raise ValueError("Inactive users cannot log in.")

    # ------------------------------------------------------------------
    # LOGIN: PASSWORD VALIDATION + OTP GENERATION
    # ------------------------------------------------------------------

    def login_with_password(
        self,
        payload: LoginRequest,
        *,
        requested_ip: Optional[str] = None,
        requested_user_agent: Optional[str] = None,
    ) -> LoginChallengeResponse:
        """
        First-factor login:
        - validate identifier/password
        - create OTP challenge
        - send OTP
        """
        user, identifier_type, normalized_identifier = self._resolve_user_from_identifier(
            payload.identifier
        )
        self._validate_user_can_login(user)

        if not verify_password(payload.password, user.password_hash):
            raise ValueError("Invalid login credentials.")

        contributor = self.auth_repository.get_contributor_by_user_id(user.id)
        if not contributor:
            raise ValueError("No contributor profile is linked to this user.")

        # enforce one active challenge per user/session context
        self.auth_repository.revoke_active_challenges_for_user(
            user_id=user.id,
            identifier_type=identifier_type,
            identifier_value=normalized_identifier,
        )

        otp = generate_otp(settings.OTP_LENGTH)
        otp_hash = hash_otp(otp)
        expires_at = get_otp_expiry()

        challenge = self.auth_repository.create_challenge(
            contributor_id=contributor.id,
            user_id=user.id,
            identifier_type=identifier_type,
            identifier_value=normalized_identifier,
            token_hash=otp_hash,
            token_hint=build_token_hint(otp),
            expires_at=expires_at,
            requested_ip=requested_ip,
            requested_user_agent=requested_user_agent,
            max_attempts=settings.OTP_MAX_ATTEMPTS,
        )

        delivery_channel = send_otp_via_best_available_channel(
            email=user.email,
            phone_number=user.phone_number,
            otp=otp,
            expiry_minutes=settings.OTP_EXPIRE_MINUTES,
            app_name=getattr(settings, "APP_NAME", "Cooperative Application"),
        )

        return LoginChallengeResponse(
            message=f"Password validated successfully. OTP has been sent via {delivery_channel}.",
            challenge_id=challenge.id,
            identifier_type=challenge.identifier_type.value,
            identifier_value=challenge.identifier_value,
            expires_at=challenge.expires_at,
        )

    # ------------------------------------------------------------------
    # OTP VERIFICATION
    # ------------------------------------------------------------------

    def verify_login_otp(self, payload: OtpVerifyRequest) -> TokenResponse:
        """
        Second-factor login:
        - validate active challenge
        - check expiry
        - check attempt limit
        - verify OTP
        - mark challenge used
        - issue access/refresh tokens
        """
        challenge = self.auth_repository.get_challenge_by_id(payload.challenge_id)
        if not challenge:
            raise LookupError("OTP challenge was not found.")

        if challenge.status.value != "ACTIVE":
            raise ValueError("This OTP challenge is no longer active.")

        if challenge.used_at is not None:
            raise ValueError("This OTP has already been used.")

        if challenge.revoked_at is not None:
            raise ValueError("This OTP challenge has been revoked.")

        now = self._utcnow()
        expires_at = challenge.expires_at.replace(tzinfo=None) if challenge.expires_at else None
        if expires_at and expires_at < now:
            self.auth_repository.mark_challenge_expired(challenge)
            raise ValueError("OTP has expired.")

        if not verify_otp(payload.otp, challenge.token_hash):
            updated = self.auth_repository.increment_attempt_count(challenge)

            if updated.status.value == "REVOKED":
                raise ValueError(
                    "OTP verification failed. Maximum attempts exceeded; challenge revoked."
                )

            remaining = max((updated.max_attempts or 0) - (updated.attempt_count or 0), 0)
            raise ValueError(f"Invalid OTP. {remaining} attempt(s) remaining.")

        updated_challenge = self.auth_repository.mark_challenge_used(challenge)

        user = updated_challenge.user or self.auth_repository.get_user_by_id(updated_challenge.user_id)
        if not user:
            raise LookupError("Linked user was not found for this OTP challenge.")

        access_token = create_access_token(
            subject=user.email,
            extra_claims={"user_id": user.id},
        )
        refresh_token = create_refresh_token(
            subject=user.email,
            extra_claims={"user_id": user.id},
        )

        return TokenResponse(
            access_token=access_token,
            refresh_token=refresh_token,
            token_type="bearer",
            user_id=user.id,
            email=user.email,
            is_verified=user.is_verified,
            is_superuser=user.is_superuser,
        )

    # ------------------------------------------------------------------
    # REFRESH TOKEN
    # ------------------------------------------------------------------

    def refresh_access_token(self, payload: RefreshTokenRequest) -> TokenResponse:
        """
        Exchange a valid refresh token for a new access token pair.
        """
        try:
            token_payload = decode_token(payload.refresh_token)
        except JWTError as exc:
            raise ValueError("Invalid refresh token.") from exc

        if token_payload.get("typ") != "refresh":
            raise ValueError("Invalid token type for refresh.")

        subject = token_payload.get("sub")
        if not subject:
            raise ValueError("Refresh token subject is missing.")

        user = self.auth_repository.get_user_by_email(subject)
        if not user:
            raise LookupError("User linked to refresh token was not found.")

        if not user.is_active:
            raise ValueError("Inactive users cannot refresh tokens.")

        access_token = create_access_token(
            subject=user.email,
            extra_claims={"user_id": user.id},
        )
        refresh_token = create_refresh_token(
            subject=user.email,
            extra_claims={"user_id": user.id},
        )

        return TokenResponse(
            access_token=access_token,
            refresh_token=refresh_token,
            token_type="bearer",
            user_id=user.id,
            email=user.email,
            is_verified=user.is_verified,
            is_superuser=user.is_superuser,
        )

    # ------------------------------------------------------------------
    # RESEND OTP
    # ------------------------------------------------------------------

    def resend_login_otp(
        self,
        payload: ResendOtpRequest,
        *,
        requested_ip: Optional[str] = None,
        requested_user_agent: Optional[str] = None,
    ) -> ResendOtpResponse:
        """
        Reissue a fresh OTP for an existing challenge context.
        """
        old_challenge = self.auth_repository.get_challenge_by_id(payload.challenge_id)
        if not old_challenge:
            raise LookupError("OTP challenge was not found.")

        user = old_challenge.user or self.auth_repository.get_user_by_id(old_challenge.user_id)
        contributor = old_challenge.contributor
        if not user or not contributor:
            raise LookupError("Linked user/contributor was not found for this challenge.")

        if not user.is_active:
            raise ValueError("Inactive users cannot request OTP resend.")

        created_at = old_challenge.date_created.replace(tzinfo=None)
        elapsed_seconds = (self._utcnow() - created_at).total_seconds()
        if elapsed_seconds < settings.OTP_RESEND_COOLDOWN_SECONDS:
            remaining = int(settings.OTP_RESEND_COOLDOWN_SECONDS - elapsed_seconds)
            raise ValueError(
                f"Please wait {remaining} second(s) before requesting another OTP."
            )

        self.auth_repository.revoke_active_challenges_for_user(
            user_id=user.id,
            identifier_type=old_challenge.identifier_type,
            identifier_value=old_challenge.identifier_value,
        )

        otp = generate_otp(settings.OTP_LENGTH)
        otp_hash = hash_otp(otp)
        expires_at = get_otp_expiry()

        new_challenge = self.auth_repository.create_challenge(
            contributor_id=contributor.id,
            user_id=user.id,
            identifier_type=old_challenge.identifier_type,
            identifier_value=old_challenge.identifier_value,
            token_hash=otp_hash,
            token_hint=build_token_hint(otp),
            expires_at=expires_at,
            requested_ip=requested_ip,
            requested_user_agent=requested_user_agent,
            max_attempts=settings.OTP_MAX_ATTEMPTS,
        )

        delivery_channel = send_otp_via_best_available_channel(
            email=user.email,
            phone_number=user.phone_number,
            otp=otp,
            expiry_minutes=settings.OTP_EXPIRE_MINUTES,
            app_name=getattr(settings, "APP_NAME", "Cooperative Application"),
        )

        return ResendOtpResponse(
            message=f"OTP resent successfully via {delivery_channel}.",
            challenge_id=new_challenge.id,
            identifier_type=new_challenge.identifier_type.value,
            identifier_value=new_challenge.identifier_value,
            expires_at=new_challenge.expires_at,
            delivery_channel=delivery_channel,
        )