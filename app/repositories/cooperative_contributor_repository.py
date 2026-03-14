# from __future__ import annotations

# """
# Repository for cooperative contributor data access and persistence.

# The repository intentionally avoids committing inside mutation methods. This lets
# service methods group related writes into a single transaction boundary and
# preserve ACID guarantees for database operations.
# """

# import datetime
# from typing import Iterable, List, Optional

# from sqlalchemy import func, select
# from sqlalchemy.orm import Session, selectinload

# from app.models.all_models import (
#     ActionEnum,
#     AuditLog,
#     Bank,
#     CooperativeContributor,
#     CooperativeContributorBankAccount,
#     CooperativeContributorNextOfKin,
#     CooperativeProgram,
#     Currency,
#     Role,
#     User,
#     UserRoleAssociation,
# )


# class CooperativeContributorRepository:
#     """
#     Data-access layer for contributor onboarding and management.
#     """

#     def __init__(self, db: Session) -> None:
#         self.db = db

#     # ------------------------------------------------------------------
#     # TRANSACTION CONTROLS
#     # ------------------------------------------------------------------

#     def commit(self) -> None:
#         """Commit the current SQLAlchemy transaction."""
#         self.db.commit()

#     def rollback(self) -> None:
#         """Rollback the current SQLAlchemy transaction."""
#         self.db.rollback()

#     def flush(self) -> None:
#         """Flush pending statements so generated primary keys become available."""
#         self.db.flush()

#     def refresh(self, instance) -> None:
#         """Refresh an ORM instance from the database."""
#         self.db.refresh(instance)

#     # ------------------------------------------------------------------
#     # LOOKUPS
#     # ------------------------------------------------------------------

#     def get_program_by_id(self, program_id: int) -> Optional[CooperativeProgram]:
#         stmt = (
#             select(CooperativeProgram)
#             .options(selectinload(CooperativeProgram.base_currency))
#             .where(CooperativeProgram.id == program_id)
#         )
#         return self.db.execute(stmt).scalar_one_or_none()

#     def get_currency_by_id(self, currency_id: int) -> Optional[Currency]:
#         stmt = select(Currency).where(Currency.id == currency_id)
#         return self.db.execute(stmt).scalar_one_or_none()

#     def get_bank_by_id(self, bank_id: int) -> Optional[Bank]:
#         stmt = select(Bank).where(Bank.id == bank_id)
#         return self.db.execute(stmt).scalar_one_or_none()

#     def get_role_by_code(self, role_code: str) -> Optional[Role]:
#         stmt = select(Role).where(Role.code == role_code)
#         return self.db.execute(stmt).scalar_one_or_none()

#     def get_role_by_any_code(self, role_codes: Iterable[str]) -> Optional[Role]:
#         normalized_codes = [code for code in role_codes if code]
#         if not normalized_codes:
#             return None
#         stmt = select(Role).where(Role.code.in_(normalized_codes)).order_by(Role.id.asc())
#         return self.db.execute(stmt).scalars().first()

#     def get_user_by_id(self, user_id: int) -> Optional[User]:
#         stmt = select(User).where(User.id == user_id)
#         return self.db.execute(stmt).scalar_one_or_none()

#     def get_user_by_email(self, email: str) -> Optional[User]:
#         stmt = select(User).where(User.email == email)
#         return self.db.execute(stmt).scalar_one_or_none()

#     def get_user_by_phone_number(self, phone_number: str) -> Optional[User]:
#         stmt = select(User).where(User.phone_number == phone_number)
#         return self.db.execute(stmt).scalar_one_or_none()

#     def get_user_roles(self, user_id: int) -> List[Role]:
#         stmt = (
#             select(User)
#             .options(selectinload(User.role_links).selectinload(UserRoleAssociation.role))
#             .where(User.id == user_id)
#         )
#         user = self.db.execute(stmt).scalar_one_or_none()
#         if not user:
#             return []
#         return [link.role for link in user.role_links if link.role is not None]

#     def _contributor_detail_options(self):
#         """Relationship-loading options shared by contributor detail queries."""
#         return (
#             selectinload(CooperativeContributor.program).selectinload(
#                 CooperativeProgram.base_currency
#             ),
#             selectinload(CooperativeContributor.user)
#             .selectinload(User.role_links)
#             .selectinload(UserRoleAssociation.role),
#             selectinload(CooperativeContributor.bank_account).selectinload(
#                 CooperativeContributorBankAccount.bank
#             ),
#             selectinload(CooperativeContributor.next_of_kin),
#         )

