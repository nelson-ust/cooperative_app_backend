#repositories/cooperative_contribution_repository.py
from __future__ import annotations

"""
repositories/cooperative_contribution_repository.py

Persistence repository for Cooperative Contribution Management.

Purpose
-------
This repository centralizes all database-facing operations required by the
Contribution Management Module, including:

1. payroll batch import support
2. bulk contribution creation for selected employee contributors
3. direct contribution submission persistence
4. contribution lookup and update helpers
5. contribution verification and rejection persistence
6. idempotent posting support into:
   - CooperativeWalletTransaction
   - CooperativeMemberLedgerEntry
7. contributor cached balance recomputation queries
8. payment intent initialization persistence
9. manual payment verification / webhook reconciliation persistence
10. employee template/download data for contributors yet to contribute
11. recipient lookup helpers for automatic contribution email notifications
12. notification record persistence in CooperativeNotification
13. audit logging support

Architectural boundaries
------------------------
This repository is intentionally limited to:
- ORM reads
- ORM writes
- relationship-aware queries
- aggregate calculations
- notification row persistence
- audit row persistence

This repository does NOT:
- send emails
- upload files to S3
- call payment gateways
- make authorization decisions
- raise HTTP-specific transport errors

Those responsibilities belong in the service and route layers.
"""

import datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional, Sequence, Tuple

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models.all_models import (
    ActionEnum,
    AuditLog,
    CooperativeContribution,
    CooperativeContributionPayment,
    CooperativeContributionPaymentStatus,
    CooperativeContributionSource,
    CooperativeContributor,
    CooperativeMemberLedgerEntry,
    CooperativeMemberStatus,
    CooperativeMemberType,
    CooperativeMembershipClass,
    CooperativeNotification,
    CooperativeNotificationChannel,
    CooperativeNotificationStatus,
    CooperativePaymentGateway,
    CooperativePaymentPurpose,
    CooperativePaymentVerification,
    CooperativeProgram,
    CooperativeVerificationStatus,
    CooperativeWalletTransaction,
    CooperativeWalletTxType,
    Currency,
    Role,
    User,
    UserRoleAssociation,
)


