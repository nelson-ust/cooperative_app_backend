# #app/repositories/auth_repository.py
# from __future__ import annotations

# import datetime
# from typing import Optional

# from sqlalchemy import select
# from sqlalchemy.orm import Session, selectinload

# from app.models.all_models import (
#     CooperativeAccessTokenStatus,
#     CooperativeContributor,
#     CooperativeContributorAccessToken,
#     CooperativeIdentifierType,
#     User,
#     UserRoleAssociation,
# )


# class AuthRepository:
#     """
#     Repository for authentication and OTP challenge persistence.

#     Responsibilities
#     ----------------
#     - fetch users by login identifiers
#     - fetch contributor profile linked to a user
#     - manage OTP challenge lifecycle records
#     - enforce lookup patterns needed by the auth service layer

#     Non-responsibilities
#     --------------------
#     - password verification
#     - OTP generation or hashing
#     - JWT creation
#     - HTTP exception formatting
#     Those belong in the security/service/route layers.
#     """

#     def __init__(self, db: Session) -> None:
#         self.db = db

#     # ------------------------------------------------------------------
#     # INTERNAL HELPERS
#     # ------------------------------------------------------------------

#     @staticmethod
#     def _utcnow() -> datetime.datetime:
#         """
#         Return a naive UTC datetime to match current model defaults.
#         """
#         return datetime.datetime.utcnow()

#     @staticmethod
#     def _normalize_email(email: str) -> str:
#         return email.strip().lower()

#     @staticmethod
#     def _normalize_phone(phone_number: str) -> str:
#         return phone_number.strip()

#     # ------------------------------------------------------------------
#     # USER LOOKUPS
#     # ------------------------------------------------------------------

#     def get_user_by_id(self, user_id: int) -> Optional[User]:
#         """
#         Fetch a user by primary key with role links eagerly loaded.
#         """
#         stmt = (
#             select(User)
#             .options(
#                 selectinload(User.role_links).selectinload(UserRoleAssociation.role)
#             )
#             .where(User.id == user_id)
#         )
#         return self.db.execute(stmt).scalar_one_or_none()

#     def get_user_by_email(self, email: str) -> Optional[User]:
#         """
#         Fetch a user by normalized email with role links eagerly loaded.
#         """
#         normalized_email = self._normalize_email(email)
#         stmt = (
#             select(User)
#             .options(
#                 selectinload(User.role_links).selectinload(UserRoleAssociation.role)
#             )
#             .where(User.email == normalized_email)
#         )
#         return self.db.execute(stmt).scalar_one_or_none()

#     def get_user_by_phone(self, phone_number: str) -> Optional[User]:
#         """
#         Fetch a user by phone number with role links eagerly loaded.
#         """
#         normalized_phone = self._normalize_phone(phone_number)
#         stmt = (
#             select(User)
#             .options(
#                 selectinload(User.role_links).selectinload(UserRoleAssociation.role)
#             )
#             .where(User.phone_number == normalized_phone)
#         )
#         return self.db.execute(stmt).scalar_one_or_none()

#     # ------------------------------------------------------------------
#     # CONTRIBUTOR LOOKUPS
#     # ------------------------------------------------------------------

#     def get_contributor_by_user_id(self, user_id: int) -> Optional[CooperativeContributor]:
#         """
#         Fetch the contributor profile linked to a given user.
#         """
#         stmt = (
#             select(CooperativeContributor)
#             .options(
#                 selectinload(CooperativeContributor.user),
#                 selectinload(CooperativeContributor.program),
#             )
#             .where(CooperativeContributor.user_id == user_id)
#         )
#         return self.db.execute(stmt).scalar_one_or_none()

#     # ------------------------------------------------------------------
#     # OTP CHALLENGE LOOKUPS
#     # ------------------------------------------------------------------

#     def get_challenge_by_id(
#         self,
#         challenge_id: int,
#     ) -> Optional[CooperativeContributorAccessToken]:
#         """
#         Fetch a specific OTP challenge by ID.
#         """
#         stmt = (
#             select(CooperativeContributorAccessToken)
#             .options(
#                 selectinload(CooperativeContributorAccessToken.user),
#                 selectinload(CooperativeContributorAccessToken.contributor),
#             )
#             .where(CooperativeContributorAccessToken.id == challenge_id)
#         )
#         return self.db.execute(stmt).scalar_one_or_none()