#     def get_contributor_by_id(self, contributor_id: int) -> Optional[CooperativeContributor]:
#         stmt = (
#             select(CooperativeContributor)
#             .options(*self._contributor_detail_options())
#             .where(CooperativeContributor.id == contributor_id)
#         )
#         return self.db.execute(stmt).scalar_one_or_none()

#     def get_contributor_by_user_id(self, user_id: int) -> Optional[CooperativeContributor]:
#         stmt = (
#             select(CooperativeContributor)
#             .options(*self._contributor_detail_options())
#             .where(CooperativeContributor.user_id == user_id)
#         )
#         return self.db.execute(stmt).scalar_one_or_none()

#     def get_contributor_by_membership_no(
#         self,
#         *,
#         program_id: int,
#         membership_no: str,
#     ) -> Optional[CooperativeContributor]:
#         stmt = select(CooperativeContributor).where(
#             CooperativeContributor.program_id == program_id,
#             CooperativeContributor.membership_no == membership_no,
#         )
#         return self.db.execute(stmt).scalar_one_or_none()

#     def list_contributors(
#         self,
#         *,
#         program_id: Optional[int] = None,
#         include_inactive: bool = False,
#         skip: int = 0,
#         limit: int = 100,
#     ) -> List[CooperativeContributor]:
#         stmt = select(CooperativeContributor).options(*self._contributor_detail_options())

#         if program_id is not None:
#             stmt = stmt.where(CooperativeContributor.program_id == program_id)
#         if not include_inactive:
#             stmt = stmt.where(CooperativeContributor.is_active.is_(True))

#         stmt = stmt.order_by(CooperativeContributor.date_created.desc()).offset(skip).limit(limit)
#         return list(self.db.execute(stmt).scalars().all())

#     def count_contributors(
#         self,
#         *,
#         program_id: Optional[int] = None,
#         include_inactive: bool = False,
#     ) -> int:
#         stmt = select(func.count(CooperativeContributor.id))
#         if program_id is not None:
#             stmt = stmt.where(CooperativeContributor.program_id == program_id)
#         if not include_inactive:
#             stmt = stmt.where(CooperativeContributor.is_active.is_(True))
#         return int(self.db.execute(stmt).scalar_one())

#     # ------------------------------------------------------------------
#     # CREATE HELPERS
#     # ------------------------------------------------------------------

#     def create_user(
#         self,
#         *,
#         first_name: str,
#         last_name: str,
#         other_names: Optional[str],
#         email: str,
#         phone_number: Optional[str],
#         password_hash: str,
#         is_verified: bool = False,
#         is_superuser: bool = False,
#     ) -> User:
#         user = User(
#             first_name=first_name,
#             last_name=last_name,
#             other_names=other_names,
#             email=email,
#             phone_number=phone_number,
#             password_hash=password_hash,
#             is_verified=is_verified,
#             is_superuser=is_superuser,
#         )
#         self.db.add(user)
#         self.db.flush()
#         return user

#     def assign_role(self, *, user_id: int, role_id: int) -> UserRoleAssociation:
#         stmt = select(UserRoleAssociation).where(
#             UserRoleAssociation.user_id == user_id,
#             UserRoleAssociation.role_id == role_id,
#         )
#         existing = self.db.execute(stmt).scalar_one_or_none()
#         if existing:
#             return existing

#         link = UserRoleAssociation(user_id=user_id, role_id=role_id)
#         self.db.add(link)
#         self.db.flush()
#         return link

#     def create_contributor(
#         self,
#         *,
#         program_id: int,
#         user_id: int,
#         member_type,
#         member_status,
#         membership_class,
#         membership_no: str,
#         joined_on: Optional[datetime.date],
#         organization_staff_code: Optional[str],
#         former_staff_code: Optional[str],
#         employment_start_date: Optional[datetime.date],
#         employment_end_date: Optional[datetime.date],
#         former_department: Optional[str],
#         former_designation: Optional[str],
#         monthly_contribution_amount,
#         address: Optional[str],
#         id_document_type: Optional[str],
#         id_document_number: Optional[str],
#         kyc_document_url: Optional[str],
#         photo_url: Optional[str],
#         signatory_url: Optional[str],
#     ) -> CooperativeContributor:
#         contributor = CooperativeContributor(
#             program_id=program_id,
#             user_id=user_id,
#             member_type=member_type,
#             member_status=member_status,
#             membership_class=membership_class,
#             membership_no=membership_no,
#             joined_on=joined_on,
#             organization_staff_code=organization_staff_code,
#             former_staff_code=former_staff_code,
#             employment_start_date=employment_start_date,
#             employment_end_date=employment_end_date,
#             former_department=former_department,
#             former_designation=former_designation,
#             monthly_contribution_amount=monthly_contribution_amount,
#             address=address,
#             id_document_type=id_document_type,
#             id_document_number=id_document_number,
#             kyc_document_url=kyc_document_url,
#             photo_url=photo_url,
#             signatory_url=signatory_url,
#         )
#         self.db.add(contributor)
#         self.db.flush()
#         return contributor