class CooperativeContributionRepository:
    """
    Repository for cooperative contribution persistence and related financial records.

    Transaction boundary
    --------------------
    Repository methods generally call `flush()` and occasionally `refresh()`
    so newly created rows are immediately available to the service layer.

    They do not call `commit()` automatically for normal business operations.
    The service layer should control transaction boundaries so multiple related
    changes can be committed atomically.
    """

    def __init__(self, db: Session) -> None:
        """
        Initialize the repository.

        Args:
            db: Active SQLAlchemy ORM session.
        """
        self.db = db

    # =========================================================================
    # INTERNAL HELPERS
    # =========================================================================

    @staticmethod
    def _utcnow() -> datetime.datetime:
        """
        Return the current UTC datetime.
        """
        return datetime.datetime.utcnow()

    @staticmethod
    def _d(value: Optional[Decimal | int | float | str]) -> Decimal:
        """
        Normalize numeric-like values to a 2-decimal Decimal.

        Args:
            value: Value to normalize.

        Returns:
            Decimal quantized to 2 decimal places.
        """
        if value is None:
            return Decimal("0.00")
        return Decimal(str(value)).quantize(Decimal("0.01"))

    # =========================================================================
    # PROGRAM / LOOKUP HELPERS
    # =========================================================================

    def get_program(self, program_id: int) -> Optional[CooperativeProgram]:
        """
        Fetch a cooperative program by ID.

        Args:
            program_id: Program primary key.

        Returns:
            CooperativeProgram or None.
        """
        stmt = (
            select(CooperativeProgram)
            .options(selectinload(CooperativeProgram.base_currency))
            .where(CooperativeProgram.id == program_id)
        )
        return self.db.execute(stmt).scalar_one_or_none()

    def get_currency(self, currency_id: int) -> Optional[Currency]:
        """
        Fetch a currency by ID.

        Args:
            currency_id: Currency primary key.

        Returns:
            Currency or None.
        """
        stmt = select(Currency).where(Currency.id == currency_id)
        return self.db.execute(stmt).scalar_one_or_none()

    # =========================================================================
    # USER / ROLE HELPERS
    # =========================================================================

    def get_user_by_id(self, user_id: int) -> Optional[User]:
        """
        Fetch a user by ID with common relationships preloaded.

        Args:
            user_id: User primary key.

        Returns:
            User or None.
        """
        stmt = (
            select(User)
            .options(
                selectinload(User.role_links).selectinload(UserRoleAssociation.role),
                selectinload(User.contributor_profile),
            )
            .where(User.id == user_id)
        )
        return self.db.execute(stmt).scalar_one_or_none()

    def user_has_role(self, user_id: int, role_code: str) -> bool:
        """
        Check whether a user has a given role code.

        Args:
            user_id: User primary key.
            role_code: Role code such as FINANCIAL_SECRETARY.

        Returns:
            True if the user has the role, else False.
        """
        normalized_code = role_code.strip().upper()

        stmt = (
            select(func.count(UserRoleAssociation.id))
            .join(Role, Role.id == UserRoleAssociation.role_id)
            .where(
                UserRoleAssociation.user_id == user_id,
                Role.code == normalized_code,
            )
        )
        count = self.db.execute(stmt).scalar_one()
        return bool(count)

    # =========================================================================
    # CONTRIBUTOR LOOKUPS
    # =========================================================================

    def get_contributor_by_id(
        self,
        contributor_id: int,
        *,
        with_user: bool = True,
        with_program: bool = True,
        with_bank_account: bool = True,
        with_next_of_kin: bool = False,
    ) -> Optional[CooperativeContributor]:
        """
        Fetch a contributor by ID.

        Args:
            contributor_id: Contributor primary key.
            with_user: Whether to eager-load linked user.
            with_program: Whether to eager-load linked program.
            with_bank_account: Whether to eager-load bank account.
            with_next_of_kin: Whether to eager-load next of kin.

        Returns:
            CooperativeContributor or None.
        """
        stmt = select(CooperativeContributor)

        options = []
        if with_user:
            options.append(selectinload(CooperativeContributor.user))
        if with_program:
            options.append(selectinload(CooperativeContributor.program))
        if with_bank_account:
            options.append(selectinload(CooperativeContributor.bank_account))
        if with_next_of_kin:
            options.append(selectinload(CooperativeContributor.next_of_kin))

        if options:
            stmt = stmt.options(*options)

        stmt = stmt.where(CooperativeContributor.id == contributor_id)
        return self.db.execute(stmt).scalar_one_or_none()

    def get_contributor_by_user_id(
        self,
        user_id: int,
        *,
        with_user: bool = True,
        with_program: bool = True,
        with_bank_account: bool = True,
    ) -> Optional[CooperativeContributor]:
        """
        Fetch a contributor by linked user ID.

        Args:
            user_id: Linked user ID.
            with_user: Whether to eager-load linked user.
            with_program: Whether to eager-load program.
            with_bank_account: Whether to eager-load bank account.

        Returns:
            CooperativeContributor or None.
        """
        stmt = select(CooperativeContributor)

        options = []
        if with_user:
            options.append(selectinload(CooperativeContributor.user))
        if with_program:
            options.append(selectinload(CooperativeContributor.program))
        if with_bank_account:
            options.append(selectinload(CooperativeContributor.bank_account))

        if options:
            stmt = stmt.options(*options)

        stmt = stmt.where(CooperativeContributor.user_id == user_id)
        return self.db.execute(stmt).scalar_one_or_none()

    def list_employee_contributors(
        self,
        *,
        program_id: int,
        member_status: Optional[CooperativeMemberStatus] = CooperativeMemberStatus.ACTIVE,
        membership_class: Optional[CooperativeMembershipClass] = None,
        contributor_ids: Optional[Sequence[int]] = None,
        include_inactive_users: bool = False,
    ) -> List[CooperativeContributor]:
        """
        List employee contributors in a program.

        Args:
            program_id: Cooperative program ID.
            member_status: Optional contributor status filter.
            membership_class: Optional membership class filter.
            contributor_ids: Optional subset of contributor IDs.
            include_inactive_users: Whether contributors whose linked users are
                inactive should be included.

        Returns:
            List of matching employee contributors.
        """
        stmt = (
            select(CooperativeContributor)
            .options(
                selectinload(CooperativeContributor.user),
                selectinload(CooperativeContributor.program),
            )
            .join(User, User.id == CooperativeContributor.user_id)
            .where(
                CooperativeContributor.program_id == program_id,
                CooperativeContributor.member_type == CooperativeMemberType.EMPLOYEE,
            )
            .order_by(CooperativeContributor.membership_no.asc())
        )

        if member_status is not None:
            stmt = stmt.where(CooperativeContributor.member_status == member_status)

        if membership_class is not None:
            stmt = stmt.where(
                CooperativeContributor.membership_class == membership_class
            )

        if contributor_ids:
            stmt = stmt.where(CooperativeContributor.id.in_(list(contributor_ids)))

        if not include_inactive_users:
            stmt = stmt.where(User.is_active.is_(True))

        return list(self.db.execute(stmt).scalars().all())

    def list_selected_employee_contributors(
        self,
        *,
        program_id: int,
        contributor_ids: Sequence[int],
        member_status: Optional[CooperativeMemberStatus] = CooperativeMemberStatus.ACTIVE,
        include_inactive_users: bool = False,
    ) -> List[CooperativeContributor]:
        """
        Return only selected employee contributors from a program.

        Args:
            program_id: Cooperative program ID.
            contributor_ids: Selected contributor IDs.
            member_status: Optional status filter.
            include_inactive_users: Whether inactive linked users are allowed.

        Returns:
            Matching employee contributors.
        """
        if not contributor_ids:
            return []

        return self.list_employee_contributors(
            program_id=program_id,
            member_status=member_status,
            contributor_ids=contributor_ids,
            include_inactive_users=include_inactive_users,
        )

    # =========================================================================
    # CONTRIBUTION LOOKUPS
    # =========================================================================

    def get_contribution_by_id(
        self,
        contribution_id: int,
        *,
        with_related: bool = True,
    ) -> Optional[CooperativeContribution]:
        """
        Fetch a contribution by ID.

        Args:
            contribution_id: Contribution primary key.
            with_related: Whether to eager-load related entities.

        Returns:
            CooperativeContribution or None.
        """
        stmt = select(CooperativeContribution)

        if with_related:
            stmt = stmt.options(
                selectinload(CooperativeContribution.program),
                selectinload(CooperativeContribution.contributor).selectinload(
                    CooperativeContributor.user
                ),
                selectinload(CooperativeContribution.currency),
                selectinload(CooperativeContribution.created_by_user),
                selectinload(CooperativeContribution.verified_by_user),
                selectinload(CooperativeContribution.payment_record),
            )

        stmt = stmt.where(CooperativeContribution.id == contribution_id)
        return self.db.execute(stmt).scalar_one_or_none()

    def get_contribution_by_payment_id(
        self,
        payment_id: int,
        *,
        with_related: bool = True,
    ) -> Optional[CooperativeContribution]:
        """
        Fetch a contribution linked to a payment attempt.

        Args:
            payment_id: CooperativeContributionPayment primary key.
            with_related: Whether to eager-load related entities.

        Returns:
            CooperativeContribution or None.
        """
        stmt = (
            select(CooperativeContribution)
            .join(
                CooperativeContributionPayment,
                CooperativeContributionPayment.contribution_id
                == CooperativeContribution.id,
            )
            .where(CooperativeContributionPayment.id == payment_id)
        )

        if with_related:
            stmt = stmt.options(
                selectinload(CooperativeContribution.program),
                selectinload(CooperativeContribution.contributor).selectinload(
                    CooperativeContributor.user
                ),
                selectinload(CooperativeContribution.currency),
                selectinload(CooperativeContribution.created_by_user),
                selectinload(CooperativeContribution.verified_by_user),
                selectinload(CooperativeContribution.payment_record),
            )

        return self.db.execute(stmt).scalar_one_or_none()

    def find_contribution_for_period(
        self,
        contributor_id: int,
        period_start: datetime.date,
    ) -> Optional[CooperativeContribution]:
        """
        Find a contribution for a contributor and contribution period start.

        This matches the uniqueness rule:
            (contributor_id, period_start)

        Args:
            contributor_id: Contributor primary key.
            period_start: Contribution period start date.

        Returns:
            CooperativeContribution or None.
        """
        stmt = select(CooperativeContribution).where(
            CooperativeContribution.contributor_id == contributor_id,
            CooperativeContribution.period_start == period_start,
        )
        return self.db.execute(stmt).scalar_one_or_none()

    def find_contributions_for_period_by_contributors(
        self,
        *,
        contributor_ids: Sequence[int],
        period_start: datetime.date,
    ) -> List[CooperativeContribution]:
        """
        Fetch contributions for a given period across multiple contributors.

        This supports efficient duplicate detection during bulk operations.

        Args:
            contributor_ids: Contributor IDs to inspect.
            period_start: Contribution period start date.

        Returns:
            Matching contribution rows.
        """
        if not contributor_ids:
            return []

        stmt = (
            select(CooperativeContribution)
            .where(
                CooperativeContribution.contributor_id.in_(list(contributor_ids)),
                CooperativeContribution.period_start == period_start,
            )
            .options(
                selectinload(CooperativeContribution.contributor).selectinload(
                    CooperativeContributor.user
                )
            )
        )
        return list(self.db.execute(stmt).scalars().all())

    def list_contributions(
        self,
        *,
        program_id: Optional[int] = None,
        contributor_id: Optional[int] = None,
        status: Optional[CooperativeVerificationStatus] = None,
        source: Optional[CooperativeContributionSource] = None,
        batch_reference: Optional[str] = None,
        bulk_upload_reference: Optional[str] = None,
        payment_date_from: Optional[datetime.date] = None,
        payment_date_to: Optional[datetime.date] = None,
        period_start_from: Optional[datetime.date] = None,
        period_start_to: Optional[datetime.date] = None,
        search_term: Optional[str] = None,
        skip: int = 0,
        limit: int = 100,
    ) -> Tuple[int, List[CooperativeContribution]]:
        """
        List contributions with optional filters.

        Args:
            program_id: Optional program filter.
            contributor_id: Optional contributor filter.
            status: Optional verification status filter.
            source: Optional source filter.
            batch_reference: Optional batch reference filter.
            bulk_upload_reference: Optional upload reference filter.
            payment_date_from: Optional payment date lower bound.
            payment_date_to: Optional payment date upper bound.
            period_start_from: Optional period start lower bound.
            period_start_to: Optional period start upper bound.
            search_term: Optional text search against note/reference fields.
            skip: Pagination offset.
            limit: Pagination limit.

        Returns:
            Tuple of total_count and rows.
        """
        filters = []

        if program_id is not None:
            filters.append(CooperativeContribution.program_id == program_id)
        if contributor_id is not None:
            filters.append(CooperativeContribution.contributor_id == contributor_id)
        if status is not None:
            filters.append(CooperativeContribution.status == status)
        if source is not None:
            filters.append(CooperativeContribution.source == source)
        if batch_reference:
            filters.append(
                CooperativeContribution.batch_reference == batch_reference.strip()
            )
        if bulk_upload_reference:
            filters.append(
                CooperativeContribution.bulk_upload_reference
                == bulk_upload_reference.strip()
            )
        if payment_date_from is not None:
            filters.append(CooperativeContribution.payment_date >= payment_date_from)
        if payment_date_to is not None:
            filters.append(CooperativeContribution.payment_date <= payment_date_to)
        if period_start_from is not None:
            filters.append(CooperativeContribution.period_start >= period_start_from)
        if period_start_to is not None:
            filters.append(CooperativeContribution.period_start <= period_start_to)
        if search_term:
            pattern = f"%{search_term.strip()}%"
            filters.append(
                or_(
                    CooperativeContribution.evidence_note.ilike(pattern),
                    CooperativeContribution.batch_reference.ilike(pattern),
                    CooperativeContribution.bulk_upload_reference.ilike(pattern),
                )
            )

        count_stmt = select(func.count(CooperativeContribution.id))
        if filters:
            count_stmt = count_stmt.where(*filters)

        total = self.db.execute(count_stmt).scalar_one()

        stmt = (
            select(CooperativeContribution)
            .options(
                selectinload(CooperativeContribution.program),
                selectinload(CooperativeContribution.contributor).selectinload(
                    CooperativeContributor.user
                ),
                selectinload(CooperativeContribution.currency),
                selectinload(CooperativeContribution.created_by_user),
                selectinload(CooperativeContribution.verified_by_user),
                selectinload(CooperativeContribution.payment_record),
            )
            .order_by(CooperativeContribution.id.desc())
            .offset(skip)
            .limit(limit)
        )

        if filters:
            stmt = stmt.where(*filters)

        rows = list(self.db.execute(stmt).scalars().all())
        return total, rows

    # =========================================================================
    # CONTRIBUTION CREATION / UPDATE
    # =========================================================================

    def create_contribution(
        self,
        *,
        program_id: int,
        contributor_id: int,
        source: CooperativeContributionSource,
        amount: Decimal,
        period_start: datetime.date,
        period_end: Optional[datetime.date],
        payment_date: Optional[datetime.date],
        currency_id: Optional[int],
        evidence_s3_key: Optional[str],
        evidence_note: Optional[str],
        batch_reference: Optional[str],
        bulk_upload_reference: Optional[str],
        created_by_user_id: Optional[int],
        status: CooperativeVerificationStatus = CooperativeVerificationStatus.PENDING,
    ) -> CooperativeContribution:
        """
        Create a contribution row.

        This method supports:
        - payroll import rows
        - direct contribution rows
        - contribution rows fulfilled from successful payment attempts

        Args:
            program_id: Cooperative program ID.
            contributor_id: Contributor ID.
            source: Contribution source.
            amount: Contribution amount.
            period_start: Contribution period start.
            period_end: Optional contribution period end.
            payment_date: Optional payment date.
            currency_id: Optional currency ID.
            evidence_s3_key: Optional S3 file reference.
            evidence_note: Optional note or narration.
            batch_reference: Optional payroll/admin batch reference.
            bulk_upload_reference: Optional upload reference.
            created_by_user_id: User who created the contribution.
            status: Verification status.

        Returns:
            Newly created contribution row.
        """
        row = CooperativeContribution(
            program_id=program_id,
            contributor_id=contributor_id,
            source=source,
            status=status,
            currency_id=currency_id,
            amount=self._d(amount),
            period_start=period_start,
            period_end=period_end,
            payment_date=payment_date,
            evidence_s3_key=evidence_s3_key,
            evidence_note=evidence_note,
            batch_reference=batch_reference,
            bulk_upload_reference=bulk_upload_reference,
            created_by_user_id=created_by_user_id,
        )
        self.db.add(row)
        self.db.flush()
        self.db.refresh(row)
        return row

    def create_bulk_contributions_for_selected_employees(
        self,
        *,
        program_id: int,
        selected_lines: Sequence[Dict[str, Any]],
        source: CooperativeContributionSource = CooperativeContributionSource.PAYROLL_DEDUCTION,
        created_by_user_id: Optional[int] = None,
        default_currency_id: Optional[int] = None,
        default_batch_reference: Optional[str] = None,
        default_bulk_upload_reference: Optional[str] = None,
        default_status: CooperativeVerificationStatus = CooperativeVerificationStatus.PENDING,
    ) -> List[CooperativeContribution]:
        """
        Create multiple contribution rows for selected employee contributors.

        This method is intentionally low-level and assumes the service has already:
        - validated contributor eligibility
        - checked duplicates
        - normalized input

        Args:
            program_id: Cooperative program ID.
            selected_lines: Normalized line dictionaries.
            source: Default contribution source.
            created_by_user_id: Default creator user ID.
            default_currency_id: Default currency ID.
            default_batch_reference: Default batch reference.
            default_bulk_upload_reference: Default upload reference.
            default_status: Default row status.

        Returns:
            Newly created contribution rows.
        """
        created_rows: List[CooperativeContribution] = []

        for line in selected_lines:
            row = CooperativeContribution(
                program_id=program_id,
                contributor_id=int(line["contributor_id"]),
                source=line.get("source") or source,
                status=line.get("status") or default_status,
                currency_id=line.get("currency_id", default_currency_id),
                amount=self._d(line["amount"]),
                period_start=line["period_start"],
                period_end=line.get("period_end"),
                payment_date=line.get("payment_date"),
                evidence_s3_key=line.get("evidence_s3_key"),
                evidence_note=line.get("evidence_note"),
                batch_reference=line.get("batch_reference", default_batch_reference),
                bulk_upload_reference=line.get(
                    "bulk_upload_reference",
                    default_bulk_upload_reference,
                ),
                created_by_user_id=line.get(
                    "created_by_user_id",
                    created_by_user_id,
                ),
            )
            self.db.add(row)
            created_rows.append(row)

        self.db.flush()

        for row in created_rows:
            self.db.refresh(row)

        return created_rows

    def update_contribution(
        self,
        contribution: CooperativeContribution,
        *,
        source: Optional[CooperativeContributionSource] = None,
        status: Optional[CooperativeVerificationStatus] = None,
        currency_id: Optional[int] = None,
        amount: Optional[Decimal] = None,
        period_start: Optional[datetime.date] = None,
        period_end: Optional[datetime.date] = None,
        payment_date: Optional[datetime.date] = None,
        evidence_s3_key: Optional[str] = None,
        evidence_note: Optional[str] = None,
        batch_reference: Optional[str] = None,
        bulk_upload_reference: Optional[str] = None,
        created_by_user_id: Optional[int] = None,
        verified_by_user_id: Optional[int] = None,
        verified_at: Optional[datetime.datetime] = None,
    ) -> CooperativeContribution:
        """
        Update mutable contribution fields.

        Args:
            contribution: Existing contribution ORM instance.
            source: Optional new source.
            status: Optional new status.
            currency_id: Optional new currency ID.
            amount: Optional new amount.
            period_start: Optional new period start.
            period_end: Optional new period end.
            payment_date: Optional new payment date.
            evidence_s3_key: Optional new evidence file reference.
            evidence_note: Optional new note.
            batch_reference: Optional new batch reference.
            bulk_upload_reference: Optional new upload reference.
            created_by_user_id: Optional new creator user ID.
            verified_by_user_id: Optional verifier user ID.
            verified_at: Optional verification timestamp.

        Returns:
            Updated contribution instance.
        """
        if source is not None:
            contribution.source = source
        if status is not None:
            contribution.status = status
        if currency_id is not None:
            contribution.currency_id = currency_id
        if amount is not None:
            contribution.amount = self._d(amount)
        if period_start is not None:
            contribution.period_start = period_start
        if period_end is not None:
            contribution.period_end = period_end
        if payment_date is not None:
            contribution.payment_date = payment_date
        if evidence_s3_key is not None:
            contribution.evidence_s3_key = evidence_s3_key
        if evidence_note is not None:
            contribution.evidence_note = evidence_note
        if batch_reference is not None:
            contribution.batch_reference = batch_reference
        if bulk_upload_reference is not None:
            contribution.bulk_upload_reference = bulk_upload_reference
        if created_by_user_id is not None:
            contribution.created_by_user_id = created_by_user_id
        if verified_by_user_id is not None:
            contribution.verified_by_user_id = verified_by_user_id
        if verified_at is not None:
            contribution.verified_at = verified_at

        self.db.flush()
        self.db.refresh(contribution)
        return contribution

    def append_contribution_note(
        self,
        contribution: CooperativeContribution,
        note_line: str,
    ) -> CooperativeContribution:
        """
        Append a new line to the contribution evidence note.

        This is useful for recording verifier notes or rejection notes without
        overwriting the original submission note.

        Args:
            contribution: Contribution instance.
            note_line: Line to append.

        Returns:
            Updated contribution.
        """
        existing = (contribution.evidence_note or "").strip()
        new_line = (note_line or "").strip()
        if not new_line:
            return contribution

        contribution.evidence_note = (
            f"{existing}\n{new_line}".strip() if existing else new_line
        )
        self.db.flush()
        self.db.refresh(contribution)
        return contribution

    def mark_contribution_verified(
        self,
        contribution: CooperativeContribution,
        *,
        verified_by_user_id: int,
        verified_at: Optional[datetime.datetime] = None,
    ) -> CooperativeContribution:
        """
        Mark a contribution as verified.

        Args:
            contribution: Contribution instance.
            verified_by_user_id: Verifier user ID.
            verified_at: Optional verification timestamp.

        Returns:
            Updated contribution.
        """
        contribution.status = CooperativeVerificationStatus.VERIFIED
        contribution.verified_by_user_id = verified_by_user_id
        contribution.verified_at = verified_at or self._utcnow()

        self.db.flush()
        self.db.refresh(contribution)
        return contribution

    def mark_contribution_rejected(
        self,
        contribution: CooperativeContribution,
        *,
        verified_by_user_id: int,
        rejection_reason: str,
        verified_at: Optional[datetime.datetime] = None,
    ) -> CooperativeContribution:
        """
        Mark a contribution as rejected.

        Since the model does not have a dedicated `rejection_reason` field,
        the reason is appended into `evidence_note` in a traceable format.

        Args:
            contribution: Contribution instance.
            verified_by_user_id: Reviewer user ID.
            rejection_reason: Human-readable rejection reason.
            verified_at: Optional rejection timestamp.

        Returns:
            Updated contribution.
        """
        contribution.status = CooperativeVerificationStatus.REJECTED
        contribution.verified_by_user_id = verified_by_user_id
        contribution.verified_at = verified_at or self._utcnow()

        reason_line = f"REJECTION_REASON: {rejection_reason.strip()}"
        existing = (contribution.evidence_note or "").strip()
        contribution.evidence_note = (
            f"{existing}\n{reason_line}".strip() if existing else reason_line
        )

        self.db.flush()
        self.db.refresh(contribution)
        return contribution

    # =========================================================================
    # PAYMENT LOOKUPS
    # =========================================================================

    def get_payment_by_id(
        self,
        payment_id: int,
        *,
        with_related: bool = True,
    ) -> Optional[CooperativeContributionPayment]:
        """
        Fetch a contribution payment record by ID.

        Args:
            payment_id: Payment primary key.
            with_related: Whether to eager-load related rows.

        Returns:
            CooperativeContributionPayment or None.
        """
        stmt = select(CooperativeContributionPayment)

        if with_related:
            stmt = stmt.options(
                selectinload(CooperativeContributionPayment.program),
                selectinload(CooperativeContributionPayment.contributor).selectinload(
                    CooperativeContributor.user
                ),
                selectinload(CooperativeContributionPayment.contribution),
                selectinload(CooperativeContributionPayment.currency),
                selectinload(CooperativeContributionPayment.created_by_user),
                selectinload(CooperativeContributionPayment.fulfilled_by_user),
            )

        stmt = stmt.where(CooperativeContributionPayment.id == payment_id)
        return self.db.execute(stmt).scalar_one_or_none()

    def get_payment_by_reference(
        self,
        reference: str,
        *,
        with_related: bool = True,
    ) -> Optional[CooperativeContributionPayment]:
        """
        Fetch a payment attempt by reference.

        Args:
            reference: Unique payment reference.
            with_related: Whether to eager-load related rows.

        Returns:
            CooperativeContributionPayment or None.
        """
        stmt = select(CooperativeContributionPayment)

        if with_related:
            stmt = stmt.options(
                selectinload(CooperativeContributionPayment.program),
                selectinload(CooperativeContributionPayment.contributor).selectinload(
                    CooperativeContributor.user
                ),
                selectinload(CooperativeContributionPayment.contribution),
                selectinload(CooperativeContributionPayment.currency),
                selectinload(CooperativeContributionPayment.created_by_user),
                selectinload(CooperativeContributionPayment.fulfilled_by_user),
            )

        stmt = stmt.where(
            CooperativeContributionPayment.reference == reference.strip()
        )
        return self.db.execute(stmt).scalar_one_or_none()

    def list_payments(
        self,
        *,
        program_id: Optional[int] = None,
        contributor_id: Optional[int] = None,
        contribution_id: Optional[int] = None,
        status: Optional[CooperativeContributionPaymentStatus] = None,
        gateway: Optional[CooperativePaymentGateway] = None,
        source: Optional[CooperativeContributionSource] = None,
        reference: Optional[str] = None,
        payer_email: Optional[str] = None,
        payer_phone: Optional[str] = None,
        skip: int = 0,
        limit: int = 100,
    ) -> Tuple[int, List[CooperativeContributionPayment]]:
        """
        List contribution payment attempts with filters.

        Args:
            program_id: Optional program filter.
            contributor_id: Optional contributor filter.
            contribution_id: Optional linked contribution filter.
            status: Optional payment status filter.
            gateway: Optional gateway filter.
            source: Optional source filter.
            reference: Optional exact reference filter.
            payer_email: Optional payer email filter.
            payer_phone: Optional payer phone filter.
            skip: Pagination offset.
            limit: Pagination limit.

        Returns:
            Tuple of total_count and rows.
        """
        filters = []

        if program_id is not None:
            filters.append(CooperativeContributionPayment.program_id == program_id)
        if contributor_id is not None:
            filters.append(CooperativeContributionPayment.contributor_id == contributor_id)
        if contribution_id is not None:
            filters.append(CooperativeContributionPayment.contribution_id == contribution_id)
        if status is not None:
            filters.append(CooperativeContributionPayment.status == status)
        if gateway is not None:
            filters.append(CooperativeContributionPayment.gateway == gateway)
        if source is not None:
            filters.append(CooperativeContributionPayment.source == source)
        if reference:
            filters.append(CooperativeContributionPayment.reference == reference.strip())
        if payer_email:
            filters.append(CooperativeContributionPayment.payer_email == payer_email.strip())
        if payer_phone:
            filters.append(CooperativeContributionPayment.payer_phone == payer_phone.strip())

        count_stmt = select(func.count(CooperativeContributionPayment.id))
        if filters:
            count_stmt = count_stmt.where(*filters)

        total = self.db.execute(count_stmt).scalar_one()

        stmt = (
            select(CooperativeContributionPayment)
            .options(
                selectinload(CooperativeContributionPayment.program),
                selectinload(CooperativeContributionPayment.contributor).selectinload(
                    CooperativeContributor.user
                ),
                selectinload(CooperativeContributionPayment.contribution),
                selectinload(CooperativeContributionPayment.currency),
                selectinload(CooperativeContributionPayment.created_by_user),
                selectinload(CooperativeContributionPayment.fulfilled_by_user),
            )
            .order_by(CooperativeContributionPayment.id.desc())
            .offset(skip)
            .limit(limit)
        )

        if filters:
            stmt = stmt.where(*filters)

        rows = list(self.db.execute(stmt).scalars().all())
        return total, rows

    # =========================================================================
    # PAYMENT CREATION / UPDATE
    # =========================================================================

    def create_contribution_payment(
        self,
        *,
        program_id: int,
        contributor_id: int,
        gateway: CooperativePaymentGateway,
        reference: str,
        access_code: Optional[str],
        authorization_url: Optional[str],
        gateway_customer_code: Optional[str],
        source: CooperativeContributionSource,
        status: CooperativeContributionPaymentStatus,
        currency_id: Optional[int],
        amount: Decimal,
        amount_paid: Optional[Decimal] = None,
        gateway_amount_paid_subunit: Optional[int] = None,
        period_start: datetime.date,
        period_end: Optional[datetime.date],
        payment_date: Optional[datetime.date],
        evidence_note: Optional[str],
        payer_email: Optional[str],
        payer_phone: Optional[str],
        gateway_status: Optional[str] = None,
        paid_at: Optional[datetime.datetime] = None,
        initialized_at: Optional[datetime.datetime] = None,
        verification_attempted_at: Optional[datetime.datetime] = None,
        verified_at: Optional[datetime.datetime] = None,
        webhook_received_at: Optional[datetime.datetime] = None,
        callback_received_at: Optional[datetime.datetime] = None,
        gateway_response_json: Optional[Dict[str, Any]] = None,
        initialization_payload_json: Optional[Dict[str, Any]] = None,
        metadata_json: Optional[Dict[str, Any]] = None,
        failure_reason: Optional[str] = None,
        created_by_user_id: Optional[int] = None,
        fulfilled_by_user_id: Optional[int] = None,
        contribution_id: Optional[int] = None,
    ) -> CooperativeContributionPayment:
        """
        Create a payment intent / payment attempt row.

        This supports:
        - payment intent initialization
        - tracking callback/webhook status
        - later fulfillment into a real contribution

        Args:
            program_id: Cooperative program ID.
            contributor_id: Contributor ID.
            gateway: Payment gateway.
            reference: Unique payment reference.
            access_code: Optional gateway access code.
            authorization_url: Optional gateway authorization URL.
            gateway_customer_code: Optional gateway customer code.
            source: Payment contribution source.
            status: Payment attempt status.
            currency_id: Optional currency ID.
            amount: Intended amount.
            amount_paid: Optional actual paid amount.
            gateway_amount_paid_subunit: Optional gateway subunit amount.
            period_start: Intended contribution period start.
            period_end: Optional period end.
            payment_date: Optional payment date.
            evidence_note: Optional note.
            payer_email: Optional payer email.
            payer_phone: Optional payer phone.
            gateway_status: Optional gateway status text.
            paid_at: Optional paid timestamp.
            initialized_at: Optional initialized timestamp.
            verification_attempted_at: Optional verification attempt timestamp.
            verified_at: Optional verified timestamp.
            webhook_received_at: Optional webhook timestamp.
            callback_received_at: Optional callback timestamp.
            gateway_response_json: Optional gateway response JSON.
            initialization_payload_json: Optional initialization payload JSON.
            metadata_json: Optional metadata JSON.
            failure_reason: Optional failure reason.
            created_by_user_id: Creator user ID.
            fulfilled_by_user_id: User who fulfilled into a contribution.
            contribution_id: Optional linked contribution ID.

        Returns:
            Newly created payment row.
        """
        row = CooperativeContributionPayment(
            program_id=program_id,
            contributor_id=contributor_id,
            contribution_id=contribution_id,
            gateway=gateway,
            reference=reference,
            access_code=access_code,
            authorization_url=authorization_url,
            gateway_customer_code=gateway_customer_code,
            source=source,
            status=status,
            currency_id=currency_id,
            amount=self._d(amount),
            amount_paid=self._d(amount_paid) if amount_paid is not None else None,
            gateway_amount_paid_subunit=gateway_amount_paid_subunit,
            period_start=period_start,
            period_end=period_end,
            payment_date=payment_date,
            evidence_note=evidence_note,
            payer_email=payer_email,
            payer_phone=payer_phone,
            gateway_status=gateway_status,
            paid_at=paid_at,
            initialized_at=initialized_at or self._utcnow(),
            verification_attempted_at=verification_attempted_at,
            verified_at=verified_at,
            webhook_received_at=webhook_received_at,
            callback_received_at=callback_received_at,
            gateway_response_json=gateway_response_json,
            initialization_payload_json=initialization_payload_json,
            metadata_json=metadata_json,
            failure_reason=failure_reason,
            created_by_user_id=created_by_user_id,
            fulfilled_by_user_id=fulfilled_by_user_id,
        )
        self.db.add(row)
        self.db.flush()
        self.db.refresh(row)
        return row

    def update_payment(
        self,
        payment: CooperativeContributionPayment,
        *,
        contribution_id: Optional[int] = None,
        gateway: Optional[CooperativePaymentGateway] = None,
        reference: Optional[str] = None,
        access_code: Optional[str] = None,
        authorization_url: Optional[str] = None,
        gateway_customer_code: Optional[str] = None,
        source: Optional[CooperativeContributionSource] = None,
        status: Optional[CooperativeContributionPaymentStatus] = None,
        currency_id: Optional[int] = None,
        amount: Optional[Decimal] = None,
        amount_paid: Optional[Decimal] = None,
        gateway_amount_paid_subunit: Optional[int] = None,
        period_start: Optional[datetime.date] = None,
        period_end: Optional[datetime.date] = None,
        payment_date: Optional[datetime.date] = None,
        evidence_note: Optional[str] = None,
        payer_email: Optional[str] = None,
        payer_phone: Optional[str] = None,
        gateway_status: Optional[str] = None,
        paid_at: Optional[datetime.datetime] = None,
        initialized_at: Optional[datetime.datetime] = None,
        verification_attempted_at: Optional[datetime.datetime] = None,
        verified_at: Optional[datetime.datetime] = None,
        webhook_received_at: Optional[datetime.datetime] = None,
        callback_received_at: Optional[datetime.datetime] = None,
        gateway_response_json: Optional[Dict[str, Any]] = None,
        initialization_payload_json: Optional[Dict[str, Any]] = None,
        metadata_json: Optional[Dict[str, Any]] = None,
        failure_reason: Optional[str] = None,
        created_by_user_id: Optional[int] = None,
        fulfilled_by_user_id: Optional[int] = None,
    ) -> CooperativeContributionPayment:
        """
        Update mutable fields on a payment row.

        Args:
            payment: Existing payment instance.
            contribution_id: Optional linked contribution ID.
            gateway: Optional gateway.
            reference: Optional reference.
            access_code: Optional access code.
            authorization_url: Optional authorization URL.
            gateway_customer_code: Optional customer code.
            source: Optional source.
            status: Optional status.
            currency_id: Optional currency ID.
            amount: Optional amount.
            amount_paid: Optional actual amount paid.
            gateway_amount_paid_subunit: Optional gateway amount subunit.
            period_start: Optional period start.
            period_end: Optional period end.
            payment_date: Optional payment date.
            evidence_note: Optional note.
            payer_email: Optional payer email.
            payer_phone: Optional payer phone.
            gateway_status: Optional gateway status.
            paid_at: Optional paid timestamp.
            initialized_at: Optional initialized timestamp.
            verification_attempted_at: Optional verification attempt timestamp.
            verified_at: Optional verified timestamp.
            webhook_received_at: Optional webhook timestamp.
            callback_received_at: Optional callback timestamp.
            gateway_response_json: Optional gateway response JSON.
            initialization_payload_json: Optional initialization payload JSON.
            metadata_json: Optional metadata JSON.
            failure_reason: Optional failure reason.
            created_by_user_id: Optional creator user ID.
            fulfilled_by_user_id: Optional fulfiller user ID.

        Returns:
            Updated payment row.
        """
        if contribution_id is not None:
            payment.contribution_id = contribution_id
        if gateway is not None:
            payment.gateway = gateway
        if reference is not None:
            payment.reference = reference
        if access_code is not None:
            payment.access_code = access_code
        if authorization_url is not None:
            payment.authorization_url = authorization_url
        if gateway_customer_code is not None:
            payment.gateway_customer_code = gateway_customer_code
        if source is not None:
            payment.source = source
        if status is not None:
            payment.status = status
        if currency_id is not None:
            payment.currency_id = currency_id
        if amount is not None:
            payment.amount = self._d(amount)
        if amount_paid is not None:
            payment.amount_paid = self._d(amount_paid)
        if gateway_amount_paid_subunit is not None:
            payment.gateway_amount_paid_subunit = gateway_amount_paid_subunit
        if period_start is not None:
            payment.period_start = period_start
        if period_end is not None:
            payment.period_end = period_end
        if payment_date is not None:
            payment.payment_date = payment_date
        if evidence_note is not None:
            payment.evidence_note = evidence_note
        if payer_email is not None:
            payment.payer_email = payer_email
        if payer_phone is not None:
            payment.payer_phone = payer_phone
        if gateway_status is not None:
            payment.gateway_status = gateway_status
        if paid_at is not None:
            payment.paid_at = paid_at
        if initialized_at is not None:
            payment.initialized_at = initialized_at
        if verification_attempted_at is not None:
            payment.verification_attempted_at = verification_attempted_at
        if verified_at is not None:
            payment.verified_at = verified_at
        if webhook_received_at is not None:
            payment.webhook_received_at = webhook_received_at
        if callback_received_at is not None:
            payment.callback_received_at = callback_received_at
        if gateway_response_json is not None:
            payment.gateway_response_json = gateway_response_json
        if initialization_payload_json is not None:
            payment.initialization_payload_json = initialization_payload_json
        if metadata_json is not None:
            payment.metadata_json = metadata_json
        if failure_reason is not None:
            payment.failure_reason = failure_reason
        if created_by_user_id is not None:
            payment.created_by_user_id = created_by_user_id
        if fulfilled_by_user_id is not None:
            payment.fulfilled_by_user_id = fulfilled_by_user_id

        self.db.flush()
        self.db.refresh(payment)
        return payment

    def update_payment_reconciliation(
        self,
        payment: CooperativeContributionPayment,
        *,
        status: CooperativeContributionPaymentStatus,
        gateway_status: Optional[str],
        amount_paid: Optional[Decimal],
        gateway_amount_paid_subunit: Optional[int],
        payment_date: Optional[datetime.date],
        paid_at: Optional[datetime.datetime] = None,
        verification_attempted_at: Optional[datetime.datetime] = None,
        verified_at: Optional[datetime.datetime] = None,
        webhook_received_at: Optional[datetime.datetime] = None,
        callback_received_at: Optional[datetime.datetime] = None,
        gateway_response_json: Optional[Dict[str, Any]] = None,
        metadata_json: Optional[Dict[str, Any]] = None,
        failure_reason: Optional[str] = None,
        contribution_id: Optional[int] = None,
        fulfilled_by_user_id: Optional[int] = None,
    ) -> CooperativeContributionPayment:
        """
        Update a payment row after manual verification or webhook reconciliation.

        Args:
            payment: Existing payment instance.
            status: New payment status.
            gateway_status: Raw gateway status string.
            amount_paid: Actual paid amount, if known.
            gateway_amount_paid_subunit: Optional subunit amount.
            payment_date: Optional payment date.
            paid_at: Optional paid timestamp.
            verification_attempted_at: Optional verification attempt timestamp.
            verified_at: Optional verified timestamp.
            webhook_received_at: Optional webhook timestamp.
            callback_received_at: Optional callback timestamp.
            gateway_response_json: Optional gateway response payload.
            metadata_json: Optional metadata payload.
            failure_reason: Optional failure reason.
            contribution_id: Optional linked contribution ID.
            fulfilled_by_user_id: Optional fulfiller user ID.

        Returns:
            Updated payment row.
        """
        payment.status = status
        payment.gateway_status = gateway_status
        payment.amount_paid = self._d(amount_paid) if amount_paid is not None else None
        payment.gateway_amount_paid_subunit = gateway_amount_paid_subunit

        if payment_date is not None:
            payment.payment_date = payment_date
        if paid_at is not None:
            payment.paid_at = paid_at
        if verification_attempted_at is not None:
            payment.verification_attempted_at = verification_attempted_at
        if verified_at is not None:
            payment.verified_at = verified_at
        if webhook_received_at is not None:
            payment.webhook_received_at = webhook_received_at
        if callback_received_at is not None:
            payment.callback_received_at = callback_received_at
        if gateway_response_json is not None:
            payment.gateway_response_json = gateway_response_json
        if metadata_json is not None:
            payment.metadata_json = metadata_json
        if failure_reason is not None:
            payment.failure_reason = failure_reason
        if contribution_id is not None:
            payment.contribution_id = contribution_id
        if fulfilled_by_user_id is not None:
            payment.fulfilled_by_user_id = fulfilled_by_user_id

        self.db.flush()
        self.db.refresh(payment)
        return payment

    # =========================================================================
    # PAYMENT VERIFICATION PERSISTENCE
    # =========================================================================

    def create_payment_verification(
        self,
        *,
        program_id: int,
        purpose: CooperativePaymentPurpose,
        verification_status: CooperativeVerificationStatus,
        contributor_id: Optional[int],
        amount: Decimal,
        currency_id: Optional[int],
        payment_reference: Optional[str],
        payment_channel: Optional[str],
        gateway_name: Optional[str],
        gateway_event_id: Optional[str],
        evidence_url: Optional[str],
        note: Optional[str],
        contribution_id: Optional[int],
        loan_repayment_id: Optional[int],
        verified_by_user_id: Optional[int],
        verified_at: Optional[datetime.datetime] = None,
        rejection_reason: Optional[str] = None,
    ) -> CooperativePaymentVerification:
        """
        Create a payment verification record.

        This supports:
        - contribution verification audit trail
        - manual payment verification records
        - webhook reconciliation records
        - rejection records

        Args:
            program_id: Cooperative program ID.
            purpose: Payment purpose.
            verification_status: Verification status.
            contributor_id: Optional contributor ID.
            amount: Verified/reconciled amount.
            currency_id: Optional currency ID.
            payment_reference: Optional payment reference.
            payment_channel: Optional payment channel.
            gateway_name: Optional gateway/provider name.
            gateway_event_id: Optional gateway event ID.
            evidence_url: Optional evidence URL or file reference.
            note: Optional note.
            contribution_id: Optional linked contribution ID.
            loan_repayment_id: Optional linked loan repayment ID.
            verified_by_user_id: Optional verifier user ID.
            verified_at: Optional verification timestamp.
            rejection_reason: Optional rejection reason.

        Returns:
            Newly created payment verification row.
        """
        row = CooperativePaymentVerification(
            program_id=program_id,
            purpose=purpose,
            verification_status=verification_status,
            contributor_id=contributor_id,
            amount=self._d(amount),
            currency_id=currency_id,
            payment_reference=payment_reference,
            payment_channel=payment_channel,
            gateway_name=gateway_name,
            gateway_event_id=gateway_event_id,
            evidence_url=evidence_url,
            note=note,
            contribution_id=contribution_id,
            loan_repayment_id=loan_repayment_id,
            verified_by_user_id=verified_by_user_id,
            verified_at=verified_at or (self._utcnow() if verified_by_user_id else None),
            rejection_reason=rejection_reason,
        )
        self.db.add(row)
        self.db.flush()
        self.db.refresh(row)
        return row

    # =========================================================================
    # POSTING IDEMPOTENCY / WALLET / LEDGER HELPERS
    # =========================================================================

    def find_existing_wallet_post_for_contribution(
        self,
        contribution_id: int,
    ) -> Optional[CooperativeWalletTransaction]:
        """
        Find a wallet transaction previously created from a contribution.

        This supports idempotent posting. If such a row already exists, the
        service should avoid creating another wallet credit.

        Args:
            contribution_id: Contribution primary key.

        Returns:
            Matching wallet transaction or None.
        """
        stmt = select(CooperativeWalletTransaction).where(
            CooperativeWalletTransaction.reference_table == "cooperative_contributions",
            CooperativeWalletTransaction.reference_id == contribution_id,
            CooperativeWalletTransaction.tx_type
            == CooperativeWalletTxType.CONTRIBUTION_CREDIT,
        )
        return self.db.execute(stmt).scalar_one_or_none()

    def find_existing_ledger_post_for_contribution(
        self,
        contribution_id: int,
    ) -> Optional[CooperativeMemberLedgerEntry]:
        """
        Find a member ledger entry previously created from a contribution.

        This supports idempotent posting.

        Args:
            contribution_id: Contribution primary key.

        Returns:
            Matching ledger entry or None.
        """
        stmt = select(CooperativeMemberLedgerEntry).where(
            CooperativeMemberLedgerEntry.reference_table == "cooperative_contributions",
            CooperativeMemberLedgerEntry.reference_id == contribution_id,
            CooperativeMemberLedgerEntry.tx_type == "CONTRIBUTION_CREDIT",
        )
        return self.db.execute(stmt).scalar_one_or_none()

    def create_wallet_transaction_for_contribution(
        self,
        *,
        program_id: int,
        contributor_id: int,
        currency_id: Optional[int],
        amount: Decimal,
        balance_before: Decimal,
        balance_after: Decimal,
        created_by_user_id: Optional[int],
        reference_id: int,
        narration: str,
    ) -> CooperativeWalletTransaction:
        """
        Create wallet transaction for a verified contribution.

        Args:
            program_id: Cooperative program ID.
            contributor_id: Contributor ID.
            currency_id: Optional currency ID.
            amount: Wallet credit amount.
            balance_before: Wallet balance before posting.
            balance_after: Wallet balance after posting.
            created_by_user_id: Actor user ID.
            reference_id: Source contribution ID.
            narration: Human-readable narration.

        Returns:
            Newly created wallet transaction.
        """
        row = CooperativeWalletTransaction(
            program_id=program_id,
            contributor_id=contributor_id,
            tx_type=CooperativeWalletTxType.CONTRIBUTION_CREDIT,
            direction="CREDIT",
            amount=self._d(amount),
            currency_id=currency_id,
            reference_table="cooperative_contributions",
            reference_id=reference_id,
            narration=narration,
            balance_before=self._d(balance_before),
            balance_after=self._d(balance_after),
            created_by_user_id=created_by_user_id,
        )
        self.db.add(row)
        self.db.flush()
        self.db.refresh(row)
        return row

    def create_member_ledger_entry_for_contribution(
        self,
        *,
        program_id: int,
        contributor_id: int,
        amount: Decimal,
        entry_date: datetime.date,
        balance_before: Decimal,
        balance_after: Decimal,
        created_by_user_id: Optional[int],
        reference_id: int,
        reference_no: Optional[str],
        narration: str,
    ) -> CooperativeMemberLedgerEntry:
        """
        Create member ledger entry for a verified contribution.

        Args:
            program_id: Cooperative program ID.
            contributor_id: Contributor ID.
            amount: Ledger credit amount.
            entry_date: Ledger entry date.
            balance_before: Contribution balance before posting.
            balance_after: Contribution balance after posting.
            created_by_user_id: Actor user ID.
            reference_id: Source contribution ID.
            reference_no: Optional reference number.
            narration: Human-readable narration.

        Returns:
            Newly created ledger entry.
        """
        row = CooperativeMemberLedgerEntry(
            program_id=program_id,
            contributor_id=contributor_id,
            entry_date=entry_date,
            tx_type="CONTRIBUTION_CREDIT",
            direction="CREDIT",
            amount=self._d(amount),
            balance_before=self._d(balance_before),
            balance_after=self._d(balance_after),
            reference_table="cooperative_contributions",
            reference_id=reference_id,
            reference_no=reference_no,
            narration=narration,
            created_by_user_id=created_by_user_id,
        )
        self.db.add(row)
        self.db.flush()
        self.db.refresh(row)
        return row

    # =========================================================================
    # CACHED BALANCE RECOMPUTATION
    # =========================================================================

    def sum_verified_contributions(
        self,
        contributor_id: int,
    ) -> Decimal:
        """
        Sum all VERIFIED contributions for a contributor.

        Args:
            contributor_id: Contributor ID.

        Returns:
            Total verified contribution amount.
        """
        stmt = select(
            func.coalesce(func.sum(CooperativeContribution.amount), 0)
        ).where(
            CooperativeContribution.contributor_id == contributor_id,
            CooperativeContribution.status == CooperativeVerificationStatus.VERIFIED,
        )
        value = self.db.execute(stmt).scalar_one()
        return self._d(value)

    def sum_wallet_balance(
        self,
        contributor_id: int,
    ) -> Decimal:
        """
        Recompute a contributor wallet balance from wallet transactions.

        Credits increase balance; all other directions are treated as debits.

        Args:
            contributor_id: Contributor ID.

        Returns:
            Recomputed wallet balance.
        """
        stmt = select(
            CooperativeWalletTransaction.direction,
            CooperativeWalletTransaction.amount,
        ).where(CooperativeWalletTransaction.contributor_id == contributor_id)

        rows = self.db.execute(stmt).all()

        balance = Decimal("0.00")
        for direction, amount in rows:
            amt = self._d(amount)
            if (direction or "").upper() == "CREDIT":
                balance += amt
            else:
                balance -= amt

        return self._d(balance)

    def update_contributor_cached_balances(
        self,
        contributor: CooperativeContributor,
        *,
        contribution_balance_cached: Decimal,
        wallet_balance_cached: Decimal,
        outstanding_loan_balance_cached: Optional[Decimal] = None,
    ) -> CooperativeContributor:
        """
        Update contributor cached balances.

        Args:
            contributor: Contributor instance.
            contribution_balance_cached: New contribution balance cache.
            wallet_balance_cached: New wallet balance cache.
            outstanding_loan_balance_cached: Optional new loan balance cache.

        Returns:
            Updated contributor.
        """
        contributor.contribution_balance_cached = self._d(contribution_balance_cached)
        contributor.wallet_balance_cached = self._d(wallet_balance_cached)

        if outstanding_loan_balance_cached is not None:
            contributor.outstanding_loan_balance_cached = self._d(
                outstanding_loan_balance_cached
            )

        self.db.flush()
        self.db.refresh(contributor)
        return contributor

    def recompute_and_update_contributor_cached_balances(
        self,
        contributor_id: int,
    ) -> CooperativeContributor:
        """
        Recompute and persist contributor cached balances.

        Currently recalculates:
        - contribution_balance_cached from VERIFIED contributions
        - wallet_balance_cached from wallet transactions

        The outstanding loan balance is left untouched unless another module
        explicitly recalculates it.

        Args:
            contributor_id: Contributor ID.

        Returns:
            Updated contributor.

        Raises:
            ValueError: If contributor does not exist.
        """
        contributor = self.get_contributor_by_id(
            contributor_id,
            with_user=True,
            with_program=True,
            with_bank_account=True,
        )
        if contributor is None:
            raise ValueError("Contributor not found.")

        contribution_total = self.sum_verified_contributions(contributor_id)
        wallet_total = self.sum_wallet_balance(contributor_id)

        contributor.contribution_balance_cached = contribution_total
        contributor.wallet_balance_cached = wallet_total

        self.db.flush()
        self.db.refresh(contributor)
        return contributor

    # =========================================================================
    # TEMPLATE / DOWNLOAD SUPPORT
    # =========================================================================

    def list_employee_contributors_yet_to_contribute_for_period(
        self,
        *,
        program_id: int,
        period_start: datetime.date,
        member_status: Optional[CooperativeMemberStatus] = CooperativeMemberStatus.ACTIVE,
        membership_class: Optional[CooperativeMembershipClass] = None,
        include_inactive_users: bool = False,
        contributor_ids: Optional[Sequence[int]] = None,
    ) -> List[CooperativeContributor]:
        """
        List employee contributors who do not yet have a contribution for a period.

        This supports template download generation.

        Args:
            program_id: Cooperative program ID.
            period_start: Target contribution period start.
            member_status: Optional contributor status filter.
            membership_class: Optional membership class filter.
            include_inactive_users: Whether inactive linked users are allowed.
            contributor_ids: Optional subset of contributors.

        Returns:
            Employee contributors without a contribution for the target period.
        """
        existing_subquery = (
            select(CooperativeContribution.contributor_id)
            .where(
                CooperativeContribution.period_start == period_start,
                CooperativeContribution.program_id == program_id,
            )
            .subquery()
        )

        stmt = (
            select(CooperativeContributor)
            .options(
                selectinload(CooperativeContributor.user),
                selectinload(CooperativeContributor.program),
                selectinload(CooperativeContributor.bank_account),
            )
            .join(User, User.id == CooperativeContributor.user_id)
            .where(
                CooperativeContributor.program_id == program_id,
                CooperativeContributor.member_type == CooperativeMemberType.EMPLOYEE,
                ~CooperativeContributor.id.in_(
                    select(existing_subquery.c.contributor_id)
                ),
            )
            .order_by(CooperativeContributor.membership_no.asc())
        )

        if member_status is not None:
            stmt = stmt.where(CooperativeContributor.member_status == member_status)

        if membership_class is not None:
            stmt = stmt.where(
                CooperativeContributor.membership_class == membership_class
            )

        if contributor_ids:
            stmt = stmt.where(CooperativeContributor.id.in_(list(contributor_ids)))

        if not include_inactive_users:
            stmt = stmt.where(User.is_active.is_(True))

        return list(self.db.execute(stmt).scalars().all())

    def get_employee_contributor_download_rows_for_period(
        self,
        *,
        program_id: int,
        period_start: datetime.date,
        member_status: Optional[CooperativeMemberStatus] = CooperativeMemberStatus.ACTIVE,
        membership_class: Optional[CooperativeMembershipClass] = None,
        include_inactive_users: bool = False,
        contributor_ids: Optional[Sequence[int]] = None,
        include_default_amount: bool = True,
    ) -> List[Dict[str, Any]]:
        """
        Build export-friendly rows for employee contributors yet to contribute.

        This method returns plain dictionaries so the service layer can convert
        them into Excel or any other export format.

        Args:
            program_id: Cooperative program ID.
            period_start: Target contribution period start.
            member_status: Optional contributor status filter.
            membership_class: Optional membership class filter.
            include_inactive_users: Whether inactive linked users are allowed.
            contributor_ids: Optional contributor subset.
            include_default_amount: Whether to expose suggested/default amount.

        Returns:
            Export-friendly row dictionaries.
        """
        contributors = self.list_employee_contributors_yet_to_contribute_for_period(
            program_id=program_id,
            period_start=period_start,
            member_status=member_status,
            membership_class=membership_class,
            include_inactive_users=include_inactive_users,
            contributor_ids=contributor_ids,
        )

        rows: List[Dict[str, Any]] = []

        for contributor in contributors:
            user = contributor.user
            full_name_parts = [
                user.first_name if user else None,
                user.last_name if user else None,
                user.other_names if user else None,
            ]
            full_name = " ".join([part for part in full_name_parts if part]).strip()

            suggested_amount = (
                self._d(contributor.monthly_contribution_amount)
                if include_default_amount
                and contributor.monthly_contribution_amount is not None
                else None
            )

            row = {
                "contributor_id": contributor.id,
                "membership_no": contributor.membership_no,
                "member_type": contributor.member_type.value,
                "member_status": contributor.member_status.value,
                "membership_class": contributor.membership_class.value,
                "first_name": user.first_name if user else None,
                "last_name": user.last_name if user else None,
                "other_names": user.other_names if user else None,
                "full_name": full_name or None,
                "email": user.email if user else None,
                "phone_number": user.phone_number if user else None,
                "organization_staff_code": contributor.organization_staff_code,
                "former_staff_code": contributor.former_staff_code,
                "former_department": contributor.former_department,
                "former_designation": contributor.former_designation,
                "joined_on": contributor.joined_on,
                "monthly_contribution_amount": (
                    self._d(contributor.monthly_contribution_amount)
                    if contributor.monthly_contribution_amount is not None
                    else None
                ),
                "suggested_amount": suggested_amount,
                "period_start": period_start,
                "period_end": None,
                "payment_date": None,
                "batch_reference": None,
                "bulk_upload_reference": None,
                "evidence_note": None,
            }
            rows.append(row)

        return rows

    def count_employee_contributors_yet_to_contribute_for_period(
        self,
        *,
        program_id: int,
        period_start: datetime.date,
        member_status: Optional[CooperativeMemberStatus] = CooperativeMemberStatus.ACTIVE,
        membership_class: Optional[CooperativeMembershipClass] = None,
        include_inactive_users: bool = False,
        contributor_ids: Optional[Sequence[int]] = None,
    ) -> int:
        """
        Count employee contributors without a contribution for a period.

        Args:
            program_id: Cooperative program ID.
            period_start: Target contribution period start.
            member_status: Optional contributor status filter.
            membership_class: Optional membership class filter.
            include_inactive_users: Whether inactive linked users are allowed.
            contributor_ids: Optional contributor subset.

        Returns:
            Number of matching contributors.
        """
        existing_subquery = (
            select(CooperativeContribution.contributor_id)
            .where(
                CooperativeContribution.period_start == period_start,
                CooperativeContribution.program_id == program_id,
            )
            .subquery()
        )

        stmt = (
            select(func.count(CooperativeContributor.id))
            .join(User, User.id == CooperativeContributor.user_id)
            .where(
                CooperativeContributor.program_id == program_id,
                CooperativeContributor.member_type == CooperativeMemberType.EMPLOYEE,
                ~CooperativeContributor.id.in_(
                    select(existing_subquery.c.contributor_id)
                ),
            )
        )

        if member_status is not None:
            stmt = stmt.where(CooperativeContributor.member_status == member_status)

        if membership_class is not None:
            stmt = stmt.where(
                CooperativeContributor.membership_class == membership_class
            )

        if contributor_ids:
            stmt = stmt.where(CooperativeContributor.id.in_(list(contributor_ids)))

        if not include_inactive_users:
            stmt = stmt.where(User.is_active.is_(True))

        return int(self.db.execute(stmt).scalar_one() or 0)

    # =========================================================================
    # EMAIL NOTIFICATION SUPPORT / NOTIFICATION PERSISTENCE
    # =========================================================================

    def get_contribution_notification_context(
        self,
        contribution_id: int,
    ) -> Optional[Dict[str, Any]]:
        """
        Build the context required by the service layer to send contribution emails.

        The repository does not send emails. Instead, it provides the exact
        context needed by the service to compose a message and then persist a
        notification record.

        Args:
            contribution_id: Contribution primary key.

        Returns:
            Dictionary of contribution/program/recipient fields or None.
        """
        contribution = self.get_contribution_by_id(
            contribution_id,
            with_related=True,
        )
        if contribution is None:
            return None

        contributor = contribution.contributor
        user = contributor.user if contributor else None
        program = contribution.program
        currency = contribution.currency

        full_name_parts = []
        if user:
            if user.first_name:
                full_name_parts.append(user.first_name)
            if user.last_name:
                full_name_parts.append(user.last_name)
            if user.other_names:
                full_name_parts.append(user.other_names)

        full_name = " ".join(full_name_parts).strip() or None

        return {
            "contribution_id": contribution.id,
            "program_id": contribution.program_id,
            "program_code": program.code if program else None,
            "program_name": program.name if program else None,
            "contributor_id": contribution.contributor_id,
            "user_id": user.id if user else None,
            "recipient_email": user.email if user else None,
            "recipient_phone": user.phone_number if user else None,
            "recipient_first_name": user.first_name if user else None,
            "recipient_last_name": user.last_name if user else None,
            "recipient_other_names": user.other_names if user else None,
            "recipient_full_name": full_name,
            "membership_no": contributor.membership_no if contributor else None,
            "member_type": contributor.member_type.value if contributor else None,
            "member_status": contributor.member_status.value if contributor else None,
            "membership_class": (
                contributor.membership_class.value if contributor else None
            ),
            "amount": self._d(contribution.amount),
            "currency_id": contribution.currency_id,
            "currency_symbol": currency.symbol if currency else None,
            "currency_description": currency.description if currency else None,
            "source": contribution.source.value,
            "status": contribution.status.value,
            "period_start": contribution.period_start,
            "period_end": contribution.period_end,
            "payment_date": contribution.payment_date,
            "batch_reference": contribution.batch_reference,
            "bulk_upload_reference": contribution.bulk_upload_reference,
            "created_by_user_id": contribution.created_by_user_id,
            "verified_by_user_id": contribution.verified_by_user_id,
            "verified_at": contribution.verified_at,
        }

    def get_contribution_recipient_contact(
        self,
        contribution_id: int,
    ) -> Optional[Dict[str, Optional[str]]]:
        """
        Return only recipient contact information for a contribution notification.

        Args:
            contribution_id: Contribution primary key.

        Returns:
            Dictionary containing email, phone, and full_name, or None.
        """
        context = self.get_contribution_notification_context(contribution_id)
        if context is None:
            return None

        return {
            "email": context.get("recipient_email"),
            "phone_number": context.get("recipient_phone"),
            "full_name": context.get("recipient_full_name"),
        }

    def create_notification(
        self,
        *,
        program_id: int,
        contributor_id: Optional[int],
        user_id: Optional[int],
        channel: CooperativeNotificationChannel,
        subject: Optional[str],
        message: str,
        reference_table: Optional[str],
        reference_id: Optional[int],
        status: CooperativeNotificationStatus = CooperativeNotificationStatus.PENDING,
        scheduled_at: Optional[datetime.datetime] = None,
        sent_at: Optional[datetime.datetime] = None,
        read_at: Optional[datetime.datetime] = None,
        error_message: Optional[str] = None,
    ) -> CooperativeNotification:
        """
        Create a CooperativeNotification row.

        Args:
            program_id: Cooperative program ID.
            contributor_id: Optional contributor recipient ID.
            user_id: Optional internal user recipient ID.
            channel: Notification channel.
            subject: Optional notification subject.
            message: Notification body.
            reference_table: Optional source table.
            reference_id: Optional source record ID.
            status: Notification status.
            scheduled_at: Optional scheduled timestamp.
            sent_at: Optional sent timestamp.
            read_at: Optional read timestamp.
            error_message: Optional failure reason.

        Returns:
            Newly created notification row.
        """
        row = CooperativeNotification(
            program_id=program_id,
            contributor_id=contributor_id,
            user_id=user_id,
            channel=channel,
            status=status,
            subject=subject,
            message=message,
            reference_table=reference_table,
            reference_id=reference_id,
            scheduled_at=scheduled_at,
            sent_at=sent_at,
            read_at=read_at,
            error_message=error_message,
        )
        self.db.add(row)
        self.db.flush()
        self.db.refresh(row)
        return row

    def create_contribution_status_notification(
        self,
        *,
        contribution_id: int,
        channel: CooperativeNotificationChannel = CooperativeNotificationChannel.EMAIL,
        subject: Optional[str],
        message: str,
        status: CooperativeNotificationStatus = CooperativeNotificationStatus.PENDING,
        scheduled_at: Optional[datetime.datetime] = None,
        sent_at: Optional[datetime.datetime] = None,
        error_message: Optional[str] = None,
    ) -> CooperativeNotification:
        """
        Create a contribution-specific notification record.

        This is meant to persist the result of automatic notifications when:
        - a contribution is created
        - a contribution is verified
        - a contribution is rejected

        Args:
            contribution_id: Contribution primary key.
            channel: Notification channel.
            subject: Subject line.
            message: Notification message.
            status: Notification status.
            scheduled_at: Optional scheduled timestamp.
            sent_at: Optional sent timestamp.
            error_message: Optional error message.

        Returns:
            Newly created notification row.

        Raises:
            ValueError: If the contribution does not exist.
        """
        context = self.get_contribution_notification_context(contribution_id)
        if context is None:
            raise ValueError("Contribution not found for notification creation.")

        row = CooperativeNotification(
            program_id=context["program_id"],
            contributor_id=context["contributor_id"],
            user_id=context["user_id"],
            channel=channel,
            status=status,
            subject=subject,
            message=message,
            reference_table="cooperative_contributions",
            reference_id=contribution_id,
            scheduled_at=scheduled_at,
            sent_at=sent_at,
            error_message=error_message,
        )
        self.db.add(row)
        self.db.flush()
        self.db.refresh(row)
        return row

    def mark_notification_sent(
        self,
        notification: CooperativeNotification,
        *,
        sent_at: Optional[datetime.datetime] = None,
    ) -> CooperativeNotification:
        """
        Mark a notification as sent.

        Args:
            notification: Notification instance.
            sent_at: Optional sent timestamp.

        Returns:
            Updated notification.
        """
        notification.status = CooperativeNotificationStatus.SENT
        notification.sent_at = sent_at or self._utcnow()

        self.db.flush()
        self.db.refresh(notification)
        return notification

    def mark_notification_failed(
        self,
        notification: CooperativeNotification,
        *,
        error_message: Optional[str],
    ) -> CooperativeNotification:
        """
        Mark a notification as failed.

        Args:
            notification: Notification instance.
            error_message: Failure reason.

        Returns:
            Updated notification.
        """
        notification.status = CooperativeNotificationStatus.FAILED
        notification.error_message = error_message

        self.db.flush()
        self.db.refresh(notification)
        return notification

    def mark_notification_read(
        self,
        notification: CooperativeNotification,
        *,
        read_at: Optional[datetime.datetime] = None,
    ) -> CooperativeNotification:
        """
        Mark a notification as read.

        Args:
            notification: Notification instance.
            read_at: Optional read timestamp.

        Returns:
            Updated notification.
        """
        notification.status = CooperativeNotificationStatus.READ
        notification.read_at = read_at or self._utcnow()

        self.db.flush()
        self.db.refresh(notification)
        return notification

    # =========================================================================
    # AUDIT LOGGING
    # =========================================================================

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
        Create an audit log entry.

        Args:
            user_id: Optional actor user ID.
            action: Audit action enum.
            model: Model/table name.
            model_id: Source record ID.
            changes: Optional serialized change payload.

        Returns:
            Newly created audit log row.
        """
        row = AuditLog(
            user_id=user_id,
            action=action,
            model=model,
            model_id=model_id,
            changes=changes,
        )
        self.db.add(row)
        self.db.flush()
        self.db.refresh(row)
        return row

    # =========================================================================
    # SESSION / TRANSACTION CONTROL
    # =========================================================================

    def flush(self) -> None:
        """
        Flush pending ORM changes.
        """
        self.db.flush()

    def refresh(self, instance: Any) -> None:
        """
        Refresh an ORM instance from the database.

        Args:
            instance: ORM instance to refresh.
        """
        self.db.refresh(instance)

    def commit(self) -> None:
        """
        Commit the current transaction.
        """
        self.db.commit()

    def rollback(self) -> None:
        """
        Roll back the current transaction.
        """
        self.db.rollback()



# from __future__ import annotations

# """
# repositories/cooperative_contribution_repository.py

