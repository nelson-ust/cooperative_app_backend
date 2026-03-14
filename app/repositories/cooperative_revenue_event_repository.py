# repositories/cooperative_revenue_event_repository.py
from __future__ import annotations

"""
repositories/cooperative_revenue_event_repository.py

Persistence repository for the Cooperative Revenue Event Module.

Responsibilities
----------------
This repository centralizes database-facing logic for:
- creating revenue events
- fetching revenue events by id
- listing revenue events with filters
- updating revenue events
- counting and aggregating revenue events
- fetching dividend/profit distribution runs for source calculations
- audit logging support
- validating referenced program/currency/user records

Architectural boundary
----------------------
The repository does not:
- perform authorization decisions
- raise HTTP-layer transport responses
- apply route-level request parsing

Those belong to the service and route layers.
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
    CooperativeDistributionStatus,
    CooperativeDividendRun,
    CooperativeDividendRunStatus,
    CooperativeProgram,
    CooperativeProfitDistributionRun,
    CooperativeRevenueEvent,
    CooperativeRevenueType,
    Currency,
    Role,
    User,
    UserRoleAssociation,
)


class CooperativeRevenueEventRepository:
    """
    Repository for revenue event persistence and reporting.
    """

    def __init__(self, db: Session) -> None:
        """
        Initialize repository with a DB session.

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
        Return the current UTC datetime.
        """
        return datetime.datetime.utcnow()

    @staticmethod
    def _money(value: Any) -> Decimal:
        """
        Normalize numeric values to Decimal.
        """
        if value is None:
            return Decimal("0.00")
        if isinstance(value, Decimal):
            return value
        return Decimal(str(value))

    @staticmethod
    def _enum_value(value: Any) -> str:
        """
        Convert enum or raw value to string.
        """
        if hasattr(value, "value"):
            return str(value.value)
        return str(value)

    def _apply_filters(
        self,
        stmt,
        *,
        program_id: Optional[int] = None,
        revenue_type: Optional[CooperativeRevenueType] = None,
        currency_id: Optional[int] = None,
        date_from=None,
        date_to=None,
    ):
        """
        Apply shared revenue event filters.

        Args:
            stmt: SQLAlchemy selectable.
            program_id: Optional program filter.
            revenue_type: Optional revenue type filter.
            currency_id: Optional currency filter.
            date_from: Optional lower date bound.
            date_to: Optional upper date bound.

        Returns:
            Updated SQLAlchemy statement.
        """
        if program_id is not None:
            stmt = stmt.where(CooperativeRevenueEvent.program_id == program_id)
        if revenue_type is not None:
            stmt = stmt.where(CooperativeRevenueEvent.revenue_type == revenue_type)
        if currency_id is not None:
            stmt = stmt.where(CooperativeRevenueEvent.currency_id == currency_id)
        if date_from is not None:
            stmt = stmt.where(CooperativeRevenueEvent.event_date >= date_from)
        if date_to is not None:
            stmt = stmt.where(CooperativeRevenueEvent.event_date <= date_to)
        return stmt

    # =========================================================================
    # TRANSACTION HELPERS
    # =========================================================================

    def commit(self) -> None:
        """
        Commit current DB transaction.
        """
        self.db.commit()

    def rollback(self) -> None:
        """
        Roll back current DB transaction.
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

    def get_user_by_id(self, user_id: int) -> Optional[User]:
        """
        Fetch a user by ID.
        """
        stmt = select(User).where(User.id == user_id)
        return self.db.execute(stmt).scalar_one_or_none()

    def user_has_role(self, user_id: int, role_code: str) -> bool:
        """
        Check whether a user has a given role code.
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

    def create_revenue_event(
        self,
        *,
        program_id: int,
        revenue_type: CooperativeRevenueType,
        currency_id: Optional[int],
        amount: Decimal,
        event_date,
        reference: Optional[str],
        note: Optional[str],
    ) -> CooperativeRevenueEvent:
        """
        Create and flush a revenue event row.
        """
        row = CooperativeRevenueEvent(
            program_id=program_id,
            revenue_type=revenue_type,
            currency_id=currency_id,
            amount=amount,
            event_date=event_date,
            reference=reference,
            note=note,
        )
        self.db.add(row)
        self.db.flush()
        self.db.refresh(row)
        return row

    def get_revenue_event_by_id(
        self,
        revenue_event_id: int,
    ) -> Optional[CooperativeRevenueEvent]:
        """
        Fetch one revenue event by ID.
        """
        stmt = (
            select(CooperativeRevenueEvent)
            .options(selectinload(CooperativeRevenueEvent.currency))
            .where(CooperativeRevenueEvent.id == revenue_event_id)
        )
        return self.db.execute(stmt).scalar_one_or_none()

    def list_revenue_events(
        self,
        *,
        program_id: Optional[int] = None,
        revenue_type: Optional[CooperativeRevenueType] = None,
        currency_id: Optional[int] = None,
        date_from=None,
        date_to=None,
        skip: int = 0,
        limit: int = 100,
    ) -> List[CooperativeRevenueEvent]:
        """
        List revenue events using supplied filters.
        """
        stmt = (
            select(CooperativeRevenueEvent)
            .options(selectinload(CooperativeRevenueEvent.currency))
            .order_by(CooperativeRevenueEvent.event_date.desc(), CooperativeRevenueEvent.id.desc())
        )
        stmt = self._apply_filters(
            stmt,
            program_id=program_id,
            revenue_type=revenue_type,
            currency_id=currency_id,
            date_from=date_from,
            date_to=date_to,
        )
        stmt = stmt.offset(skip).limit(limit)
        return list(self.db.execute(stmt).scalars().all())

    def count_revenue_events(
        self,
        *,
        program_id: Optional[int] = None,
        revenue_type: Optional[CooperativeRevenueType] = None,
        currency_id: Optional[int] = None,
        date_from=None,
        date_to=None,
    ) -> int:
        """
        Count revenue events using the same filters as list.
        """
        stmt = select(func.count(CooperativeRevenueEvent.id))
        stmt = self._apply_filters(
            stmt,
            program_id=program_id,
            revenue_type=revenue_type,
            currency_id=currency_id,
            date_from=date_from,
            date_to=date_to,
        )
        return int(self.db.execute(stmt).scalar_one() or 0)

    def update_revenue_event(
        self,
        revenue_event: CooperativeRevenueEvent,
        *,
        revenue_type: Optional[CooperativeRevenueType] = None,
        currency_id: Optional[int] = None,
        amount: Optional[Decimal] = None,
        event_date=None,
        reference: Optional[str] = None,
        note: Optional[str] = None,
    ) -> CooperativeRevenueEvent:
        """
        Apply partial updates to a revenue event.
        """
        if revenue_type is not None:
            revenue_event.revenue_type = revenue_type
        if currency_id is not None:
            revenue_event.currency_id = currency_id
        if amount is not None:
            revenue_event.amount = amount
        if event_date is not None:
            revenue_event.event_date = event_date

        # For reference and note we intentionally allow explicit nulling if caller supplies them.
        if reference is not None:
            revenue_event.reference = reference
        if note is not None:
            revenue_event.note = note

        self.db.flush()
        self.db.refresh(revenue_event)
        return revenue_event

    # =========================================================================
    # REPORTING / AGGREGATION
    # =========================================================================

    def get_revenue_event_summary(
        self,
        *,
        program_id: Optional[int] = None,
        revenue_type: Optional[CooperativeRevenueType] = None,
        currency_id: Optional[int] = None,
        date_from=None,
        date_to=None,
    ) -> Dict[str, Any]:
        """
        Build an aggregate summary for revenue events.
        """
        stmt = (
            select(CooperativeRevenueEvent)
            .options(selectinload(CooperativeRevenueEvent.currency))
        )
        stmt = self._apply_filters(
            stmt,
            program_id=program_id,
            revenue_type=revenue_type,
            currency_id=currency_id,
            date_from=date_from,
            date_to=date_to,
        )
        rows = list(self.db.execute(stmt).scalars().all())

        total_amount = Decimal("0.00")
        type_counts: Dict[str, int] = defaultdict(int)
        type_amounts: Dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))

        currency_counts: Dict[str, int] = defaultdict(int)
        currency_amounts: Dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
        currency_meta: Dict[str, Dict[str, Any]] = {}

        monthly_counts: Dict[str, int] = defaultdict(int)
        monthly_amounts: Dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))

        for row in rows:
            amount = self._money(row.amount)
            total_amount += amount

            type_key = self._enum_value(row.revenue_type)
            type_counts[type_key] += 1
            type_amounts[type_key] += amount

            currency_key = str(row.currency_id) if row.currency_id is not None else "NULL"
            currency_counts[currency_key] += 1
            currency_amounts[currency_key] += amount
            currency_meta[currency_key] = {
                "currency_id": row.currency_id,
                "currency_symbol": row.currency.symbol if getattr(row, "currency", None) else None,
            }

            month_key = row.event_date.strftime("%Y-%m")
            monthly_counts[month_key] += 1
            monthly_amounts[month_key] += amount

        return {
            "program_id": program_id,
            "revenue_type": revenue_type,
            "currency_id": currency_id,
            "date_from": date_from,
            "date_to": date_to,
            "total_count": len(rows),
            "total_amount": total_amount,
            "revenue_type_breakdown": [
                {"revenue_type": key, "count": type_counts[key], "amount": type_amounts[key]}
                for key in sorted(type_counts.keys())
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
                {"period_label": key, "count": monthly_counts[key], "amount": monthly_amounts[key]}
                for key in sorted(monthly_counts.keys())
            ],
        }

    # =========================================================================
    # SOURCE CALCULATION LOOKUPS
    # =========================================================================

    def get_dividend_run_by_id(
        self,
        dividend_run_id: int,
    ) -> Optional[CooperativeDividendRun]:
        """
        Fetch a dividend run by ID.
        """
        stmt = select(CooperativeDividendRun).where(CooperativeDividendRun.id == dividend_run_id)
        return self.db.execute(stmt).scalar_one_or_none()

    def get_profit_distribution_run_by_id(
        self,
        profit_distribution_run_id: int,
    ) -> Optional[CooperativeProfitDistributionRun]:
        """
        Fetch a profit distribution run by ID.
        """
        stmt = select(CooperativeProfitDistributionRun).where(
            CooperativeProfitDistributionRun.id == profit_distribution_run_id
        )
        return self.db.execute(stmt).scalar_one_or_none()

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
        changes: Optional[str] = None,
    ) -> AuditLog:
        """
        Persist an audit log record.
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