#     def create_bank_account(
#         self,
#         *,
#         contributor_id: int,
#         bank_id: int,
#         account_name: str,
#         account_number: str,
#         sort_code: Optional[str],
#         iban: Optional[str],
#         swift: Optional[str],
#         is_primary: bool = True,
#     ) -> CooperativeContributorBankAccount:
#         account = CooperativeContributorBankAccount(
#             contributor_id=contributor_id,
#             bank_id=bank_id,
#             account_name=account_name,
#             account_number=account_number,
#             sort_code=sort_code,
#             iban=iban,
#             swift=swift,
#             is_primary=is_primary,
#         )
#         self.db.add(account)
#         self.db.flush()
#         return account

#     def create_next_of_kin(
#         self,
#         *,
#         contributor_id: int,
#         full_name: str,
#         relationship_to_member: Optional[str],
#         phone: Optional[str],
#         email: Optional[str],
#         address: Optional[str],
#     ) -> CooperativeContributorNextOfKin:
#         next_of_kin = CooperativeContributorNextOfKin(
#             contributor_id=contributor_id,
#             full_name=full_name,
#             relationship_to_member=relationship_to_member,
#             phone=phone,
#             email=email,
#             address=address,
#         )
#         self.db.add(next_of_kin)
#         self.db.flush()
#         return next_of_kin

#     def create_audit_log(
#         self,
#         *,
#         user_id: Optional[int],
#         action: ActionEnum,
#         model: str,
#         model_id: int,
#         changes: Optional[str],
#     ) -> AuditLog:
#         audit = AuditLog(
#             user_id=user_id,
#             action=action,
#             model=model,
#             model_id=model_id,
#             changes=changes,
#         )
#         self.db.add(audit)
#         self.db.flush()
#         return audit

#     # ------------------------------------------------------------------
#     # UPDATE HELPERS
#     # ------------------------------------------------------------------

#     def update_user(self, user: User, **kwargs) -> User:
#         for field, value in kwargs.items():
#             # Allow clearing only on selected nullable fields.
#             if field in {"other_names", "phone_number"}:
#                 setattr(user, field, value)
#             elif value is not None:
#                 setattr(user, field, value)

#         if "is_active" in kwargs:
#             user.date_deleted = None if kwargs["is_active"] else datetime.datetime.utcnow()

#         self.db.add(user)
#         self.db.flush()
#         return user

#     def update_contributor(self, contributor: CooperativeContributor, **kwargs) -> CooperativeContributor:
#         for field, value in kwargs.items():
#             setattr(contributor, field, value)

#         if "is_active" in kwargs:
#             contributor.date_deleted = (
#                 None if kwargs["is_active"] else datetime.datetime.utcnow()
#             )

#         self.db.add(contributor)
#         self.db.flush()
#         return contributor

#     def update_bank_account(
#         self,
#         account: CooperativeContributorBankAccount,
#         **kwargs,
#     ) -> CooperativeContributorBankAccount:
#         for field, value in kwargs.items():
#             setattr(account, field, value)
#         self.db.add(account)
#         self.db.flush()
#         return account

#     def update_next_of_kin(
#         self,
#         next_of_kin: CooperativeContributorNextOfKin,
#         **kwargs,
#     ) -> CooperativeContributorNextOfKin:
#         for field, value in kwargs.items():
#             setattr(next_of_kin, field, value)
#         self.db.add(next_of_kin)
#         self.db.flush()
#         return next_of_kin



from __future__ import annotations