# Persistence repository for Cooperative Contribution Management.

# Purpose
# -------
# This repository supports all database access required by the cooperative
# contribution module, including:

# 1. Employee payroll/admin bulk contribution creation
# 2. Non-employee direct contribution submission
# 3. Contribution verification / rejection
# 4. Idempotent posting into:
#    - CooperativeWalletTransaction
#    - CooperativeMemberLedgerEntry
#    - contributor cached balances
# 5. Contribution payment intent initialization
# 6. Payment reconciliation / webhook / manual verification
# 7. Contribution-related notifications and audit logging
# 8. Employee contributor download template generation for contributors who
#    have not yet made their contribution for a specified period
# 9. Recipient lookup / notification persistence for automatic email alerts
#    when a contribution is created or its status changes

# Repository responsibility
# -------------------------
# This repository focuses on:
# - database reads
# - relationship-aware lookups
# - row creation helpers
# - row update helpers
# - recomputation queries
# - idempotency helpers
# - export-oriented retrieval for Excel generation
# - notification persistence support

# The service layer should own:
# - business rules
# - authorization checks
# - external integrations (email, S3, payment gateway, etc.)
# - transaction orchestration
# - exception shaping for HTTP/API responses

# Important note on email notifications
# -------------------------------------
# Actual SMTP email sending should happen in the service layer, not in the
# repository. To support that flow, this repository provides:
# - contributor/user recipient lookup helpers
# - contribution lookup helpers with related user context
# - notification record persistence helpers