#     def get_active_challenge_for_user(
#         self,
#         *,
#         user_id: int,
#         identifier_type: CooperativeIdentifierType,
#         identifier_value: str,
#     ) -> Optional[CooperativeContributorAccessToken]:
#         """
#         Fetch the most recent active challenge for a user and identifier context.

#         Active means:
#         - status == ACTIVE
#         - not used
#         - not revoked
#         """
#         normalized_identifier = (
#             self._normalize_email(identifier_value)
#             if identifier_type == CooperativeIdentifierType.EMAIL
#             else self._normalize_phone(identifier_value)
#         )

#         stmt = (
#             select(CooperativeContributorAccessToken)
#             .where(
#                 CooperativeContributorAccessToken.user_id == user_id,
#                 CooperativeContributorAccessToken.identifier_type == identifier_type,
#                 CooperativeContributorAccessToken.identifier_value == normalized_identifier,
#                 CooperativeContributorAccessToken.status == CooperativeAccessTokenStatus.ACTIVE,
#                 CooperativeContributorAccessToken.used_at.is_(None),
#                 CooperativeContributorAccessToken.revoked_at.is_(None),
#             )
#             .order_by(CooperativeContributorAccessToken.date_created.desc())
#         )
#         return self.db.execute(stmt).scalar_one_or_none()

#     def get_latest_challenge_for_user(
#         self,
#         *,
#         user_id: int,
#         identifier_type: CooperativeIdentifierType,
#         identifier_value: str,
#     ) -> Optional[CooperativeContributorAccessToken]:
#         """
#         Fetch the latest challenge for a user and identifier context,
#         regardless of status.
#         """
#         normalized_identifier = (
#             self._normalize_email(identifier_value)
#             if identifier_type == CooperativeIdentifierType.EMAIL
#             else self._normalize_phone(identifier_value)
#         )

#         stmt = (
#             select(CooperativeContributorAccessToken)
#             .where(
#                 CooperativeContributorAccessToken.user_id == user_id,
#                 CooperativeContributorAccessToken.identifier_type == identifier_type,
#                 CooperativeContributorAccessToken.identifier_value == normalized_identifier,
#             )
#             .order_by(CooperativeContributorAccessToken.date_created.desc())
#         )
#         return self.db.execute(stmt).scalar_one_or_none()

#     # ------------------------------------------------------------------
#     # OTP CHALLENGE MUTATIONS
#     # ------------------------------------------------------------------

#     def revoke_active_challenges_for_user(
#         self,
#         *,
#         user_id: int,
#         identifier_type: CooperativeIdentifierType,
#         identifier_value: str,
#     ) -> int:
#         """
#         Revoke all currently active challenges for the same user/session context.

#         Returns:
#             number of revoked challenge rows
#         """
#         normalized_identifier = (
#             self._normalize_email(identifier_value)
#             if identifier_type == CooperativeIdentifierType.EMAIL
#             else self._normalize_phone(identifier_value)
#         )

#         stmt = (
#             select(CooperativeContributorAccessToken)
#             .where(
#                 CooperativeContributorAccessToken.user_id == user_id,
#                 CooperativeContributorAccessToken.identifier_type == identifier_type,
#                 CooperativeContributorAccessToken.identifier_value == normalized_identifier,
#                 CooperativeContributorAccessToken.status == CooperativeAccessTokenStatus.ACTIVE,
#                 CooperativeContributorAccessToken.used_at.is_(None),
#                 CooperativeContributorAccessToken.revoked_at.is_(None),
#             )
#         )

#         rows = self.db.execute(stmt).scalars().all()
#         now = self._utcnow()

#         for row in rows:
#             row.status = CooperativeAccessTokenStatus.REVOKED
#             row.revoked_at = now
#             self.db.add(row)

#         self.db.commit()
#         return len(rows)