"""
repositories/cooperative_contributor_repository.py

Repository for cooperative contributor data access and persistence.

Why this repository exists
--------------------------
This repository centralizes all database reads and writes for the cooperative
contributor domain. It is intentionally designed to be "non-committing" for
mutation operations so that the service layer can control transaction
boundaries and preserve ACID guarantees across multi-step workflows.

Typical workflows supported
---------------------------
- contributor onboarding
- contributor profile updates
- KYC review updates
- bank account maintenance
- next-of-kin maintenance
- Excel migration template support
- bulk contributor migration support
- audit log persistence

Design rules
------------
1. Repository methods do not call commit() during mutations.
2. Repository methods may call flush() so generated primary keys are available.
3. The service layer owns business rules, orchestration, and response shaping.
4. Presigned URL generation belongs in the service/presentation layer, not here.
"""

import datetime
from decimal import Decimal
from typing import Any, Iterable, List, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models.all_models import (
    ActionEnum,
    AuditLog,
    Bank,
    CooperativeContributor,
    CooperativeContributorBankAccount,
    CooperativeContributorNextOfKin,
    CooperativeProgram,
    Currency,
    Role,
    User,
    UserRoleAssociation,
)


class CooperativeContributorRepository:
    """
    Data-access layer for cooperative contributor management.

    Responsibilities
    ----------------
    - read contributor, user, role, bank, currency, and program records
    - create contributor-related records
    - update contributor-related records
    - support idempotent helper operations such as role assignment and upserts
    - provide query helpers needed by onboarding and Excel migration flows

    Notes
    -----
    This class intentionally does not generate presigned S3 URLs. That is a
    service-layer responsibility because it is response-shaping logic rather
    than database persistence logic.
    """

    def __init__(self, db: Session) -> None:
        """
        Initialize the repository with an active SQLAlchemy session.

        Parameters
        ----------
        db:
            SQLAlchemy session injected by the dependency layer.
        """
        self.db = db

    # ------------------------------------------------------------------
    # INTERNAL HELPERS
    # ------------------------------------------------------------------

    @staticmethod
    def _normalize_text(value: Optional[str]) -> Optional[str]:
        """
        Normalize optional text input.

        Behavior
        --------
        - trims leading and trailing whitespace
        - returns None for empty strings
        - returns None if the input itself is None

        Why this helper exists
        ----------------------
        This reduces duplicate-check inconsistencies and avoids persisting
        meaningless blank strings in the database.
        """
        if value is None:
            return None

        cleaned = value.strip()
        return cleaned or None

    # ------------------------------------------------------------------
    # TRANSACTION CONTROLS
    # ------------------------------------------------------------------

    def commit(self) -> None:
        """
        Commit the current SQLAlchemy transaction.

        Notes
        -----
        Usually called by the service layer after a workflow finishes
        successfully.
        """
        self.db.commit()

    def rollback(self) -> None:
        """
        Roll back the current SQLAlchemy transaction.
        """
        self.db.rollback()

    def flush(self) -> None:
        """
        Flush pending SQL statements.

        Why this matters
        ----------------
        Flush makes generated primary keys available immediately without
        ending the current transaction.
        """
        self.db.flush()

    def refresh(self, instance: Any) -> None:
        """
        Refresh an ORM instance from the database.
        """
        self.db.refresh(instance)

    # ------------------------------------------------------------------
    # RELATIONSHIP LOADING
    # ------------------------------------------------------------------

    def _contributor_detail_options(self):
        """
        Relationship-loading options reused across contributor detail queries.

        This keeps contributor reads consistent and avoids repeated query
        construction in multiple methods.
        """
        return (
            selectinload(CooperativeContributor.program).selectinload(
                CooperativeProgram.base_currency
            ),
            selectinload(CooperativeContributor.user)
            .selectinload(User.role_links)
            .selectinload(UserRoleAssociation.role),
            selectinload(CooperativeContributor.bank_account).selectinload(
                CooperativeContributorBankAccount.bank
            ),
            selectinload(CooperativeContributor.next_of_kin),
        )

    # ------------------------------------------------------------------
    # LOOKUP HELPERS
    # ------------------------------------------------------------------

    def get_program_by_id(self, program_id: int) -> Optional[CooperativeProgram]:
        """
        Fetch a cooperative program by id, including base currency.
        """
        stmt = (
            select(CooperativeProgram)
            .options(selectinload(CooperativeProgram.base_currency))
            .where(CooperativeProgram.id == program_id)
        )
        return self.db.execute(stmt).scalar_one_or_none()

    def get_currency_by_id(self, currency_id: int) -> Optional[Currency]:
        """
        Fetch a currency by id.
        """
        stmt = select(Currency).where(Currency.id == currency_id)
        return self.db.execute(stmt).scalar_one_or_none()

    def get_bank_by_id(self, bank_id: int) -> Optional[Bank]:
        """
        Fetch a bank by id.
        """
        stmt = select(Bank).where(Bank.id == bank_id)
        return self.db.execute(stmt).scalar_one_or_none()

    def get_bank_by_name(self, bank_name: str) -> Optional[Bank]:
        """
        Resolve a bank by name using a case-insensitive exact match.

        Why this helper exists
        ----------------------
        Excel bulk migration may provide either:
        - bank_id
        - bank_name

        This helper supports the bank_name flow cleanly.
        """
        normalized = self._normalize_text(bank_name)
        if not normalized:
            return None

        stmt = select(Bank).where(func.lower(Bank.name) == normalized.lower())
        return self.db.execute(stmt).scalar_one_or_none()

    def list_banks(self, *, active_only: bool = True) -> List[Bank]:
        """
        List banks ordered by name.

        Parameters
        ----------
        active_only:
            When True, filters to active banks only if the Bank model exposes
            an ``is_active`` field.

        Returns
        -------
        List[Bank]
            Ordered bank list, useful for template generation and validation.
        """
        stmt = select(Bank)

        # Apply the active filter only when the deployed Bank model supports it.
        if active_only and hasattr(Bank, "is_active"):
            stmt = stmt.where(Bank.is_active.is_(True))

        stmt = stmt.order_by(Bank.name.asc())
        return list(self.db.execute(stmt).scalars().all())

    def get_role_by_code(self, role_code: str) -> Optional[Role]:
        """
        Fetch a role by its exact code.
        """
        normalized = self._normalize_text(role_code)
        if not normalized:
            return None

        stmt = select(Role).where(Role.code == normalized)
        return self.db.execute(stmt).scalar_one_or_none()

    def get_role_by_any_code(self, role_codes: Iterable[str]) -> Optional[Role]:
        """
        Return the first role matching any supplied role code.

        Why this helper exists
        ----------------------
        Some environments may use slightly different role codes for the same
        functional contributor role.
        """
        normalized_codes = [
            code.strip() for code in role_codes if isinstance(code, str) and code.strip()
        ]
        if not normalized_codes:
            return None

        stmt = select(Role).where(Role.code.in_(normalized_codes)).order_by(Role.id.asc())
        return self.db.execute(stmt).scalars().first()

    def get_user_by_id(self, user_id: int) -> Optional[User]:
        """
        Fetch a user by id.
        """
        stmt = select(User).where(User.id == user_id)
        return self.db.execute(stmt).scalar_one_or_none()

    def get_user_by_email(self, email: str) -> Optional[User]:
        """
        Fetch a user by email.

        Notes
        -----
        This is used mainly for friendlier duplicate validation in the
        service layer before the database uniqueness constraint is hit.
        """
        normalized = self._normalize_text(email)
        if not normalized:
            return None

        stmt = select(User).where(User.email == normalized)
        return self.db.execute(stmt).scalar_one_or_none()

    def get_user_by_phone_number(self, phone_number: str) -> Optional[User]:
        """
        Fetch a user by phone number.
        """
        normalized = self._normalize_text(phone_number)
        if not normalized:
            return None

        stmt = select(User).where(User.phone_number == normalized)
        return self.db.execute(stmt).scalar_one_or_none()

    def get_user_roles(self, user_id: int) -> List[Role]:
        """
        Fetch all roles assigned to a user.
        """
        stmt = (
            select(User)
            .options(selectinload(User.role_links).selectinload(UserRoleAssociation.role))
            .where(User.id == user_id)
        )
        user = self.db.execute(stmt).scalar_one_or_none()
        if not user:
            return []

        return [link.role for link in user.role_links if link.role is not None]

    def get_contributor_by_id(self, contributor_id: int) -> Optional[CooperativeContributor]:
        """
        Fetch a contributor by id with commonly needed related records loaded.
        """
        stmt = (
            select(CooperativeContributor)
            .options(*self._contributor_detail_options())
            .where(CooperativeContributor.id == contributor_id)
        )
        return self.db.execute(stmt).scalar_one_or_none()

    def get_contributor_by_user_id(self, user_id: int) -> Optional[CooperativeContributor]:
        """
        Fetch a contributor by linked user id.
        """
        stmt = (
            select(CooperativeContributor)
            .options(*self._contributor_detail_options())
            .where(CooperativeContributor.user_id == user_id)
        )
        return self.db.execute(stmt).scalar_one_or_none()

    def get_contributor_by_membership_no(
        self,
        *,
        program_id: int,
        membership_no: str,
    ) -> Optional[CooperativeContributor]:
        """
        Fetch a contributor by membership number within a program.
        """
        normalized = self._normalize_text(membership_no)
        if not normalized:
            return None

        stmt = select(CooperativeContributor).where(
            CooperativeContributor.program_id == program_id,
            CooperativeContributor.membership_no == normalized,
        )
        return self.db.execute(stmt).scalar_one_or_none()

    def get_bank_account_by_contributor_id(
        self,
        contributor_id: int,
    ) -> Optional[CooperativeContributorBankAccount]:
        """
        Fetch the bank account row linked to a contributor.
        """
        stmt = (
            select(CooperativeContributorBankAccount)
            .options(selectinload(CooperativeContributorBankAccount.bank))
            .where(CooperativeContributorBankAccount.contributor_id == contributor_id)
        )
        return self.db.execute(stmt).scalar_one_or_none()

    def get_next_of_kin_by_contributor_id(
        self,
        contributor_id: int,
    ) -> Optional[CooperativeContributorNextOfKin]:
        """
        Fetch the next-of-kin row linked to a contributor.
        """
        stmt = select(CooperativeContributorNextOfKin).where(
            CooperativeContributorNextOfKin.contributor_id == contributor_id
        )
        return self.db.execute(stmt).scalar_one_or_none()

    def list_contributors(
        self,
        *,
        program_id: Optional[int] = None,
        include_inactive: bool = False,
        skip: int = 0,
        limit: int = 100,
    ) -> List[CooperativeContributor]:
        """
        List contributors with optional program filtering and pagination.
        """
        stmt = select(CooperativeContributor).options(*self._contributor_detail_options())

        if program_id is not None:
            stmt = stmt.where(CooperativeContributor.program_id == program_id)

        if not include_inactive:
            stmt = stmt.where(CooperativeContributor.is_active.is_(True))

        stmt = stmt.order_by(CooperativeContributor.date_created.desc()).offset(skip).limit(limit)
        return list(self.db.execute(stmt).scalars().all())

    def count_contributors(
        self,
        *,
        program_id: Optional[int] = None,
        include_inactive: bool = False,
    ) -> int:
        """
        Count contributors using the same filter rules as list_contributors.
        """
        stmt = select(func.count(CooperativeContributor.id))

        if program_id is not None:
            stmt = stmt.where(CooperativeContributor.program_id == program_id)

        if not include_inactive:
            stmt = stmt.where(CooperativeContributor.is_active.is_(True))

        return int(self.db.execute(stmt).scalar_one())

    # ------------------------------------------------------------------
    # CREATE HELPERS
    # ------------------------------------------------------------------

    def create_user(
        self,
        *,
        first_name: str,
        last_name: str,
        other_names: Optional[str],
        email: str,
        phone_number: Optional[str],
        password_hash: str,
        is_verified: bool = False,
        is_superuser: bool = False,
        is_active: bool = True,
    ) -> User:
        """
        Create a user row and flush immediately.

        Flushing makes ``user.id`` available for linked contributor creation.
        """
        user = User(
            first_name=first_name.strip(),
            last_name=last_name.strip(),
            other_names=self._normalize_text(other_names),
            email=email.strip(),
            phone_number=self._normalize_text(phone_number),
            password_hash=password_hash,
            is_verified=is_verified,
            is_superuser=is_superuser,
            is_active=is_active,
        )
        self.db.add(user)
        self.db.flush()
        return user

    def assign_role(self, *, user_id: int, role_id: int) -> UserRoleAssociation:
        """
        Assign a role to a user idempotently.

        If the role link already exists, the existing row is returned.
        """
        stmt = select(UserRoleAssociation).where(
            UserRoleAssociation.user_id == user_id,
            UserRoleAssociation.role_id == role_id,
        )
        existing = self.db.execute(stmt).scalar_one_or_none()
        if existing:
            return existing

        link = UserRoleAssociation(user_id=user_id, role_id=role_id)
        self.db.add(link)
        self.db.flush()
        return link

    def assign_role_to_user(self, *, user_id: int, role_id: int) -> UserRoleAssociation:
        """
        Compatibility alias for assign_role().
        """
        return self.assign_role(user_id=user_id, role_id=role_id)

    def create_contributor(
        self,
        *,
        program_id: int,
        user_id: int,
        member_type: Any,
        member_status: Any,
        membership_class: Any,
        membership_no: Optional[str],
        joined_on: Optional[datetime.date],
        organization_staff_code: Optional[str],
        former_staff_code: Optional[str],
        employment_start_date: Optional[datetime.date],
        employment_end_date: Optional[datetime.date],
        former_department: Optional[str],
        former_designation: Optional[str],
        monthly_contribution_amount: Optional[Decimal],
        address: Optional[str],
        id_document_type: Optional[str],
        id_document_number: Optional[str],
        kyc_document_url: Optional[str],
        photo_url: Optional[str],
        signatory_url: Optional[str],
        verification_status: Optional[Any] = None,
        kyc_verification_status: Optional[Any] = None,
    ) -> CooperativeContributor:
        """
        Create a contributor row and flush immediately.

        Notes
        -----
        This method accepts both ``verification_status`` and
        ``kyc_verification_status`` so it can adapt to deployments where the
        contributor model uses one name or the other.
        """
        contributor_kwargs = dict(
            program_id=program_id,
            user_id=user_id,
            member_type=member_type,
            member_status=member_status,
            membership_class=membership_class,
            membership_no=self._normalize_text(membership_no),
            joined_on=joined_on,
            organization_staff_code=self._normalize_text(organization_staff_code),
            former_staff_code=self._normalize_text(former_staff_code),
            employment_start_date=employment_start_date,
            employment_end_date=employment_end_date,
            former_department=self._normalize_text(former_department),
            former_designation=self._normalize_text(former_designation),
            monthly_contribution_amount=monthly_contribution_amount,
            address=self._normalize_text(address),
            id_document_type=self._normalize_text(id_document_type),
            id_document_number=self._normalize_text(id_document_number),
            kyc_document_url=self._normalize_text(kyc_document_url),
            photo_url=self._normalize_text(photo_url),
            signatory_url=self._normalize_text(signatory_url),
        )

        if verification_status is not None and hasattr(CooperativeContributor, "verification_status"):
            contributor_kwargs["verification_status"] = verification_status

        if (
            kyc_verification_status is not None
            and hasattr(CooperativeContributor, "kyc_verification_status")
        ):
            contributor_kwargs["kyc_verification_status"] = kyc_verification_status

        contributor = CooperativeContributor(**contributor_kwargs)
        self.db.add(contributor)
        self.db.flush()
        return contributor

    def create_bank_account(
        self,
        *,
        contributor_id: int,
        bank_id: int,
        account_name: str,
        account_number: str,
        sort_code: Optional[str],
        iban: Optional[str],
        swift: Optional[str],
        is_primary: bool = True,
    ) -> CooperativeContributorBankAccount:
        """
        Create a contributor bank account row.
        """
        account = CooperativeContributorBankAccount(
            contributor_id=contributor_id,
            bank_id=bank_id,
            account_name=account_name.strip(),
            account_number=account_number.strip(),
            sort_code=self._normalize_text(sort_code),
            iban=self._normalize_text(iban),
            swift=self._normalize_text(swift),
            is_primary=is_primary,
        )
        self.db.add(account)
        self.db.flush()
        return account

    def create_next_of_kin(
        self,
        *,
        contributor_id: int,
        full_name: str,
        relationship_to_member: Optional[str],
        phone: Optional[str],
        email: Optional[str],
        address: Optional[str],
    ) -> CooperativeContributorNextOfKin:
        """
        Create a contributor next-of-kin row.
        """
        next_of_kin = CooperativeContributorNextOfKin(
            contributor_id=contributor_id,
            full_name=full_name.strip(),
            relationship_to_member=self._normalize_text(relationship_to_member),
            phone=self._normalize_text(phone),
            email=self._normalize_text(email),
            address=self._normalize_text(address),
        )
        self.db.add(next_of_kin)
        self.db.flush()
        return next_of_kin

    def create_audit_log(
        self,
        *,
        user_id: Optional[int],
        action: ActionEnum,
        model: str,
        model_id: int,
        changes: Optional[str],
    ) -> AuditLog:
        """
        Create an audit log row.
        """
        audit = AuditLog(
            user_id=user_id,
            action=action,
            model=model,
            model_id=model_id,
            changes=changes,
        )
        self.db.add(audit)
        self.db.flush()
        return audit

    # ------------------------------------------------------------------
    # UPDATE HELPERS
    # ------------------------------------------------------------------

    def update_user(self, user: User, **kwargs) -> User:
        """
        Update a user row in place.

        Nullable text fields may be explicitly cleared. Other fields ignore
        None values to reduce accidental overwrites.
        """
        for field, value in kwargs.items():
            if field in {"other_names", "phone_number"}:
                if isinstance(value, str):
                    setattr(user, field, self._normalize_text(value))
                else:
                    setattr(user, field, value)
            elif value is not None:
                setattr(user, field, value)

        if "is_active" in kwargs:
            user.date_deleted = None if kwargs["is_active"] else datetime.datetime.utcnow()

        self.db.add(user)
        self.db.flush()
        return user

    def update_contributor(
        self,
        contributor: CooperativeContributor,
        **kwargs,
    ) -> CooperativeContributor:
        """
        Update a contributor row in place.
        """
        text_fields = {
            "membership_no",
            "organization_staff_code",
            "former_staff_code",
            "former_department",
            "former_designation",
            "address",
            "id_document_type",
            "id_document_number",
            "kyc_document_url",
            "photo_url",
            "signatory_url",
        }

        for field, value in kwargs.items():
            if field in text_fields and isinstance(value, str):
                setattr(contributor, field, self._normalize_text(value))
            else:
                setattr(contributor, field, value)

        if "is_active" in kwargs:
            contributor.date_deleted = (
                None if kwargs["is_active"] else datetime.datetime.utcnow()
            )

        self.db.add(contributor)
        self.db.flush()
        return contributor

    def update_bank_account(
        self,
        account: CooperativeContributorBankAccount,
        **kwargs,
    ) -> CooperativeContributorBankAccount:
        """
        Update a contributor bank account row in place.
        """
        text_fields = {"account_name", "account_number", "sort_code", "iban", "swift"}

        for field, value in kwargs.items():
            if field in text_fields and isinstance(value, str):
                setattr(account, field, self._normalize_text(value))
            else:
                setattr(account, field, value)

        self.db.add(account)
        self.db.flush()
        return account

    def update_next_of_kin(
        self,
        next_of_kin: CooperativeContributorNextOfKin,
        **kwargs,
    ) -> CooperativeContributorNextOfKin:
        """
        Update a next-of-kin row in place.
        """
        text_fields = {"full_name", "relationship_to_member", "phone", "email", "address"}

        for field, value in kwargs.items():
            if field in text_fields and isinstance(value, str):
                setattr(next_of_kin, field, self._normalize_text(value))
            else:
                setattr(next_of_kin, field, value)

        self.db.add(next_of_kin)
        self.db.flush()
        return next_of_kin

    # ------------------------------------------------------------------
    # UPSERT HELPERS
    # ------------------------------------------------------------------

    def upsert_bank_account(
        self,
        *,
        contributor_id: int,
        bank_id: int,
        account_name: str,
        account_number: str,
        sort_code: Optional[str] = None,
        iban: Optional[str] = None,
        swift: Optional[str] = None,
        is_primary: bool = True,
    ) -> CooperativeContributorBankAccount:
        """
        Create or update the contributor's bank account row.
        """
        existing = self.get_bank_account_by_contributor_id(contributor_id)

        if existing:
            return self.update_bank_account(
                existing,
                bank_id=bank_id,
                account_name=account_name,
                account_number=account_number,
                sort_code=sort_code,
                iban=iban,
                swift=swift,
                is_primary=is_primary,
            )

        return self.create_bank_account(
            contributor_id=contributor_id,
            bank_id=bank_id,
            account_name=account_name,
            account_number=account_number,
            sort_code=sort_code,
            iban=iban,
            swift=swift,
            is_primary=is_primary,
        )

    def upsert_next_of_kin(
        self,
        *,
        contributor_id: int,
        full_name: str,
        relationship_to_member: Optional[str] = None,
        phone: Optional[str] = None,
        email: Optional[str] = None,
        address: Optional[str] = None,
    ) -> CooperativeContributorNextOfKin:
        """
        Create or update the contributor's next-of-kin row.
        """
        existing = self.get_next_of_kin_by_contributor_id(contributor_id)

        if existing:
            return self.update_next_of_kin(
                existing,
                full_name=full_name,
                relationship_to_member=relationship_to_member,
                phone=phone,
                email=email,
                address=address,
            )

        return self.create_next_of_kin(
            contributor_id=contributor_id,
            full_name=full_name,
            relationship_to_member=relationship_to_member,
            phone=phone,
            email=email,
            address=address,
        )