# Typical usage pattern
# ---------------------
# After a contribution is created or its status changes, the service can:

# 1. create/update contribution rows via repository
# 2. fetch recipient context using `get_contribution_notification_context(...)`
# 3. send email using `app.email.smtp_utils.send_email(...)`
# 4. persist a cooperative notification row using
#    `create_contribution_status_notification(...)`
# 5. optionally update that notification row to SENT / FAILED
# """

# import datetime
# from decimal import Decimal
# from typing import Any, Dict, List, Optional, Sequence, Tuple

# from sqlalchemy import func, or_, select
# from sqlalchemy.orm import Session, selectinload

# from app.models.all_models import (
#     ActionEnum,
#     AuditLog,
#     CooperativeContribution,
#     CooperativeContributionPayment,
#     CooperativeContributionPaymentStatus,
#     CooperativeContributionSource,
#     CooperativeContributor,
#     CooperativeMemberLedgerEntry,
#     CooperativeMemberStatus,
#     CooperativeMemberType,
#     CooperativeMembershipClass,
#     CooperativeNotification,
#     CooperativeNotificationChannel,
#     CooperativeNotificationStatus,
#     CooperativePaymentGateway,
#     CooperativePaymentPurpose,
#     CooperativePaymentVerification,
#     CooperativeProgram,
#     CooperativeVerificationStatus,
#     CooperativeWalletTransaction,
#     CooperativeWalletTxType,
#     Currency,
#     Role,
#     User,
#     UserRoleAssociation,
# )