#     def create_challenge(
#         self,
#         *,
#         contributor_id: int,
#         user_id: int,
#         identifier_type: CooperativeIdentifierType,
#         identifier_value: str,
#         token_hash: str,
#         token_hint: Optional[str],
#         expires_at: datetime.datetime,
#         requested_ip: Optional[str],
#         requested_user_agent: Optional[str],
#         max_attempts: int,
#     ) -> CooperativeContributorAccessToken:
#         """
#         Create and persist a new OTP challenge row.
#         """
#         normalized_identifier = (
#             self._normalize_email(identifier_value)
#             if identifier_type == CooperativeIdentifierType.EMAIL
#             else self._normalize_phone(identifier_value)
#         )

#         challenge = CooperativeContributorAccessToken(
#             contributor_id=contributor_id,
#             user_id=user_id,
#             identifier_type=identifier_type,
#             identifier_value=normalized_identifier,
#             token_hash=token_hash,
#             token_hint=token_hint,
#             status=CooperativeAccessTokenStatus.ACTIVE,
#             expires_at=expires_at,
#             requested_ip=requested_ip,
#             requested_user_agent=requested_user_agent,
#             attempt_count=0,
#             max_attempts=max_attempts,
#             last_attempt_at=None,
#         )

#         self.db.add(challenge)
#         self.db.commit()
#         self.db.refresh(challenge)
#         return challenge

#     def mark_challenge_used(
#         self,
#         challenge: CooperativeContributorAccessToken,
#     ) -> CooperativeContributorAccessToken:
#         """
#         Mark a challenge as successfully consumed.
#         """
#         challenge.status = CooperativeAccessTokenStatus.USED
#         challenge.used_at = self._utcnow()
#         self.db.add(challenge)
#         self.db.commit()
#         self.db.refresh(challenge)
#         return challenge

#     def mark_challenge_expired(
#         self,
#         challenge: CooperativeContributorAccessToken,
#     ) -> CooperativeContributorAccessToken:
#         """
#         Mark a challenge as expired.
#         """
#         challenge.status = CooperativeAccessTokenStatus.EXPIRED
#         self.db.add(challenge)
#         self.db.commit()
#         self.db.refresh(challenge)
#         return challenge

#     def mark_challenge_revoked(
#         self,
#         challenge: CooperativeContributorAccessToken,
#     ) -> CooperativeContributorAccessToken:
#         """
#         Explicitly revoke a challenge.
#         """
#         challenge.status = CooperativeAccessTokenStatus.REVOKED
#         challenge.revoked_at = self._utcnow()
#         self.db.add(challenge)
#         self.db.commit()
#         self.db.refresh(challenge)
#         return challenge

#     def increment_attempt_count(
#         self,
#         challenge: CooperativeContributorAccessToken,
#     ) -> CooperativeContributorAccessToken:
#         """
#         Increment OTP verification attempts.

#         If attempt_count reaches max_attempts, the challenge is revoked.
#         """
#         current_attempts = challenge.attempt_count or 0
#         challenge.attempt_count = current_attempts + 1
#         challenge.last_attempt_at = self._utcnow()

#         if challenge.attempt_count >= (challenge.max_attempts or 0):
#             challenge.status = CooperativeAccessTokenStatus.REVOKED
#             challenge.revoked_at = self._utcnow()

#         self.db.add(challenge)
#         self.db.commit()
#         self.db.refresh(challenge)
#         return challenge


from __future__ import annotations

import datetime
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.all_models import (
    CooperativeAccessTokenStatus,
    CooperativeContributor,
    CooperativeContributorAccessToken,
    CooperativeIdentifierType,
    User,
    UserRoleAssociation,
)


