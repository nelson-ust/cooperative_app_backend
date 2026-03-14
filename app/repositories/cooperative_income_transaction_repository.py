# repositories/cooperative_income_transaction_repository.py
from __future__ import annotations

"""
repositories/cooperative_income_transaction_repository.py

Persistence repository for the Cooperative Income Transaction Module.

Responsibilities
----------------
This repository centralizes database-facing operations for:
- creating income transactions
- fetching by id
- listing with filters
- verifying / rejecting
- validating program / contribution / loan / currency references
- role lookup support for service-level authorization checks
- basic reporting aggregates
- audit logging

Architectural boundary
----------------------
This repository does not:
- perform authorization decisions
- raise HTTP-specific transport errors
- manage route-level request parsing

Those responsibilities belong to the service and route layers.
"""

import datetime
from collections import defaultdict
from decimal import Decimal
from typing import Any, Dict, List, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models.all_models import (
    ActionEnum,
    AuditLog,
    CooperativeContribution,
    CooperativeIncomeSourceType,
    CooperativeIncomeTransaction,
    CooperativeLoan,
    CooperativeProgram,
    CooperativeVerificationStatus,
    Currency,
    Role,
    User,
    UserRoleAssociation,
)


class CooperativeIncomeTransactionRepository:
    """
    Repository for cooperative income transaction persistence and reporting.
    """

    def __init__(self, db: Session) -> None:
        """
        Initialize the repository.

        Args:
            db: Active SQLAlchemy session.
        """
        self.db = db

    # =========================================================================
    # INTERNAL HELPERS
    # =========================================================================

    @staticmethod
    def _utcnow() -> datetime.datetime:
        """
        Return current UTC datetime.

        Returns:
            Naive UTC datetime.
        """
        return datetime.datetime.utcnow()

    @staticmethod
    def _money(value: Any) -> Decimal:
        """
        Normalize numeric values into Decimal.

        Args:
            value: Raw DB aggregate or numeric value.

        Returns:
            Decimal value.
        """
        if value is None:
            return Decimal("0.00")
        if isinstance(value, Decimal):
            return value
        return Decimal(str(value))

    @staticmethod
    def _enum_value(value: Any) -> str:
        """
        Convert enum or scalar into displayable string.

        Args:
            value: Enum or scalar.

        Returns:
            String value.
        """
        if hasattr(value, "value"):
            return str(value.value)
        return str(value)

    def _apply_list_filters(
        self,
        stmt,
        *,
        program_id: Optional[int] = None,
        currency_id: Optional[int] = None,
        source_type: Optional[CooperativeIncomeSourceType] = None,
        verification_status: Optional[CooperativeVerificationStatus] = None,
        date_from=None,
        date_to=None,
    ):
        """
        Apply shared list/report filters.

        Args:
            stmt: SQLAlchemy selectable.
            program_id: Optional program filter.
            currency_id: Optional currency filter.
            source_type: Optional source-type filter.
            verification_status: Optional verification filter.
            date_from: Optional inclusive lower bound.
            date_to: Optional inclusive upper bound.

        Returns:
            Updated statement.
        """
        if program_id is not None:
            stmt = stmt.where(CooperativeIncomeTransaction.program_id == program_id)

        if currency_id is not None:
            stmt = stmt.where(CooperativeIncomeTransaction.currency_id == currency_id)

        if source_type is not None:
            stmt = stmt.where(CooperativeIncomeTransaction.source_type == source_type)

        if verification_status is not None:
            stmt = stmt.where(
                CooperativeIncomeTransaction.verification_status == verification_status
            )

        if date_from is not None:
            stmt = stmt.where(CooperativeIncomeTransaction.transaction_date >= date_from)

        if date_to is not None:
            stmt = stmt.where(CooperativeIncomeTransaction.transaction_date <= date_to)

        return stmt

    # =========================================================================
    # TRANSACTION HELPERS
    # =========================================================================

    def commit(self) -> None:
        """
        Commit current transaction.
        """
        self.db.commit()

    def rollback(self) -> None:
        """
        Roll back current transaction.
        """
        self.db.rollback()

    # =========================================================================
    # BASIC LOOKUPS
    # =========================================================================

    def get_program(self, program_id: int) -> Optional[CooperativeProgram]:
        """
        Fetch a cooperative program by ID.
        """
        stmt = select(CooperativeProgram).where(CooperativeProgram.id == program_id)
        return self.db.execute(stmt).scalar_one_or_none()

    def get_currency(self, currency_id: int) -> Optional[Currency]:
        """
        Fetch a currency by ID.
        """
        stmt = select(Currency).where(Currency.id == currency_id)
        return self.db.execute(stmt).scalar_one_or_none()

    def get_contribution(self, contribution_id: int) -> Optional[CooperativeContribution]:
        """
        Fetch a contribution by ID.
        """
        stmt = select(CooperativeContribution).where(CooperativeContribution.id == contribution_id)
        return self.db.execute(stmt).scalar_one_or_none()

    def get_loan(self, loan_id: int) -> Optional[CooperativeLoan]:
        """
        Fetch a loan by ID.
        """
        stmt = select(CooperativeLoan).where(CooperativeLoan.id == loan_id)
        return self.db.execute(stmt).scalar_one_or_none()

    def get_user_by_id(self, user_id: int) -> Optional[User]:
        """
        Fetch a user by ID.
        """
        stmt = select(User).where(User.id == user_id)
        return self.db.execute(stmt).scalar_one_or_none()

    def user_has_role(self, user_id: int, role_code: str) -> bool:
        """
        Check whether a user has a specified role.

        Args:
            user_id: User primary key.
            role_code: Role code such as FINANCIAL_SECRETARY.

        Returns:
            True if user has the role.
        """
        stmt = (
            select(func.count(UserRoleAssociation.id))
            .join(Role, Role.id == UserRoleAssociation.role_id)
            .where(
                UserRoleAssociation.user_id == user_id,
                Role.code == role_code.strip().upper(),
            )
        )
        count = self.db.execute(stmt).scalar_one()
        return bool(count)

    # =========================================================================
    # CRUD
    # =========================================================================

    def create_income_transaction(
        self,
        *,
        program_id: int,
        source_type: CooperativeIncomeSourceType,
        amount: Decimal,
        currency_id: Optional[int],
        transaction_date,
        reference: Optional[str],
        description: Optional[str],
        verification_status: Optional[CooperativeVerificationStatus],
        created_by_user_id: Optional[int],
        contribution_id: Optional[int],
        loan_id: Optional[int],
    ) -> CooperativeIncomeTransaction:
        """
        Create and flush an income transaction row.

        Returns:
            Newly created ORM row.
        """
        row = CooperativeIncomeTransaction(
            program_id=program_id,
            source_type=source_type,
            amount=amount,
            currency_id=currency_id,
            transaction_date=transaction_date,
            reference=reference,
            description=description,
            verification_status=verification_status,
            created_by_user_id=created_by_user_id,
            contribution_id=contribution_id,
            loan_id=loan_id,
        )
        self.db.add(row)
        self.db.flush()
        self.db.refresh(row)
        return row

    def get_income_transaction_by_id(
        self,
        income_transaction_id: int,
    ) -> Optional[CooperativeIncomeTransaction]:
        """
        Fetch one income transaction by ID.
        """
        stmt = (
            select(CooperativeIncomeTransaction)
            .options(selectinload(CooperativeIncomeTransaction.currency))
            .where(CooperativeIncomeTransaction.id == income_transaction_id)
        )
        return self.db.execute(stmt).scalar_one_or_none()

    def list_income_transactions(
        self,
        *,
        program_id: Optional[int] = None,
        currency_id: Optional[int] = None,
        source_type: Optional[CooperativeIncomeSourceType] = None,
        verification_status: Optional[CooperativeVerificationStatus] = None,
        date_from=None,
        date_to=None,
        skip: int = 0,
        limit: int = 100,
    ) -> List[CooperativeIncomeTransaction]:
        """
        List income transactions using filter criteria.

        Returns:
            Matching ORM rows.
        """
        stmt = (
            select(CooperativeIncomeTransaction)
            .options(selectinload(CooperativeIncomeTransaction.currency))
            .order_by(
                CooperativeIncomeTransaction.transaction_date.desc(),
                CooperativeIncomeTransaction.id.desc(),
            )
        )
        stmt = self._apply_list_filters(
            stmt,
            program_id=program_id,
            currency_id=currency_id,
            source_type=source_type,
            verification_status=verification_status,
            date_from=date_from,
            date_to=date_to,
        )
        stmt = stmt.offset(skip).limit(limit)
        return list(self.db.execute(stmt).scalars().all())

    def count_income_transactions(
        self,
        *,
        program_id: Optional[int] = None,
        currency_id: Optional[int] = None,
        source_type: Optional[CooperativeIncomeSourceType] = None,
        verification_status: Optional[CooperativeVerificationStatus] = None,
        date_from=None,
        date_to=None,
    ) -> int:
        """
        Count income transactions using the same filters as list.
        """
        stmt = select(func.count(CooperativeIncomeTransaction.id))
        stmt = self._apply_list_filters(
            stmt,
            program_id=program_id,
            currency_id=currency_id,
            source_type=source_type,
            verification_status=verification_status,
            date_from=date_from,
            date_to=date_to,
        )
        return int(self.db.execute(stmt).scalar_one() or 0)

    def mark_verified(
        self,
        income_transaction: CooperativeIncomeTransaction,
        *,
        verified_by_user_id: int,
    ) -> CooperativeIncomeTransaction:
        """
        Mark an income transaction as verified.

        Args:
            income_transaction: Target row.
            verified_by_user_id: Acting reviewer ID.

        Returns:
            Updated row.
        """
        income_transaction.verification_status = CooperativeVerificationStatus.VERIFIED
        income_transaction.verified_by_user_id = verified_by_user_id
        income_transaction.verified_at = self._utcnow()

        self.db.flush()
        self.db.refresh(income_transaction)
        return income_transaction

    def mark_rejected(
        self,
        income_transaction: CooperativeIncomeTransaction,
        *,
        verified_by_user_id: int,
    ) -> CooperativeIncomeTransaction:
        """
        Mark an income transaction as rejected.

        Args:
            income_transaction: Target row.
            verified_by_user_id: Acting reviewer ID.

        Returns:
            Updated row.
        """
        income_transaction.verification_status = CooperativeVerificationStatus.REJECTED
        income_transaction.verified_by_user_id = verified_by_user_id
        income_transaction.verified_at = self._utcnow()

        self.db.flush()
        self.db.refresh(income_transaction)
        return income_transaction

    # =========================================================================
    # REPORTING
    # =========================================================================

    def get_income_transaction_summary(
        self,
        *,
        program_id: Optional[int] = None,
        currency_id: Optional[int] = None,
        source_type: Optional[CooperativeIncomeSourceType] = None,
        verification_status: Optional[CooperativeVerificationStatus] = None,
        date_from=None,
        date_to=None,
    ) -> Dict[str, Any]:
        """
        Build an aggregate summary for income transactions.

        Returns:
            Dictionary containing totals and group breakdowns.
        """
        stmt = (
            select(CooperativeIncomeTransaction)
            .options(selectinload(CooperativeIncomeTransaction.currency))
        )
        stmt = self._apply_list_filters(
            stmt,
            program_id=program_id,
            currency_id=currency_id,
            source_type=source_type,
            verification_status=verification_status,
            date_from=date_from,
            date_to=date_to,
        )

        rows = list(self.db.execute(stmt).scalars().all())

        total_amount = Decimal("0.00")
        verified_amount = Decimal("0.00")
        pending_amount = Decimal("0.00")
        rejected_amount = Decimal("0.00")

        status_counts: Dict[str, int] = defaultdict(int)
        status_amounts: Dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))

        source_counts: Dict[str, int] = defaultdict(int)
        source_amounts: Dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))

        currency_counts: Dict[str, int] = defaultdict(int)
        currency_amounts: Dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
        currency_meta: Dict[str, Dict[str, Any]] = {}

        monthly_counts: Dict[str, int] = defaultdict(int)
        monthly_amounts: Dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))

        for row in rows:
            amount = self._money(row.amount)
            total_amount += amount

            status_key = self._enum_value(row.verification_status) if row.verification_status else "UNVERIFIED"
            source_key = self._enum_value(row.source_type)

            currency_key = str(row.currency_id) if row.currency_id is not None else "NULL"
            currency_symbol = row.currency.symbol if getattr(row, "currency", None) else None

            status_counts[status_key] += 1
            status_amounts[status_key] += amount

            source_counts[source_key] += 1
            source_amounts[source_key] += amount

            currency_counts[currency_key] += 1
            currency_amounts[currency_key] += amount
            currency_meta[currency_key] = {
                "currency_id": row.currency_id,
                "currency_symbol": currency_symbol,
            }

            month_key = row.transaction_date.strftime("%Y-%m")
            monthly_counts[month_key] += 1
            monthly_amounts[month_key] += amount

            if row.verification_status == CooperativeVerificationStatus.VERIFIED:
                verified_amount += amount
            elif row.verification_status == CooperativeVerificationStatus.PENDING:
                pending_amount += amount
            elif row.verification_status == CooperativeVerificationStatus.REJECTED:
                rejected_amount += amount

        return {
            "program_id": program_id,
            "currency_id": currency_id,
            "source_type": source_type,
            "verification_status": verification_status,
            "date_from": date_from,
            "date_to": date_to,
            "total_count": len(rows),
            "total_amount": total_amount,
            "verified_amount": verified_amount,
            "pending_amount": pending_amount,
            "rejected_amount": rejected_amount,
            "status_breakdown": [
                {"status": key, "count": status_counts[key], "amount": status_amounts[key]}
                for key in sorted(status_counts.keys())
            ],
            "source_breakdown": [
                {"source_type": key, "count": source_counts[key], "amount": source_amounts[key]}
                for key in sorted(source_counts.keys())
            ],
            "currency_breakdown": [
                {
                    "currency_id": currency_meta[key]["currency_id"],
                    "currency_symbol": currency_meta[key]["currency_symbol"],
                    "count": currency_counts[key],
                    "amount": currency_amounts[key],
                }
                for key in sorted(currency_counts.keys())
            ],
            "monthly_trend": [
                {
                    "period_label": key,
                    "count": monthly_counts[key],
                    "amount": monthly_amounts[key],
                }
                for key in sorted(monthly_counts.keys())
            ],
        }

    # =========================================================================
    # AUDIT
    # =========================================================================

    def create_audit_log(
        self,
        *,
        user_id: Optional[int],
        action: ActionEnum,
        model: str,
        model_id: int,
        changes: Optional[str] = None,
    ) -> AuditLog:
        """
        Persist an audit log row.

        Args:
            user_id: Acting user.
            action: Audit action.
            model: Model/entity name.
            model_id: Target record ID.
            changes: Serialized change description.

        Returns:
            AuditLog row.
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