# class CooperativeContributionRepository:
#     """
#     Persistence repository for cooperative contribution workflows.

#     Scope
#     -----
#     This repository supports:
#     - contribution submission
#     - contribution verification / rejection
#     - financial posting
#     - cached balance recomputation
#     - payment intent creation
#     - payment reconciliation
#     - notification persistence
#     - audit logging
#     - employee template/download queries
#     - recipient lookup for contribution email notifications

#     Transaction design
#     ------------------
#     This repository intentionally avoids calling `commit()` in helper methods.
#     The service layer should decide the transaction boundary so multiple related
#     operations can succeed or fail atomically.
#     """

#     def __init__(self, db: Session) -> None:
#         """
#         Initialize the repository with an active SQLAlchemy session.

#         Args:
#             db: SQLAlchemy ORM session.
#         """
#         self.db = db

#     # =========================================================================
#     # INTERNAL HELPERS
#     # =========================================================================

#     @staticmethod
#     def _utcnow() -> datetime.datetime:
#         """
#         Return current UTC datetime.

#         Returns:
#             Current UTC datetime.
#         """
#         return datetime.datetime.utcnow()

#     @staticmethod
#     def _d(value: Optional[Decimal | int | float | str]) -> Decimal:
#         """
#         Normalize a numeric value to a 2-decimal Decimal.

#         Args:
#             value: Numeric-like value.

#         Returns:
#             Decimal normalized to 2 decimal places.
#         """
#         if value is None:
#             return Decimal("0.00")
#         return Decimal(str(value)).quantize(Decimal("0.01"))

#     # =========================================================================
#     # PROGRAM / LOOKUP HELPERS
#     # =========================================================================

#     def get_program(self, program_id: int) -> Optional[CooperativeProgram]:
#         """
#         Fetch a cooperative program by ID.

#         Args:
#             program_id: Cooperative program primary key.

#         Returns:
#             CooperativeProgram or None.
#         """
#         stmt = (
#             select(CooperativeProgram)
#             .options(selectinload(CooperativeProgram.base_currency))
#             .where(CooperativeProgram.id == program_id)
#         )
#         return self.db.execute(stmt).scalar_one_or_none()

#     def get_currency(self, currency_id: int) -> Optional[Currency]:
#         """
#         Fetch a currency by ID.

#         Args:
#             currency_id: Currency primary key.

#         Returns:
#             Currency or None.
#         """
#         stmt = select(Currency).where(Currency.id == currency_id)
#         return self.db.execute(stmt).scalar_one_or_none()

#     # =========================================================================
#     # USER / ROLE HELPERS
#     # =========================================================================

#     def get_user_by_id(self, user_id: int) -> Optional[User]:
#         """
#         Fetch a user by ID with roles and contributor profile preloaded.

#         Args:
#             user_id: User primary key.

#         Returns:
#             User or None.
#         """
#         stmt = (
#             select(User)
#             .options(
#                 selectinload(User.role_links).selectinload(UserRoleAssociation.role),
#                 selectinload(User.contributor_profile),
#             )
#             .where(User.id == user_id)
#         )
#         return self.db.execute(stmt).scalar_one_or_none()

#     def user_has_role(self, user_id: int, role_code: str) -> bool:
#         """
#         Check whether a user has a given role code.

#         Args:
#             user_id: User primary key.
#             role_code: Role code such as 'FINANCIAL_SECRETARY'.

#         Returns:
#             True if user has the role, else False.
#         """
#         normalized_code = role_code.strip().upper()

#         stmt = (
#             select(func.count(UserRoleAssociation.id))
#             .join(Role, Role.id == UserRoleAssociation.role_id)
#             .where(
#                 UserRoleAssociation.user_id == user_id,
#                 Role.code == normalized_code,
#             )
#         )
#         count = self.db.execute(stmt).scalar_one()
#         return bool(count)

#     # =========================================================================
#     # CONTRIBUTOR LOOKUPS
#     # =========================================================================

#     def get_contributor_by_id(
#         self,
#         contributor_id: int,
#         *,
#         with_user: bool = True,
#         with_program: bool = True,
#         with_bank_account: bool = True,
#         with_next_of_kin: bool = False,
#     ) -> Optional[CooperativeContributor]:
#         """
#         Fetch a contributor by ID.

#         Args:
#             contributor_id: Contributor primary key.
#             with_user: Whether to eager-load linked user.
#             with_program: Whether to eager-load program.
#             with_bank_account: Whether to eager-load bank account.
#             with_next_of_kin: Whether to eager-load next-of-kin.

#         Returns:
#             CooperativeContributor or None.
#         """
#         stmt = select(CooperativeContributor)

#         options = []
#         if with_user:
#             options.append(selectinload(CooperativeContributor.user))
#         if with_program:
#             options.append(selectinload(CooperativeContributor.program))
#         if with_bank_account:
#             options.append(selectinload(CooperativeContributor.bank_account))
#         if with_next_of_kin:
#             options.append(selectinload(CooperativeContributor.next_of_kin))

#         if options:
#             stmt = stmt.options(*options)

#         stmt = stmt.where(CooperativeContributor.id == contributor_id)
#         return self.db.execute(stmt).scalar_one_or_none()

#     def get_contributor_by_user_id(
#         self,
#         user_id: int,
#         *,
#         with_user: bool = True,
#         with_program: bool = True,
#         with_bank_account: bool = True,
#     ) -> Optional[CooperativeContributor]:
#         """
#         Fetch a contributor by linked user ID.

#         Args:
#             user_id: Linked user primary key.
#             with_user: Whether to eager-load linked user.
#             with_program: Whether to eager-load program.
#             with_bank_account: Whether to eager-load bank account.

#         Returns:
#             CooperativeContributor or None.
#         """
#         stmt = select(CooperativeContributor)

#         options = []
#         if with_user:
#             options.append(selectinload(CooperativeContributor.user))
#         if with_program:
#             options.append(selectinload(CooperativeContributor.program))
#         if with_bank_account:
#             options.append(selectinload(CooperativeContributor.bank_account))

#         if options:
#             stmt = stmt.options(*options)

#         stmt = stmt.where(CooperativeContributor.user_id == user_id)
#         return self.db.execute(stmt).scalar_one_or_none()

#     def list_employee_contributors(
#         self,
#         *,
#         program_id: int,
#         member_status: Optional[CooperativeMemberStatus] = CooperativeMemberStatus.ACTIVE,
#         membership_class: Optional[CooperativeMembershipClass] = None,
#         contributor_ids: Optional[Sequence[int]] = None,
#         include_inactive_users: bool = False,
#     ) -> List[CooperativeContributor]:
#         """
#         List employee contributors in a program.

#         Args:
#             program_id: Cooperative program ID.
#             member_status: Optional contributor status filter.
#             membership_class: Optional membership class filter.
#             contributor_ids: Optional explicit subset of contributor IDs.
#             include_inactive_users: Whether contributors linked to inactive users
#                 should be included.

#         Returns:
#             List of employee contributors.
#         """
#         stmt = (
#             select(CooperativeContributor)
#             .options(
#                 selectinload(CooperativeContributor.user),
#                 selectinload(CooperativeContributor.program),
#             )
#             .join(User, User.id == CooperativeContributor.user_id)
#             .where(
#                 CooperativeContributor.program_id == program_id,
#                 CooperativeContributor.member_type == CooperativeMemberType.EMPLOYEE,
#             )
#             .order_by(CooperativeContributor.membership_no.asc())
#         )

#         if member_status is not None:
#             stmt = stmt.where(CooperativeContributor.member_status == member_status)

#         if membership_class is not None:
#             stmt = stmt.where(
#                 CooperativeContributor.membership_class == membership_class
#             )

#         if contributor_ids:
#             stmt = stmt.where(CooperativeContributor.id.in_(list(contributor_ids)))

#         if not include_inactive_users:
#             stmt = stmt.where(User.is_active.is_(True))

#         return list(self.db.execute(stmt).scalars().all())

#     def list_selected_employee_contributors(
#         self,
#         *,
#         program_id: int,
#         contributor_ids: Sequence[int],
#         member_status: Optional[CooperativeMemberStatus] = CooperativeMemberStatus.ACTIVE,
#         include_inactive_users: bool = False,
#     ) -> List[CooperativeContributor]:
#         """
#         Return only the selected employee contributors from a program.

#         Args:
#             program_id: Cooperative program ID.
#             contributor_ids: Explicit contributor IDs selected by the user.
#             member_status: Optional status filter.
#             include_inactive_users: Whether inactive linked users should be included.

#         Returns:
#             Matching employee contributors.
#         """
#         if not contributor_ids:
#             return []

#         return self.list_employee_contributors(
#             program_id=program_id,
#             member_status=member_status,
#             contributor_ids=contributor_ids,
#             include_inactive_users=include_inactive_users,
#         )

#     # =========================================================================
#     # CONTRIBUTION LOOKUPS
#     # =========================================================================

#     def get_contribution_by_id(
#         self,
#         contribution_id: int,
#         *,
#         with_related: bool = True,
#     ) -> Optional[CooperativeContribution]:
#         """
#         Fetch a contribution by ID.

#         Args:
#             contribution_id: Contribution primary key.
#             with_related: Whether to eager-load common relationships.

#         Returns:
#             CooperativeContribution or None.
#         """
#         stmt = select(CooperativeContribution)

#         if with_related:
#             stmt = stmt.options(
#                 selectinload(CooperativeContribution.program),
#                 selectinload(CooperativeContribution.contributor).selectinload(
#                     CooperativeContributor.user
#                 ),
#                 selectinload(CooperativeContribution.currency),
#                 selectinload(CooperativeContribution.created_by_user),
#                 selectinload(CooperativeContribution.verified_by_user),
#                 selectinload(CooperativeContribution.payment_record),
#             )

#         stmt = stmt.where(CooperativeContribution.id == contribution_id)
#         return self.db.execute(stmt).scalar_one_or_none()

#     def get_contribution_notification_context(
#         self,
#         contribution_id: int,
#     ) -> Optional[Dict[str, Any]]:
#         """
#         Fetch contribution notification context for automatic email delivery.

#         This helper returns a plain dictionary with the most relevant fields
#         needed by the service layer when composing an email notification after:
#         - contribution creation
#         - contribution verification
#         - contribution rejection

#         Args:
#             contribution_id: Contribution primary key.

#         Returns:
#             Dictionary with contribution/user/program fields, or None if the
#             contribution does not exist.
#         """
#         contribution = self.get_contribution_by_id(
#             contribution_id,
#             with_related=True,
#         )
#         if contribution is None:
#             return None

#         contributor = contribution.contributor
#         user = contributor.user if contributor else None
#         program = contribution.program
#         currency = contribution.currency

#         full_name_parts = []
#         if user:
#             if user.first_name:
#                 full_name_parts.append(user.first_name)
#             if user.last_name:
#                 full_name_parts.append(user.last_name)
#             if user.other_names:
#                 full_name_parts.append(user.other_names)

#         full_name = " ".join(full_name_parts).strip() or None

#         return {
#             "contribution_id": contribution.id,
#             "program_id": contribution.program_id,
#             "program_code": program.code if program else None,
#             "program_name": program.name if program else None,
#             "contributor_id": contribution.contributor_id,
#             "user_id": user.id if user else None,
#             "recipient_email": user.email if user else None,
#             "recipient_phone": user.phone_number if user else None,
#             "recipient_first_name": user.first_name if user else None,
#             "recipient_last_name": user.last_name if user else None,
#             "recipient_other_names": user.other_names if user else None,
#             "recipient_full_name": full_name,
#             "membership_no": contributor.membership_no if contributor else None,
#             "member_type": contributor.member_type.value if contributor else None,
#             "member_status": contributor.member_status.value if contributor else None,
#             "membership_class": (
#                 contributor.membership_class.value if contributor else None
#             ),
#             "amount": self._d(contribution.amount),
#             "currency_id": contribution.currency_id,
#             "currency_symbol": currency.symbol if currency else None,
#             "currency_description": currency.description if currency else None,
#             "source": contribution.source.value,
#             "status": contribution.status.value,
#             "period_start": contribution.period_start,
#             "period_end": contribution.period_end,
#             "payment_date": contribution.payment_date,
#             "batch_reference": contribution.batch_reference,
#             "bulk_upload_reference": contribution.bulk_upload_reference,
#             "created_by_user_id": contribution.created_by_user_id,
#             "verified_by_user_id": contribution.verified_by_user_id,
#             "verified_at": contribution.verified_at,
#         }