class AuthRepository:
    """
    Repository for authentication and OTP challenge persistence.

    Responsibilities
    ----------------
    This repository handles only persistence and retrieval concerns for:
    - user lookups by id, email, and phone number
    - contributor lookup linked to a user
    - OTP challenge creation and lifecycle updates
    - challenge revocation, expiration, usage, and attempt tracking

    Non-responsibilities
    --------------------
    This repository does not perform:
    - password verification
    - OTP generation
    - OTP hash verification
    - JWT access/refresh token creation
    - HTTP exception formatting
    Those belong to the security, service, and route layers.

    Notes on OTP attempt handling
    -----------------------------
    The `CooperativeContributorAccessToken` model includes:
    - attempt_count
    - max_attempts
    - last_attempt_at

    These fields are important because an OTP challenge should be considered
    unusable not only when it is USED, REVOKED, or EXPIRED, but also when the
    maximum number of verification attempts has already been reached.

    For that reason:
    - active challenge lookups exclude exhausted challenges
    - every failed attempt updates both `attempt_count` and `last_attempt_at`
    - once `attempt_count >= max_attempts`, the challenge is revoked
    """

    def __init__(self, db: Session) -> None:
        """
        Initialize the repository with an active SQLAlchemy session.
        """
        self.db = db

    # ------------------------------------------------------------------
    # INTERNAL HELPERS
    # ------------------------------------------------------------------

    @staticmethod
    def _utcnow() -> datetime.datetime:
        """
        Return a naive UTC datetime.

        This matches the rest of the current model defaults and avoids mixing
        aware and naive datetimes within the existing application codebase.
        """
        return datetime.datetime.utcnow()

    @staticmethod
    def _normalize_email(email: str) -> str:
        """
        Normalize email identifiers for consistent lookup and storage.
        """
        return email.strip().lower()

    @staticmethod
    def _normalize_phone(phone_number: str) -> str:
        """
        Normalize phone identifiers for consistent lookup and storage.

        This currently performs trimming only. You can later extend it to
        canonicalize formats such as +234..., 080..., etc.
        """
        return phone_number.strip()

    def _normalize_identifier(
        self,
        *,
        identifier_type: CooperativeIdentifierType,
        identifier_value: str,
    ) -> str:
        """
        Normalize an identifier based on its type.

        Args:
            identifier_type: EMAIL or PHONE
            identifier_value: raw identifier submitted by caller

        Returns:
            Normalized identifier string suitable for storage and querying.
        """
        if identifier_type == CooperativeIdentifierType.EMAIL:
            return self._normalize_email(identifier_value)
        return self._normalize_phone(identifier_value)

    def _is_challenge_exhausted(
        self,
        challenge: CooperativeContributorAccessToken,
    ) -> bool:
        """
        Determine whether a challenge has exhausted its allowed verification attempts.

        A challenge is considered exhausted when:
            attempt_count >= max_attempts

        If max_attempts is missing or invalid, this method safely treats the
        challenge as not exhausted.
        """
        max_attempts = challenge.max_attempts or 0
        attempt_count = challenge.attempt_count or 0

        if max_attempts <= 0:
            return False

        return attempt_count >= max_attempts

    def _is_challenge_expired(
        self,
        challenge: CooperativeContributorAccessToken,
    ) -> bool:
        """
        Determine whether a challenge has passed its expiry time.

        Returns:
            True if the current UTC time is later than expires_at.
        """
        if not challenge.expires_at:
            return False

        expires_at = challenge.expires_at
        if expires_at.tzinfo is not None:
            expires_at = expires_at.replace(tzinfo=None)

        return expires_at < self._utcnow()

    def is_challenge_active(
        self,
        challenge: CooperativeContributorAccessToken,
    ) -> bool:
        """
        Determine whether a challenge is still active and eligible for OTP verification.

        A challenge is active only when all of the following are true:
        - status == ACTIVE
        - used_at is None
        - revoked_at is None
        - not expired
        - not exhausted by attempt count
        """
        if challenge.status != CooperativeAccessTokenStatus.ACTIVE:
            return False

        if challenge.used_at is not None:
            return False

        if challenge.revoked_at is not None:
            return False

        if self._is_challenge_expired(challenge):
            return False

        if self._is_challenge_exhausted(challenge):
            return False

        return True

    # ------------------------------------------------------------------
    # USER LOOKUPS
    # ------------------------------------------------------------------

    def get_user_by_id(self, user_id: int) -> Optional[User]:
        """
        Fetch a user by primary key with role links eagerly loaded.

        Eager loading helps avoid repeated lazy-load queries when service code
        needs user roles immediately after authentication.
        """
        stmt = (
            select(User)
            .options(
                selectinload(User.role_links).selectinload(UserRoleAssociation.role)
            )
            .where(User.id == user_id)
        )
        return self.db.execute(stmt).scalar_one_or_none()

    def get_user_by_email(self, email: str) -> Optional[User]:
        """
        Fetch a user by normalized email with role links eagerly loaded.
        """
        normalized_email = self._normalize_email(email)
        stmt = (
            select(User)
            .options(
                selectinload(User.role_links).selectinload(UserRoleAssociation.role)
            )
            .where(User.email == normalized_email)
        )
        return self.db.execute(stmt).scalar_one_or_none()

    def get_user_by_phone(self, phone_number: str) -> Optional[User]:
        """
        Fetch a user by normalized phone number with role links eagerly loaded.
        """
        normalized_phone = self._normalize_phone(phone_number)
        stmt = (
            select(User)
            .options(
                selectinload(User.role_links).selectinload(UserRoleAssociation.role)
            )
            .where(User.phone_number == normalized_phone)
        )
        return self.db.execute(stmt).scalar_one_or_none()

    # ------------------------------------------------------------------
    # CONTRIBUTOR LOOKUPS
    # ------------------------------------------------------------------

    def get_contributor_by_user_id(
        self,
        user_id: int,
    ) -> Optional[CooperativeContributor]:
        """
        Fetch the contributor profile linked to a given user.

        Eager-load the linked user and cooperative program because these are
        commonly needed during login and OTP flows.
        """
        stmt = (
            select(CooperativeContributor)
            .options(
                selectinload(CooperativeContributor.user),
                selectinload(CooperativeContributor.program),
            )
            .where(CooperativeContributor.user_id == user_id)
        )
        return self.db.execute(stmt).scalar_one_or_none()

    # ------------------------------------------------------------------
    # OTP CHALLENGE LOOKUPS
    # ------------------------------------------------------------------

    def get_challenge_by_id(
        self,
        challenge_id: int,
    ) -> Optional[CooperativeContributorAccessToken]:
        """
        Fetch a specific OTP challenge by ID.

        The linked user and contributor are eagerly loaded because OTP
        verification and resend flows usually need them immediately.
        """
        stmt = (
            select(CooperativeContributorAccessToken)
            .options(
                selectinload(CooperativeContributorAccessToken.user),
                selectinload(CooperativeContributorAccessToken.contributor),
            )
            .where(CooperativeContributorAccessToken.id == challenge_id)
        )
        return self.db.execute(stmt).scalar_one_or_none()

    def get_active_challenge_for_user(
        self,
        *,
        user_id: int,
        identifier_type: CooperativeIdentifierType,
        identifier_value: str,
    ) -> Optional[CooperativeContributorAccessToken]:
        """
        Fetch the most recent active OTP challenge for a user and identifier context.

        Important:
        This method does not merely rely on the database `status` column.
        It also filters out challenges that are:
        - already used
        - already revoked
        - already exhausted by attempt count
        Then it performs a final in-Python active check to exclude expired rows.

        Args:
            user_id: Authenticated user id
            identifier_type: EMAIL or PHONE
            identifier_value: normalized or raw identifier value

        Returns:
            The latest still-active challenge, or None.
        """
        normalized_identifier = self._normalize_identifier(
            identifier_type=identifier_type,
            identifier_value=identifier_value,
        )

        stmt = (
            select(CooperativeContributorAccessToken)
            .options(
                selectinload(CooperativeContributorAccessToken.user),
                selectinload(CooperativeContributorAccessToken.contributor),
            )
            .where(
                CooperativeContributorAccessToken.user_id == user_id,
                CooperativeContributorAccessToken.identifier_type == identifier_type,
                CooperativeContributorAccessToken.identifier_value == normalized_identifier,
                CooperativeContributorAccessToken.status == CooperativeAccessTokenStatus.ACTIVE,
                CooperativeContributorAccessToken.used_at.is_(None),
                CooperativeContributorAccessToken.revoked_at.is_(None),
                CooperativeContributorAccessToken.attempt_count
                < CooperativeContributorAccessToken.max_attempts,
            )
            .order_by(CooperativeContributorAccessToken.date_created.desc())
        )

        rows = self.db.execute(stmt).scalars().all()

        # Return the first truly active row. This final check also excludes
        # rows that may have become logically invalid due to expiry.
        for row in rows:
            if self.is_challenge_active(row):
                return row

        return None

    def get_latest_challenge_for_user(
        self,
        *,
        user_id: int,
        identifier_type: CooperativeIdentifierType,
        identifier_value: str,
    ) -> Optional[CooperativeContributorAccessToken]:
        """
        Fetch the latest OTP challenge for a user and identifier context,
        regardless of status.

        This is useful for resend flows and audit/debug scenarios.
        """
        normalized_identifier = self._normalize_identifier(
            identifier_type=identifier_type,
            identifier_value=identifier_value,
        )

        stmt = (
            select(CooperativeContributorAccessToken)
            .options(
                selectinload(CooperativeContributorAccessToken.user),
                selectinload(CooperativeContributorAccessToken.contributor),
            )
            .where(
                CooperativeContributorAccessToken.user_id == user_id,
                CooperativeContributorAccessToken.identifier_type == identifier_type,
                CooperativeContributorAccessToken.identifier_value == normalized_identifier,
            )
            .order_by(CooperativeContributorAccessToken.date_created.desc())
        )
        return self.db.execute(stmt).scalar_one_or_none()

    # ------------------------------------------------------------------
    # OTP CHALLENGE MUTATIONS
    # ------------------------------------------------------------------

    def revoke_active_challenges_for_user(
        self,
        *,
        user_id: int,
        identifier_type: CooperativeIdentifierType,
        identifier_value: str,
    ) -> int:
        """
        Revoke all currently active challenges for the same user/session context.

        This enforces the business rule that only one active OTP challenge
        should exist per user and identifier context at a time.

        Challenges already used, revoked, expired, or exhausted are ignored.

        Returns:
            Number of rows revoked.
        """
        normalized_identifier = self._normalize_identifier(
            identifier_type=identifier_type,
            identifier_value=identifier_value,
        )

        stmt = (
            select(CooperativeContributorAccessToken)
            .where(
                CooperativeContributorAccessToken.user_id == user_id,
                CooperativeContributorAccessToken.identifier_type == identifier_type,
                CooperativeContributorAccessToken.identifier_value == normalized_identifier,
                CooperativeContributorAccessToken.status == CooperativeAccessTokenStatus.ACTIVE,
                CooperativeContributorAccessToken.used_at.is_(None),
                CooperativeContributorAccessToken.revoked_at.is_(None),
                CooperativeContributorAccessToken.attempt_count
                < CooperativeContributorAccessToken.max_attempts,
            )
        )

        rows = self.db.execute(stmt).scalars().all()
        now = self._utcnow()
        revoked_count = 0

        for row in rows:
            # Even if the row is selected, perform a final logical check.
            if not self.is_challenge_active(row):
                continue

            row.status = CooperativeAccessTokenStatus.REVOKED
            row.revoked_at = now
            self.db.add(row)
            revoked_count += 1

        self.db.commit()
        return revoked_count

    def create_challenge(
        self,
        *,
        contributor_id: int,
        user_id: int,
        identifier_type: CooperativeIdentifierType,
        identifier_value: str,
        token_hash: str,
        token_hint: Optional[str],
        expires_at: datetime.datetime,
        requested_ip: Optional[str],
        requested_user_agent: Optional[str],
        max_attempts: int,
    ) -> CooperativeContributorAccessToken:
        """
        Create and persist a new OTP challenge row.

        Newly created challenges always start with:
        - status = ACTIVE
        - attempt_count = 0
        - last_attempt_at = None

        Args:
            contributor_id: linked contributor id
            user_id: linked user id
            identifier_type: EMAIL or PHONE
            identifier_value: raw or normalized identifier
            token_hash: secure hash of the OTP
            token_hint: masked hint for debugging/audit support
            expires_at: OTP expiry timestamp
            requested_ip: requester IP address
            requested_user_agent: requester user-agent
            max_attempts: allowed OTP verification attempts

        Returns:
            Newly created persisted challenge.
        """
        normalized_identifier = self._normalize_identifier(
            identifier_type=identifier_type,
            identifier_value=identifier_value,
        )

        challenge = CooperativeContributorAccessToken(
            contributor_id=contributor_id,
            user_id=user_id,
            identifier_type=identifier_type,
            identifier_value=normalized_identifier,
            token_hash=token_hash,
            token_hint=token_hint,
            status=CooperativeAccessTokenStatus.ACTIVE,
            expires_at=expires_at,
            requested_ip=requested_ip,
            requested_user_agent=requested_user_agent,
            attempt_count=0,
            max_attempts=max_attempts,
            last_attempt_at=None,
        )

        self.db.add(challenge)
        self.db.commit()
        self.db.refresh(challenge)
        return challenge

    def mark_challenge_used(
        self,
        challenge: CooperativeContributorAccessToken,
    ) -> CooperativeContributorAccessToken:
        """
        Mark a challenge as successfully consumed.

        This makes the OTP permanently single-use.
        """
        challenge.status = CooperativeAccessTokenStatus.USED
        challenge.used_at = self._utcnow()
        self.db.add(challenge)
        self.db.commit()
        self.db.refresh(challenge)
        return challenge

    def mark_challenge_expired(
        self,
        challenge: CooperativeContributorAccessToken,
    ) -> CooperativeContributorAccessToken:
        """
        Mark a challenge as expired.

        This method is typically called by the service layer when it detects
        that the OTP expiry time has passed.
        """
        challenge.status = CooperativeAccessTokenStatus.EXPIRED
        self.db.add(challenge)
        self.db.commit()
        self.db.refresh(challenge)
        return challenge

    def mark_challenge_revoked(
        self,
        challenge: CooperativeContributorAccessToken,
    ) -> CooperativeContributorAccessToken:
        """
        Explicitly revoke a challenge.

        This is used when a challenge must be invalidated before usage, such as:
        - new login request in same context
        - resend OTP flow
        - administrative/security invalidation
        """
        challenge.status = CooperativeAccessTokenStatus.REVOKED
        challenge.revoked_at = self._utcnow()
        self.db.add(challenge)
        self.db.commit()
        self.db.refresh(challenge)
        return challenge

    def increment_attempt_count(
        self,
        challenge: CooperativeContributorAccessToken,
    ) -> CooperativeContributorAccessToken:
        """
        Record a failed OTP verification attempt.

        What this method does
        ---------------------
        - increments `attempt_count`
        - updates `last_attempt_at`
        - automatically revokes the challenge if the number of attempts reaches
          or exceeds `max_attempts`

        Business meaning
        ----------------
        This supports brute-force protection by ensuring that repeated invalid
        OTP guesses eventually invalidate the challenge.

        Returns:
            Updated challenge after persistence.
        """
        now = self._utcnow()

        current_attempts = challenge.attempt_count or 0
        max_attempts = challenge.max_attempts or 0

        challenge.attempt_count = current_attempts + 1
        challenge.last_attempt_at = now

        # Once the challenge reaches or exceeds the allowed attempt ceiling,
        # revoke it immediately so it can no longer be used.
        if max_attempts > 0 and challenge.attempt_count >= max_attempts:
            challenge.status = CooperativeAccessTokenStatus.REVOKED
            challenge.revoked_at = now

        self.db.add(challenge)
        self.db.commit()
        self.db.refresh(challenge)
        return challenge

    def get_remaining_attempts(
        self,
        challenge: CooperativeContributorAccessToken,
    ) -> int:
        """
        Compute how many verification attempts remain for a challenge.

        Returns:
            A non-negative integer.
        """
        max_attempts = challenge.max_attempts or 0
        attempt_count = challenge.attempt_count or 0
        return max(max_attempts - attempt_count, 0)
    


# curl -X 'GET' \
#   'http://0.0.0.0:8000/api/v1/auth/me' \
#   -H 'accept: application/json' \
#   -H 'Authorization: Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJuZWxzb24uYXR0YWhAbGl2ZS5jb20iLCJleHAiOjE3NzMxMzU4MzUsInR5cCI6ImFjY2VzcyIsInVzZXJfaWQiOjF9.A8jYcf5849Aqkc9x0mp6MYflwNFEUXCKOY0SGG-qaqY'