#     def get_contribution_recipient_contact(
#         self,
#         contribution_id: int,
#     ) -> Optional[Dict[str, Optional[str]]]:
#         """
#         Return only the recipient contact information for a contribution email.

#         Args:
#             contribution_id: Contribution primary key.

#         Returns:
#             Dictionary containing email, phone, and full_name, or None.
#         """
#         context = self.get_contribution_notification_context(contribution_id)
#         if context is None:
#             return None

#         return {
#             "email": context.get("recipient_email"),
#             "phone_number": context.get("recipient_phone"),
#             "full_name": context.get("recipient_full_name"),
#         }

#     def find_contribution_for_period(
#         self,
#         contributor_id: int,
#         period_start: datetime.date,
#     ) -> Optional[CooperativeContribution]:
#         """
#         Find an existing contribution for a contributor and period start.

#         This matches the unique constraint:
#             uq_coop_contribution_contributor_period

#         Args:
#             contributor_id: Contributor primary key.
#             period_start: Contribution period start date.

#         Returns:
#             CooperativeContribution or None.
#         """
#         stmt = select(CooperativeContribution).where(
#             CooperativeContribution.contributor_id == contributor_id,
#             CooperativeContribution.period_start == period_start,
#         )
#         return self.db.execute(stmt).scalar_one_or_none()

#     def find_contributions_for_period_by_contributors(
#         self,
#         *,
#         contributor_ids: Sequence[int],
#         period_start: datetime.date,
#     ) -> List[CooperativeContribution]:
#         """
#         Find all contributions for a given period across a contributor set.

#         Args:
#             contributor_ids: Contributor IDs to inspect.
#             period_start: Contribution period start date.

#         Returns:
#             List of matching contributions.
#         """
#         if not contributor_ids:
#             return []

#         stmt = (
#             select(CooperativeContribution)
#             .where(
#                 CooperativeContribution.contributor_id.in_(list(contributor_ids)),
#                 CooperativeContribution.period_start == period_start,
#             )
#             .options(
#                 selectinload(CooperativeContribution.contributor).selectinload(
#                     CooperativeContributor.user
#                 )
#             )
#         )
#         return list(self.db.execute(stmt).scalars().all())

#     def find_contribution_by_payment_record(
#         self,
#         payment_id: int,
#     ) -> Optional[CooperativeContribution]:
#         """
#         Find the contribution linked to a payment record.

#         Args:
#             payment_id: Payment primary key.

#         Returns:
#             CooperativeContribution or None.
#         """
#         stmt = (
#             select(CooperativeContribution)
#             .join(
#                 CooperativeContributionPayment,
#                 CooperativeContributionPayment.contribution_id
#                 == CooperativeContribution.id,
#             )
#             .where(CooperativeContributionPayment.id == payment_id)
#         )
#         return self.db.execute(stmt).scalar_one_or_none()

#     def list_contributions(
#         self,
#         *,
#         program_id: Optional[int] = None,
#         contributor_id: Optional[int] = None,
#         status: Optional[CooperativeVerificationStatus] = None,
#         source: Optional[CooperativeContributionSource] = None,
#         batch_reference: Optional[str] = None,
#         bulk_upload_reference: Optional[str] = None,
#         payment_date_from: Optional[datetime.date] = None,
#         payment_date_to: Optional[datetime.date] = None,
#         period_start_from: Optional[datetime.date] = None,
#         period_start_to: Optional[datetime.date] = None,
#         search_term: Optional[str] = None,
#         skip: int = 0,
#         limit: int = 100,
#     ) -> Tuple[int, List[CooperativeContribution]]:
#         """
#         List contributions with optional filters.

#         Returns:
#             Tuple of (total_count, rows).
#         """
#         filters = []

#         if program_id is not None:
#             filters.append(CooperativeContribution.program_id == program_id)
#         if contributor_id is not None:
#             filters.append(CooperativeContribution.contributor_id == contributor_id)
#         if status is not None:
#             filters.append(CooperativeContribution.status == status)
#         if source is not None:
#             filters.append(CooperativeContribution.source == source)
#         if batch_reference:
#             filters.append(
#                 CooperativeContribution.batch_reference == batch_reference.strip()
#             )
#         if bulk_upload_reference:
#             filters.append(
#                 CooperativeContribution.bulk_upload_reference
#                 == bulk_upload_reference.strip()
#             )
#         if payment_date_from is not None:
#             filters.append(CooperativeContribution.payment_date >= payment_date_from)
#         if payment_date_to is not None:
#             filters.append(CooperativeContribution.payment_date <= payment_date_to)
#         if period_start_from is not None:
#             filters.append(CooperativeContribution.period_start >= period_start_from)
#         if period_start_to is not None:
#             filters.append(CooperativeContribution.period_start <= period_start_to)
#         if search_term:
#             pattern = f"%{search_term.strip()}%"
#             filters.append(
#                 or_(
#                     CooperativeContribution.evidence_note.ilike(pattern),
#                     CooperativeContribution.batch_reference.ilike(pattern),
#                     CooperativeContribution.bulk_upload_reference.ilike(pattern),
#                 )
#             )

#         count_stmt = select(func.count(CooperativeContribution.id))
#         if filters:
#             count_stmt = count_stmt.where(*filters)

#         total = self.db.execute(count_stmt).scalar_one()

#         stmt = (
#             select(CooperativeContribution)
#             .options(
#                 selectinload(CooperativeContribution.program),
#                 selectinload(CooperativeContribution.contributor).selectinload(
#                     CooperativeContributor.user
#                 ),
#                 selectinload(CooperativeContribution.currency),
#                 selectinload(CooperativeContribution.created_by_user),
#                 selectinload(CooperativeContribution.verified_by_user),
#                 selectinload(CooperativeContribution.payment_record),
#             )
#             .order_by(CooperativeContribution.id.desc())
#             .offset(skip)
#             .limit(limit)
#         )

#         if filters:
#             stmt = stmt.where(*filters)

#         rows = list(self.db.execute(stmt).scalars().all())
#         return total, rows

#     # =========================================================================
#     # CONTRIBUTION CREATION / UPDATE
#     # =========================================================================

#     def create_contribution(
#         self,
#         *,
#         program_id: int,
#         contributor_id: int,
#         source: CooperativeContributionSource,
#         amount: Decimal,
#         period_start: datetime.date,
#         period_end: Optional[datetime.date],
#         payment_date: Optional[datetime.date],
#         currency_id: Optional[int],
#         evidence_s3_key: Optional[str],
#         evidence_note: Optional[str],
#         batch_reference: Optional[str],
#         bulk_upload_reference: Optional[str],
#         created_by_user_id: Optional[int],
#         status: CooperativeVerificationStatus = CooperativeVerificationStatus.PENDING,
#     ) -> CooperativeContribution:
#         """
#         Create a contribution row.

#         Returns:
#             Newly created CooperativeContribution.
#         """
#         row = CooperativeContribution(
#             program_id=program_id,
#             contributor_id=contributor_id,
#             source=source,
#             status=status,
#             currency_id=currency_id,
#             amount=self._d(amount),
#             period_start=period_start,
#             period_end=period_end,
#             payment_date=payment_date,
#             evidence_s3_key=evidence_s3_key,
#             evidence_note=evidence_note,
#             batch_reference=batch_reference,
#             bulk_upload_reference=bulk_upload_reference,
#             created_by_user_id=created_by_user_id,
#         )
#         self.db.add(row)
#         self.db.flush()
#         self.db.refresh(row)
#         return row

#     def create_bulk_contributions_for_selected_employees(
#         self,
#         *,
#         program_id: int,
#         selected_lines: Sequence[Dict[str, Any]],
#         source: CooperativeContributionSource = CooperativeContributionSource.PAYROLL_DEDUCTION,
#         created_by_user_id: Optional[int] = None,
#         default_currency_id: Optional[int] = None,
#         default_batch_reference: Optional[str] = None,
#         default_bulk_upload_reference: Optional[str] = None,
#         default_status: CooperativeVerificationStatus = CooperativeVerificationStatus.PENDING,
#     ) -> List[CooperativeContribution]:
#         """
#         Create multiple contribution rows for selected employee contributors.

#         Args:
#             program_id: Cooperative program ID.
#             selected_lines: Contribution lines for selected employee contributors.
#             source: Default contribution source.
#             created_by_user_id: Default creator user ID.
#             default_currency_id: Default currency ID.
#             default_batch_reference: Default batch reference.
#             default_bulk_upload_reference: Default bulk upload reference.
#             default_status: Default contribution status.

#         Returns:
#             List of newly created contribution rows.
#         """
#         created_rows: List[CooperativeContribution] = []

#         for line in selected_lines:
#             row = CooperativeContribution(
#                 program_id=program_id,
#                 contributor_id=int(line["contributor_id"]),
#                 source=line.get("source") or source,
#                 status=line.get("status") or default_status,
#                 currency_id=line.get("currency_id", default_currency_id),
#                 amount=self._d(line["amount"]),
#                 period_start=line["period_start"],
#                 period_end=line.get("period_end"),
#                 payment_date=line.get("payment_date"),
#                 evidence_s3_key=line.get("evidence_s3_key"),
#                 evidence_note=line.get("evidence_note"),
#                 batch_reference=line.get("batch_reference", default_batch_reference),
#                 bulk_upload_reference=line.get(
#                     "bulk_upload_reference",
#                     default_bulk_upload_reference,
#                 ),
#                 created_by_user_id=line.get(
#                     "created_by_user_id",
#                     created_by_user_id,
#                 ),
#             )
#             self.db.add(row)
#             created_rows.append(row)

#         self.db.flush()

#         for row in created_rows:
#             self.db.refresh(row)

#         return created_rows

#     def update_contribution(
#         self,
#         contribution: CooperativeContribution,
#         *,
#         source: Optional[CooperativeContributionSource] = None,
#         status: Optional[CooperativeVerificationStatus] = None,
#         currency_id: Optional[int] = None,
#         amount: Optional[Decimal] = None,
#         period_start: Optional[datetime.date] = None,
#         period_end: Optional[datetime.date] = None,
#         payment_date: Optional[datetime.date] = None,
#         evidence_s3_key: Optional[str] = None,
#         evidence_note: Optional[str] = None,
#         batch_reference: Optional[str] = None,
#         bulk_upload_reference: Optional[str] = None,
#         created_by_user_id: Optional[int] = None,
#         verified_by_user_id: Optional[int] = None,
#         verified_at: Optional[datetime.datetime] = None,
#     ) -> CooperativeContribution:
#         """
#         Update mutable contribution fields.

#         Returns:
#             Updated contribution instance.
#         """
#         if source is not None:
#             contribution.source = source
#         if status is not None:
#             contribution.status = status
#         if currency_id is not None:
#             contribution.currency_id = currency_id
#         if amount is not None:
#             contribution.amount = self._d(amount)
#         if period_start is not None:
#             contribution.period_start = period_start
#         if period_end is not None:
#             contribution.period_end = period_end
#         if payment_date is not None:
#             contribution.payment_date = payment_date
#         if evidence_s3_key is not None:
#             contribution.evidence_s3_key = evidence_s3_key
#         if evidence_note is not None:
#             contribution.evidence_note = evidence_note
#         if batch_reference is not None:
#             contribution.batch_reference = batch_reference
#         if bulk_upload_reference is not None:
#             contribution.bulk_upload_reference = bulk_upload_reference
#         if created_by_user_id is not None:
#             contribution.created_by_user_id = created_by_user_id
#         if verified_by_user_id is not None:
#             contribution.verified_by_user_id = verified_by_user_id
#         if verified_at is not None:
#             contribution.verified_at = verified_at

#         self.db.flush()
#         self.db.refresh(contribution)
#         return contribution

#     def append_contribution_note(
#         self,
#         contribution: CooperativeContribution,
#         note_line: str,
#     ) -> CooperativeContribution:
#         """
#         Append a line of text to the contribution evidence note field.

#         Args:
#             contribution: ORM contribution instance.
#             note_line: New line to append.

#         Returns:
#             Updated contribution.
#         """
#         existing = (contribution.evidence_note or "").strip()
#         new_line = (note_line or "").strip()
#         if not new_line:
#             return contribution

#         contribution.evidence_note = (
#             f"{existing}\n{new_line}".strip() if existing else new_line
#         )
#         self.db.flush()
#         self.db.refresh(contribution)
#         return contribution

#     def mark_contribution_verified(
#         self,
#         contribution: CooperativeContribution,
#         *,
#         verified_by_user_id: int,
#         verified_at: Optional[datetime.datetime] = None,
#     ) -> CooperativeContribution:
#         """
#         Mark contribution as verified.

#         Returns:
#             Updated contribution.
#         """
#         contribution.status = CooperativeVerificationStatus.VERIFIED
#         contribution.verified_by_user_id = verified_by_user_id
#         contribution.verified_at = verified_at or self._utcnow()

#         self.db.flush()
#         self.db.refresh(contribution)
#         return contribution

#     def mark_contribution_rejected(
#         self,
#         contribution: CooperativeContribution,
#         *,
#         verified_by_user_id: int,
#         rejection_reason: str,
#         verified_at: Optional[datetime.datetime] = None,
#     ) -> CooperativeContribution:
#         """
#         Mark contribution as rejected.

#         Since the model does not expose a dedicated `rejection_reason`
#         column on `CooperativeContribution`, the repository persists the
#         reason into `evidence_note` in a traceable format.

#         Returns:
#             Updated contribution.
#         """
#         contribution.status = CooperativeVerificationStatus.REJECTED
#         contribution.verified_by_user_id = verified_by_user_id
#         contribution.verified_at = verified_at or self._utcnow()

#         reason_line = f"REJECTION_REASON: {rejection_reason.strip()}"
#         existing = (contribution.evidence_note or "").strip()
#         contribution.evidence_note = (
#             f"{existing}\n{reason_line}".strip() if existing else reason_line
#         )

#         self.db.flush()
#         self.db.refresh(contribution)
#         return contribution

#     # =========================================================================
#     # EMPLOYEE CONTRIBUTORS YET TO CONTRIBUTE (DOWNLOAD TEMPLATE SUPPORT)
#     # =========================================================================

#     def list_employee_contributors_yet_to_contribute_for_period(
#         self,
#         *,
#         program_id: int,
#         period_start: datetime.date,
#         member_status: Optional[CooperativeMemberStatus] = CooperativeMemberStatus.ACTIVE,
#         membership_class: Optional[CooperativeMembershipClass] = None,
#         include_inactive_users: bool = False,
#         contributor_ids: Optional[Sequence[int]] = None,
#     ) -> List[CooperativeContributor]:
#         """
#         List employee contributors who do not yet have a contribution for the
#         specified period.

#         Args:
#             program_id: Cooperative program ID.
#             period_start: Target contribution period start.
#             member_status: Optional contributor status filter.
#             membership_class: Optional membership class filter.
#             include_inactive_users: Whether inactive linked users should be included.
#             contributor_ids: Optional explicit contributor subset.

#         Returns:
#             List of employee contributors without a contribution for the period.
#         """
#         existing_subquery = (
#             select(CooperativeContribution.contributor_id)
#             .where(
#                 CooperativeContribution.period_start == period_start,
#                 CooperativeContribution.program_id == program_id,
#             )
#             .subquery()
#         )

#         stmt = (
#             select(CooperativeContributor)
#             .options(
#                 selectinload(CooperativeContributor.user),
#                 selectinload(CooperativeContributor.program),
#                 selectinload(CooperativeContributor.bank_account),
#             )
#             .join(User, User.id == CooperativeContributor.user_id)
#             .where(
#                 CooperativeContributor.program_id == program_id,
#                 CooperativeContributor.member_type == CooperativeMemberType.EMPLOYEE,
#                 ~CooperativeContributor.id.in_(
#                     select(existing_subquery.c.contributor_id)
#                 ),
#             )
#             .order_by(CooperativeContributor.membership_no.asc())
#         )

#         if member_status is not None:
#             stmt = stmt.where(CooperativeContributor.member_status == member_status)

#         if membership_class is not None:
#             stmt = stmt.where(
#                 CooperativeContributor.membership_class == membership_class
#             )

#         if contributor_ids:
#             stmt = stmt.where(CooperativeContributor.id.in_(list(contributor_ids)))

#         if not include_inactive_users:
#             stmt = stmt.where(User.is_active.is_(True))

#         return list(self.db.execute(stmt).scalars().all())

#     def get_employee_contributor_download_rows_for_period(
#         self,
#         *,
#         program_id: int,
#         period_start: datetime.date,
#         member_status: Optional[CooperativeMemberStatus] = CooperativeMemberStatus.ACTIVE,
#         membership_class: Optional[CooperativeMembershipClass] = None,
#         include_inactive_users: bool = False,
#         contributor_ids: Optional[Sequence[int]] = None,
#         include_default_amount: bool = True,
#     ) -> List[Dict[str, Any]]:
#         """
#         Build export-friendly rows for employee contributors who are yet to
#         contribute for the specified period.

#         Returns:
#             List of dictionaries suitable for Excel export.
#         """
#         contributors = self.list_employee_contributors_yet_to_contribute_for_period(
#             program_id=program_id,
#             period_start=period_start,
#             member_status=member_status,
#             membership_class=membership_class,
#             include_inactive_users=include_inactive_users,
#             contributor_ids=contributor_ids,
#         )

#         rows: List[Dict[str, Any]] = []

#         for contributor in contributors:
#             user = contributor.user
#             full_name_parts = [
#                 user.first_name if user else None,
#                 user.last_name if user else None,
#                 user.other_names if user else None,
#             ]
#             full_name = " ".join([part for part in full_name_parts if part]).strip()

#             suggested_amount = (
#                 self._d(contributor.monthly_contribution_amount)
#                 if include_default_amount
#                 and contributor.monthly_contribution_amount is not None
#                 else None
#             )

#             row = {
#                 "contributor_id": contributor.id,
#                 "membership_no": contributor.membership_no,
#                 "member_type": contributor.member_type.value,
#                 "member_status": contributor.member_status.value,
#                 "membership_class": contributor.membership_class.value,
#                 "first_name": user.first_name if user else None,
#                 "last_name": user.last_name if user else None,
#                 "other_names": user.other_names if user else None,
#                 "full_name": full_name or None,
#                 "email": user.email if user else None,
#                 "phone_number": user.phone_number if user else None,
#                 "organization_staff_code": contributor.organization_staff_code,
#                 "former_staff_code": contributor.former_staff_code,
#                 "former_department": contributor.former_department,
#                 "former_designation": contributor.former_designation,
#                 "joined_on": contributor.joined_on,
#                 "monthly_contribution_amount": (
#                     self._d(contributor.monthly_contribution_amount)
#                     if contributor.monthly_contribution_amount is not None
#                     else None
#                 ),
#                 "suggested_amount": suggested_amount,
#                 "period_start": period_start,
#                 "period_end": None,
#                 "payment_date": None,
#                 "batch_reference": None,
#                 "bulk_upload_reference": None,
#                 "evidence_note": None,
#             }
#             rows.append(row)

#         return rows

#     def count_employee_contributors_yet_to_contribute_for_period(
#         self,
#         *,
#         program_id: int,
#         period_start: datetime.date,
#         member_status: Optional[CooperativeMemberStatus] = CooperativeMemberStatus.ACTIVE,
#         membership_class: Optional[CooperativeMembershipClass] = None,
#         include_inactive_users: bool = False,
#         contributor_ids: Optional[Sequence[int]] = None,
#     ) -> int:
#         """
#         Count employee contributors who have not yet contributed for a period.

#         Returns:
#             Number of employee contributors without a contribution for the period.
#         """
#         existing_subquery = (
#             select(CooperativeContribution.contributor_id)
#             .where(
#                 CooperativeContribution.period_start == period_start,
#                 CooperativeContribution.program_id == program_id,
#             )
#             .subquery()
#         )

#         stmt = (
#             select(func.count(CooperativeContributor.id))
#             .join(User, User.id == CooperativeContributor.user_id)
#             .where(
#                 CooperativeContributor.program_id == program_id,
#                 CooperativeContributor.member_type == CooperativeMemberType.EMPLOYEE,
#                 ~CooperativeContributor.id.in_(
#                     select(existing_subquery.c.contributor_id)
#                 ),
#             )
#         )

#         if member_status is not None:
#             stmt = stmt.where(CooperativeContributor.member_status == member_status)

#         if membership_class is not None:
#             stmt = stmt.where(
#                 CooperativeContributor.membership_class == membership_class
#             )

#         if contributor_ids:
#             stmt = stmt.where(CooperativeContributor.id.in_(list(contributor_ids)))

#         if not include_inactive_users:
#             stmt = stmt.where(User.is_active.is_(True))

#         return int(self.db.execute(stmt).scalar_one() or 0)

#     # =========================================================================
#     # PAYMENT LOOKUPS
#     # =========================================================================

#     def get_payment_by_id(
#         self,
#         payment_id: int,
#         *,
#         with_related: bool = True,
#     ) -> Optional[CooperativeContributionPayment]:
#         """
#         Fetch a contribution payment record by ID.

#         Args:
#             payment_id: Payment primary key.
#             with_related: Whether to eager-load related entities.

#         Returns:
#             CooperativeContributionPayment or None.
#         """
#         stmt = select(CooperativeContributionPayment)

#         if with_related:
#             stmt = stmt.options(
#                 selectinload(CooperativeContributionPayment.program),
#                 selectinload(CooperativeContributionPayment.contributor).selectinload(
#                     CooperativeContributor.user
#                 ),
#                 selectinload(CooperativeContributionPayment.contribution),
#                 selectinload(CooperativeContributionPayment.currency),
#                 selectinload(CooperativeContributionPayment.created_by_user),
#                 selectinload(CooperativeContributionPayment.fulfilled_by_user),
#             )

#         stmt = stmt.where(CooperativeContributionPayment.id == payment_id)
#         return self.db.execute(stmt).scalar_one_or_none()

#     def get_payment_by_reference(
#         self,
#         reference: str,
#         *,
#         with_related: bool = True,
#     ) -> Optional[CooperativeContributionPayment]:
#         """
#         Fetch a payment attempt by unique reference.

#         Args:
#             reference: Gateway/internal payment reference.
#             with_related: Whether to eager-load related entities.

#         Returns:
#             CooperativeContributionPayment or None.
#         """
#         stmt = select(CooperativeContributionPayment)

#         if with_related:
#             stmt = stmt.options(
#                 selectinload(CooperativeContributionPayment.program),
#                 selectinload(CooperativeContributionPayment.contributor).selectinload(
#                     CooperativeContributor.user
#                 ),
#                 selectinload(CooperativeContributionPayment.contribution),
#                 selectinload(CooperativeContributionPayment.currency),
#                 selectinload(CooperativeContributionPayment.created_by_user),
#                 selectinload(CooperativeContributionPayment.fulfilled_by_user),
#             )

#         stmt = stmt.where(
#             CooperativeContributionPayment.reference == reference.strip()
#         )
#         return self.db.execute(stmt).scalar_one_or_none()

#     def list_payments(
#         self,
#         *,
#         program_id: Optional[int] = None,
#         contributor_id: Optional[int] = None,
#         contribution_id: Optional[int] = None,
#         status: Optional[CooperativeContributionPaymentStatus] = None,
#         gateway: Optional[CooperativePaymentGateway] = None,
#         source: Optional[CooperativeContributionSource] = None,
#         reference: Optional[str] = None,
#         payer_email: Optional[str] = None,
#         payer_phone: Optional[str] = None,
#         skip: int = 0,
#         limit: int = 100,
#     ) -> Tuple[int, List[CooperativeContributionPayment]]:
#         """
#         List contribution payment attempts with filters.

#         Returns:
#             Tuple of (total_count, rows).
#         """
#         filters = []

#         if program_id is not None:
#             filters.append(CooperativeContributionPayment.program_id == program_id)
#         if contributor_id is not None:
#             filters.append(CooperativeContributionPayment.contributor_id == contributor_id)
#         if contribution_id is not None:
#             filters.append(CooperativeContributionPayment.contribution_id == contribution_id)
#         if status is not None:
#             filters.append(CooperativeContributionPayment.status == status)
#         if gateway is not None:
#             filters.append(CooperativeContributionPayment.gateway == gateway)
#         if source is not None:
#             filters.append(CooperativeContributionPayment.source == source)
#         if reference:
#             filters.append(CooperativeContributionPayment.reference == reference.strip())
#         if payer_email:
#             filters.append(CooperativeContributionPayment.payer_email == payer_email.strip())
#         if payer_phone:
#             filters.append(CooperativeContributionPayment.payer_phone == payer_phone.strip())

#         count_stmt = select(func.count(CooperativeContributionPayment.id))
#         if filters:
#             count_stmt = count_stmt.where(*filters)

#         total = self.db.execute(count_stmt).scalar_one()

#         stmt = (
#             select(CooperativeContributionPayment)
#             .options(
#                 selectinload(CooperativeContributionPayment.program),
#                 selectinload(CooperativeContributionPayment.contributor).selectinload(
#                     CooperativeContributor.user
#                 ),
#                 selectinload(CooperativeContributionPayment.contribution),
#                 selectinload(CooperativeContributionPayment.currency),
#                 selectinload(CooperativeContributionPayment.created_by_user),
#                 selectinload(CooperativeContributionPayment.fulfilled_by_user),
#             )
#             .order_by(CooperativeContributionPayment.id.desc())
#             .offset(skip)
#             .limit(limit)
#         )

#         if filters:
#             stmt = stmt.where(*filters)

#         rows = list(self.db.execute(stmt).scalars().all())
#         return total, rows

#     # =========================================================================
#     # PAYMENT CREATION / UPDATE
#     # =========================================================================

#     def create_contribution_payment(
#         self,
#         *,
#         program_id: int,
#         contributor_id: int,
#         gateway: CooperativePaymentGateway,
#         reference: str,
#         access_code: Optional[str],
#         authorization_url: Optional[str],
#         gateway_customer_code: Optional[str],
#         source: CooperativeContributionSource,
#         status: CooperativeContributionPaymentStatus,
#         currency_id: Optional[int],
#         amount: Decimal,
#         amount_paid: Optional[Decimal] = None,
#         gateway_amount_paid_subunit: Optional[int] = None,
#         period_start: datetime.date,
#         period_end: Optional[datetime.date],
#         payment_date: Optional[datetime.date],
#         evidence_note: Optional[str],
#         payer_email: Optional[str],
#         payer_phone: Optional[str],
#         gateway_status: Optional[str] = None,
#         paid_at: Optional[datetime.datetime] = None,
#         initialized_at: Optional[datetime.datetime] = None,
#         verification_attempted_at: Optional[datetime.datetime] = None,
#         verified_at: Optional[datetime.datetime] = None,
#         webhook_received_at: Optional[datetime.datetime] = None,
#         callback_received_at: Optional[datetime.datetime] = None,
#         gateway_response_json: Optional[Dict[str, Any]] = None,
#         initialization_payload_json: Optional[Dict[str, Any]] = None,
#         metadata_json: Optional[Dict[str, Any]] = None,
#         failure_reason: Optional[str] = None,
#         created_by_user_id: Optional[int] = None,
#         fulfilled_by_user_id: Optional[int] = None,
#         contribution_id: Optional[int] = None,
#     ) -> CooperativeContributionPayment:
#         """
#         Create a contribution payment intent/attempt record.

#         Returns:
#             Newly created CooperativeContributionPayment.
#         """
#         row = CooperativeContributionPayment(
#             program_id=program_id,
#             contributor_id=contributor_id,
#             contribution_id=contribution_id,
#             gateway=gateway,
#             reference=reference,
#             access_code=access_code,
#             authorization_url=authorization_url,
#             gateway_customer_code=gateway_customer_code,
#             source=source,
#             status=status,
#             currency_id=currency_id,
#             amount=self._d(amount),
#             amount_paid=self._d(amount_paid) if amount_paid is not None else None,
#             gateway_amount_paid_subunit=gateway_amount_paid_subunit,
#             period_start=period_start,
#             period_end=period_end,
#             payment_date=payment_date,
#             evidence_note=evidence_note,
#             payer_email=payer_email,
#             payer_phone=payer_phone,
#             gateway_status=gateway_status,
#             paid_at=paid_at,
#             initialized_at=initialized_at or self._utcnow(),
#             verification_attempted_at=verification_attempted_at,
#             verified_at=verified_at,
#             webhook_received_at=webhook_received_at,
#             callback_received_at=callback_received_at,
#             gateway_response_json=gateway_response_json,
#             initialization_payload_json=initialization_payload_json,
#             metadata_json=metadata_json,
#             failure_reason=failure_reason,
#             created_by_user_id=created_by_user_id,
#             fulfilled_by_user_id=fulfilled_by_user_id,
#         )
#         self.db.add(row)
#         self.db.flush()
#         self.db.refresh(row)
#         return row

#     def update_payment(
#         self,
#         payment: CooperativeContributionPayment,
#         *,
#         contribution_id: Optional[int] = None,
#         gateway: Optional[CooperativePaymentGateway] = None,
#         reference: Optional[str] = None,
#         access_code: Optional[str] = None,
#         authorization_url: Optional[str] = None,
#         gateway_customer_code: Optional[str] = None,
#         source: Optional[CooperativeContributionSource] = None,
#         status: Optional[CooperativeContributionPaymentStatus] = None,
#         currency_id: Optional[int] = None,
#         amount: Optional[Decimal] = None,
#         amount_paid: Optional[Decimal] = None,
#         gateway_amount_paid_subunit: Optional[int] = None,
#         period_start: Optional[datetime.date] = None,
#         period_end: Optional[datetime.date] = None,
#         payment_date: Optional[datetime.date] = None,
#         evidence_note: Optional[str] = None,
#         payer_email: Optional[str] = None,
#         payer_phone: Optional[str] = None,
#         gateway_status: Optional[str] = None,
#         paid_at: Optional[datetime.datetime] = None,
#         initialized_at: Optional[datetime.datetime] = None,
#         verification_attempted_at: Optional[datetime.datetime] = None,
#         verified_at: Optional[datetime.datetime] = None,
#         webhook_received_at: Optional[datetime.datetime] = None,
#         callback_received_at: Optional[datetime.datetime] = None,
#         gateway_response_json: Optional[Dict[str, Any]] = None,
#         initialization_payload_json: Optional[Dict[str, Any]] = None,
#         metadata_json: Optional[Dict[str, Any]] = None,
#         failure_reason: Optional[str] = None,
#         created_by_user_id: Optional[int] = None,
#         fulfilled_by_user_id: Optional[int] = None,
#     ) -> CooperativeContributionPayment:
#         """
#         Update mutable fields of a payment record.

#         Returns:
#             Updated payment record.
#         """
#         if contribution_id is not None:
#             payment.contribution_id = contribution_id
#         if gateway is not None:
#             payment.gateway = gateway
#         if reference is not None:
#             payment.reference = reference
#         if access_code is not None:
#             payment.access_code = access_code
#         if authorization_url is not None:
#             payment.authorization_url = authorization_url
#         if gateway_customer_code is not None:
#             payment.gateway_customer_code = gateway_customer_code
#         if source is not None:
#             payment.source = source
#         if status is not None:
#             payment.status = status
#         if currency_id is not None:
#             payment.currency_id = currency_id
#         if amount is not None:
#             payment.amount = self._d(amount)
#         if amount_paid is not None:
#             payment.amount_paid = self._d(amount_paid)
#         if gateway_amount_paid_subunit is not None:
#             payment.gateway_amount_paid_subunit = gateway_amount_paid_subunit
#         if period_start is not None:
#             payment.period_start = period_start
#         if period_end is not None:
#             payment.period_end = period_end
#         if payment_date is not None:
#             payment.payment_date = payment_date
#         if evidence_note is not None:
#             payment.evidence_note = evidence_note
#         if payer_email is not None:
#             payment.payer_email = payer_email
#         if payer_phone is not None:
#             payment.payer_phone = payer_phone
#         if gateway_status is not None:
#             payment.gateway_status = gateway_status
#         if paid_at is not None:
#             payment.paid_at = paid_at
#         if initialized_at is not None:
#             payment.initialized_at = initialized_at
#         if verification_attempted_at is not None:
#             payment.verification_attempted_at = verification_attempted_at
#         if verified_at is not None:
#             payment.verified_at = verified_at
#         if webhook_received_at is not None:
#             payment.webhook_received_at = webhook_received_at
#         if callback_received_at is not None:
#             payment.callback_received_at = callback_received_at
#         if gateway_response_json is not None:
#             payment.gateway_response_json = gateway_response_json
#         if initialization_payload_json is not None:
#             payment.initialization_payload_json = initialization_payload_json
#         if metadata_json is not None:
#             payment.metadata_json = metadata_json
#         if failure_reason is not None:
#             payment.failure_reason = failure_reason
#         if created_by_user_id is not None:
#             payment.created_by_user_id = created_by_user_id
#         if fulfilled_by_user_id is not None:
#             payment.fulfilled_by_user_id = fulfilled_by_user_id

#         self.db.flush()
#         self.db.refresh(payment)
#         return payment

#     def update_payment_reconciliation(
#         self,
#         payment: CooperativeContributionPayment,
#         *,
#         status: CooperativeContributionPaymentStatus,
#         gateway_status: Optional[str],
#         amount_paid: Optional[Decimal],
#         gateway_amount_paid_subunit: Optional[int],
#         payment_date: Optional[datetime.date],
#         paid_at: Optional[datetime.datetime] = None,
#         verification_attempted_at: Optional[datetime.datetime] = None,
#         verified_at: Optional[datetime.datetime] = None,
#         webhook_received_at: Optional[datetime.datetime] = None,
#         callback_received_at: Optional[datetime.datetime] = None,
#         gateway_response_json: Optional[Dict[str, Any]] = None,
#         metadata_json: Optional[Dict[str, Any]] = None,
#         failure_reason: Optional[str] = None,
#         contribution_id: Optional[int] = None,
#         fulfilled_by_user_id: Optional[int] = None,
#     ) -> CooperativeContributionPayment:
#         """
#         Update a payment record after reconciliation or verification.

#         Returns:
#             Updated payment record.
#         """
#         payment.status = status
#         payment.gateway_status = gateway_status
#         payment.amount_paid = self._d(amount_paid) if amount_paid is not None else None
#         payment.gateway_amount_paid_subunit = gateway_amount_paid_subunit

#         if payment_date is not None:
#             payment.payment_date = payment_date
#         if paid_at is not None:
#             payment.paid_at = paid_at
#         if verification_attempted_at is not None:
#             payment.verification_attempted_at = verification_attempted_at
#         if verified_at is not None:
#             payment.verified_at = verified_at
#         if webhook_received_at is not None:
#             payment.webhook_received_at = webhook_received_at
#         if callback_received_at is not None:
#             payment.callback_received_at = callback_received_at
#         if gateway_response_json is not None:
#             payment.gateway_response_json = gateway_response_json
#         if metadata_json is not None:
#             payment.metadata_json = metadata_json
#         if failure_reason is not None:
#             payment.failure_reason = failure_reason
#         if contribution_id is not None:
#             payment.contribution_id = contribution_id
#         if fulfilled_by_user_id is not None:
#             payment.fulfilled_by_user_id = fulfilled_by_user_id

#         self.db.flush()
#         self.db.refresh(payment)
#         return payment

#     # =========================================================================
#     # PAYMENT VERIFICATION RECORDS
#     # =========================================================================

#     def create_payment_verification(
#         self,
#         *,
#         program_id: int,
#         purpose: CooperativePaymentPurpose,
#         verification_status: CooperativeVerificationStatus,
#         contributor_id: Optional[int],
#         amount: Decimal,
#         currency_id: Optional[int],
#         payment_reference: Optional[str],
#         payment_channel: Optional[str],
#         gateway_name: Optional[str],
#         gateway_event_id: Optional[str],
#         evidence_url: Optional[str],
#         note: Optional[str],
#         contribution_id: Optional[int],
#         loan_repayment_id: Optional[int],
#         verified_by_user_id: Optional[int],
#         verified_at: Optional[datetime.datetime] = None,
#         rejection_reason: Optional[str] = None,
#     ) -> CooperativePaymentVerification:
#         """
#         Create a cooperative payment verification record.

#         Returns:
#             Newly created CooperativePaymentVerification.
#         """
#         row = CooperativePaymentVerification(
#             program_id=program_id,
#             purpose=purpose,
#             verification_status=verification_status,
#             contributor_id=contributor_id,
#             amount=self._d(amount),
#             currency_id=currency_id,
#             payment_reference=payment_reference,
#             payment_channel=payment_channel,
#             gateway_name=gateway_name,
#             gateway_event_id=gateway_event_id,
#             evidence_url=evidence_url,
#             note=note,
#             contribution_id=contribution_id,
#             loan_repayment_id=loan_repayment_id,
#             verified_by_user_id=verified_by_user_id,
#             verified_at=verified_at or (self._utcnow() if verified_by_user_id else None),
#             rejection_reason=rejection_reason,
#         )
#         self.db.add(row)
#         self.db.flush()
#         self.db.refresh(row)
#         return row

#     # =========================================================================
#     # WALLET / LEDGER POSTING HELPERS
#     # =========================================================================

#     def find_existing_wallet_post_for_contribution(
#         self,
#         contribution_id: int,
#     ) -> Optional[CooperativeWalletTransaction]:
#         """
#         Find an existing wallet transaction created from a contribution.

#         Returns:
#             CooperativeWalletTransaction or None.
#         """
#         stmt = select(CooperativeWalletTransaction).where(
#             CooperativeWalletTransaction.reference_table == "cooperative_contributions",
#             CooperativeWalletTransaction.reference_id == contribution_id,
#             CooperativeWalletTransaction.tx_type
#             == CooperativeWalletTxType.CONTRIBUTION_CREDIT,
#         )
#         return self.db.execute(stmt).scalar_one_or_none()

#     def find_existing_ledger_post_for_contribution(
#         self,
#         contribution_id: int,
#     ) -> Optional[CooperativeMemberLedgerEntry]:
#         """
#         Find an existing member ledger entry created from a contribution.

#         Returns:
#             CooperativeMemberLedgerEntry or None.
#         """
#         stmt = select(CooperativeMemberLedgerEntry).where(
#             CooperativeMemberLedgerEntry.reference_table == "cooperative_contributions",
#             CooperativeMemberLedgerEntry.reference_id == contribution_id,
#             CooperativeMemberLedgerEntry.tx_type == "CONTRIBUTION_CREDIT",
#         )
#         return self.db.execute(stmt).scalar_one_or_none()

#     def create_wallet_transaction_for_contribution(
#         self,
#         *,
#         program_id: int,
#         contributor_id: int,
#         currency_id: Optional[int],
#         amount: Decimal,
#         balance_before: Decimal,
#         balance_after: Decimal,
#         created_by_user_id: Optional[int],
#         reference_id: int,
#         narration: str,
#     ) -> CooperativeWalletTransaction:
#         """
#         Create wallet transaction for a verified contribution.

#         Returns:
#             Newly created CooperativeWalletTransaction.
#         """
#         row = CooperativeWalletTransaction(
#             program_id=program_id,
#             contributor_id=contributor_id,
#             tx_type=CooperativeWalletTxType.CONTRIBUTION_CREDIT,
#             direction="CREDIT",
#             amount=self._d(amount),
#             currency_id=currency_id,
#             reference_table="cooperative_contributions",
#             reference_id=reference_id,
#             narration=narration,
#             balance_before=self._d(balance_before),
#             balance_after=self._d(balance_after),
#             created_by_user_id=created_by_user_id,
#         )
#         self.db.add(row)
#         self.db.flush()
#         self.db.refresh(row)
#         return row

#     def create_member_ledger_entry_for_contribution(
#         self,
#         *,
#         program_id: int,
#         contributor_id: int,
#         amount: Decimal,
#         entry_date: datetime.date,
#         balance_before: Decimal,
#         balance_after: Decimal,
#         created_by_user_id: Optional[int],
#         reference_id: int,
#         reference_no: Optional[str],
#         narration: str,
#     ) -> CooperativeMemberLedgerEntry:
#         """
#         Create member ledger entry for a verified contribution.

#         Returns:
#             Newly created CooperativeMemberLedgerEntry.
#         """
#         row = CooperativeMemberLedgerEntry(
#             program_id=program_id,
#             contributor_id=contributor_id,
#             entry_date=entry_date,
#             tx_type="CONTRIBUTION_CREDIT",
#             direction="CREDIT",
#             amount=self._d(amount),
#             balance_before=self._d(balance_before),
#             balance_after=self._d(balance_after),
#             reference_table="cooperative_contributions",
#             reference_id=reference_id,
#             reference_no=reference_no,
#             narration=narration,
#             created_by_user_id=created_by_user_id,
#         )
#         self.db.add(row)
#         self.db.flush()
#         self.db.refresh(row)
#         return row

#     # =========================================================================
#     # CACHED BALANCE RECOMPUTATION
#     # =========================================================================

#     def sum_verified_contributions(
#         self,
#         contributor_id: int,
#     ) -> Decimal:
#         """
#         Sum all VERIFIED contributions for a contributor.

#         Returns:
#             Sum of verified contribution amounts.
#         """
#         stmt = select(
#             func.coalesce(func.sum(CooperativeContribution.amount), 0)
#         ).where(
#             CooperativeContribution.contributor_id == contributor_id,
#             CooperativeContribution.status == CooperativeVerificationStatus.VERIFIED,
#         )
#         value = self.db.execute(stmt).scalar_one()
#         return self._d(value)

#     def sum_wallet_balance(
#         self,
#         contributor_id: int,
#     ) -> Decimal:
#         """
#         Recompute wallet balance from wallet transactions.

#         Returns:
#             Recomputed wallet balance.
#         """
#         stmt = select(
#             CooperativeWalletTransaction.direction,
#             CooperativeWalletTransaction.amount,
#         ).where(CooperativeWalletTransaction.contributor_id == contributor_id)

#         rows = self.db.execute(stmt).all()

#         balance = Decimal("0.00")
#         for direction, amount in rows:
#             amt = self._d(amount)
#             if (direction or "").upper() == "CREDIT":
#                 balance += amt
#             else:
#                 balance -= amt

#         return self._d(balance)

#     def update_contributor_cached_balances(
#         self,
#         contributor: CooperativeContributor,
#         *,
#         contribution_balance_cached: Decimal,
#         wallet_balance_cached: Decimal,
#         outstanding_loan_balance_cached: Optional[Decimal] = None,
#     ) -> CooperativeContributor:
#         """
#         Update contributor cached balances.

#         Returns:
#             Updated contributor.
#         """
#         contributor.contribution_balance_cached = self._d(contribution_balance_cached)
#         contributor.wallet_balance_cached = self._d(wallet_balance_cached)

#         if outstanding_loan_balance_cached is not None:
#             contributor.outstanding_loan_balance_cached = self._d(
#                 outstanding_loan_balance_cached
#             )

#         self.db.flush()
#         self.db.refresh(contributor)
#         return contributor

#     def recompute_and_update_contributor_cached_balances(
#         self,
#         contributor_id: int,
#     ) -> CooperativeContributor:
#         """
#         Recompute and persist contributor cached balances.

#         Returns:
#             Updated contributor ORM instance.

#         Raises:
#             ValueError: If contributor does not exist.
#         """
#         contributor = self.get_contributor_by_id(
#             contributor_id,
#             with_user=True,
#             with_program=True,
#             with_bank_account=True,
#         )
#         if contributor is None:
#             raise ValueError("Contributor not found.")

#         contribution_total = self.sum_verified_contributions(contributor_id)
#         wallet_total = self.sum_wallet_balance(contributor_id)

#         contributor.contribution_balance_cached = contribution_total
#         contributor.wallet_balance_cached = wallet_total

#         self.db.flush()
#         self.db.refresh(contributor)
#         return contributor

#     # =========================================================================
#     # NOTIFICATIONS
#     # =========================================================================

#     def create_notification(
#         self,
#         *,
#         program_id: int,
#         contributor_id: Optional[int],
#         user_id: Optional[int],
#         channel: CooperativeNotificationChannel,
#         subject: Optional[str],
#         message: str,
#         reference_table: Optional[str],
#         reference_id: Optional[int],
#         status: CooperativeNotificationStatus = CooperativeNotificationStatus.PENDING,
#         scheduled_at: Optional[datetime.datetime] = None,
#         sent_at: Optional[datetime.datetime] = None,
#         read_at: Optional[datetime.datetime] = None,
#         error_message: Optional[str] = None,
#     ) -> CooperativeNotification:
#         """
#         Create a cooperative notification row.

#         Returns:
#             Newly created CooperativeNotification.
#         """
#         row = CooperativeNotification(
#             program_id=program_id,
#             contributor_id=contributor_id,
#             user_id=user_id,
#             channel=channel,
#             status=status,
#             subject=subject,
#             message=message,
#             reference_table=reference_table,
#             reference_id=reference_id,
#             scheduled_at=scheduled_at,
#             sent_at=sent_at,
#             read_at=read_at,
#             error_message=error_message,
#         )
#         self.db.add(row)
#         self.db.flush()
#         self.db.refresh(row)
#         return row

#     def create_contribution_status_notification(
#         self,
#         *,
#         contribution_id: int,
#         channel: CooperativeNotificationChannel = CooperativeNotificationChannel.EMAIL,
#         subject: Optional[str],
#         message: str,
#         status: CooperativeNotificationStatus = CooperativeNotificationStatus.PENDING,
#         scheduled_at: Optional[datetime.datetime] = None,
#         sent_at: Optional[datetime.datetime] = None,
#         error_message: Optional[str] = None,
#     ) -> CooperativeNotification:
#         """
#         Create a contribution-specific notification row for the contributor.

#         This helper is used to record the fact that a contribution-related
#         notification should be or has been sent.

#         Typical usage
#         -------------
#         After contribution creation or status update, the service can:
#         - get recipient context
#         - send email via SMTP utility
#         - call this helper to persist the notification record

#         Args:
#             contribution_id: Contribution primary key.
#             channel: Notification channel. Default is EMAIL.
#             subject: Notification subject.
#             message: Notification message body.
#             status: Initial notification status.
#             scheduled_at: Optional scheduled timestamp.
#             sent_at: Optional sent timestamp.
#             error_message: Optional failure reason.

#         Returns:
#             Newly created CooperativeNotification.

#         Raises:
#             ValueError: If the contribution does not exist.
#         """
#         context = self.get_contribution_notification_context(contribution_id)
#         if context is None:
#             raise ValueError("Contribution not found for notification creation.")

#         row = CooperativeNotification(
#             program_id=context["program_id"],
#             contributor_id=context["contributor_id"],
#             user_id=context["user_id"],
#             channel=channel,
#             status=status,
#             subject=subject,
#             message=message,
#             reference_table="cooperative_contributions",
#             reference_id=contribution_id,
#             scheduled_at=scheduled_at,
#             sent_at=sent_at,
#             error_message=error_message,
#         )
#         self.db.add(row)
#         self.db.flush()
#         self.db.refresh(row)
#         return row

#     def mark_notification_sent(
#         self,
#         notification: CooperativeNotification,
#         *,
#         sent_at: Optional[datetime.datetime] = None,
#     ) -> CooperativeNotification:
#         """
#         Mark a notification as sent.

#         Returns:
#             Updated notification.
#         """
#         notification.status = CooperativeNotificationStatus.SENT
#         notification.sent_at = sent_at or self._utcnow()

#         self.db.flush()
#         self.db.refresh(notification)
#         return notification

#     def mark_notification_failed(
#         self,
#         notification: CooperativeNotification,
#         *,
#         error_message: Optional[str],
#     ) -> CooperativeNotification:
#         """
#         Mark a notification as failed.

#         Returns:
#             Updated notification.
#         """
#         notification.status = CooperativeNotificationStatus.FAILED
#         notification.error_message = error_message

#         self.db.flush()
#         self.db.refresh(notification)
#         return notification

#     def mark_notification_read(
#         self,
#         notification: CooperativeNotification,
#         *,
#         read_at: Optional[datetime.datetime] = None,
#     ) -> CooperativeNotification:
#         """
#         Mark a notification as read.

#         Returns:
#             Updated notification.
#         """
#         notification.status = CooperativeNotificationStatus.READ
#         notification.read_at = read_at or self._utcnow()

#         self.db.flush()
#         self.db.refresh(notification)
#         return notification

#     # =========================================================================
#     # AUDIT LOGGING
#     # =========================================================================

#     def create_audit_log(
#         self,
#         *,
#         user_id: Optional[int],
#         action: ActionEnum,
#         model: str,
#         model_id: int,
#         changes: Optional[str],
#     ) -> AuditLog:
#         """
#         Create an audit log entry.

#         Returns:
#             Newly created AuditLog.
#         """
#         row = AuditLog(
#             user_id=user_id,
#             action=action,
#             model=model,
#             model_id=model_id,
#             changes=changes,
#         )
#         self.db.add(row)
#         self.db.flush()
#         self.db.refresh(row)
#         return row

#     # =========================================================================
#     # SESSION / TRANSACTION CONTROL
#     # =========================================================================

#     def flush(self) -> None:
#         """
#         Flush current unit of work to the database without committing.
#         """
#         self.db.flush()

#     def refresh(self, instance: Any) -> None:
#         """
#         Refresh an ORM instance from the database.

#         Args:
#             instance: ORM instance to refresh.
#         """
#         self.db.refresh(instance)

#     def commit(self) -> None:
#         """
#         Commit the current transaction.
#         """
#         self.db.commit()

#     def rollback(self) -> None:
#         """
#         Roll back the current transaction.
#         """
#         self.db.rollback()
