# repositories/cooperative_report_repository.py
from __future__ import annotations

"""
repositories/cooperative_report_repository.py

Persistence repository for the Cooperative Reporting / Dashboard Module.

Responsibilities
----------------
This repository is responsible for database-facing read operations used by the
reporting service. It aggregates data across multiple cooperative models:

- CooperativeContribution
- CooperativeLoan
- CooperativeWithdrawalRequest
- CooperativeExpense
- CooperativeIncomeTransaction
- CooperativeRevenueEvent
- CooperativeDividendRun
- CooperativeProfitDistributionRun
- CooperativeNotification
- CooperativeContributor
- User
- Currency

Design principles
-----------------
- Keep all DB query logic centralized here.
- Keep business orchestration out of the repository.
- Return plain dictionaries and lists that are easy for the service layer
  to transform into Pydantic response objects and Excel sheets.
- Favor clarity and maintainability over overly clever query composition.

Implementation notes
--------------------
- Where possible, values are aggregated using SQL-level SUM/COUNT queries.
- For some richer member-level summaries, multiple small queries are used to
  keep intent clear and reduce fragility.
"""

from collections import defaultdict
from datetime import date
from decimal import Decimal
from typing import Any, Dict, List, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models.all_models import (
    CooperativeContribution,
    CooperativeContributor,
    CooperativeDistributionStatus,
    CooperativeDividendRun,
    CooperativeDividendRunStatus,
    CooperativeExpense,
    CooperativeExpenseStatus,
    CooperativeIncomeTransaction,
    CooperativeLoan,
    CooperativeLoanStatus,
    CooperativeMemberStatus,
    CooperativeNotification,
    CooperativeNotificationChannel,
    CooperativeNotificationStatus,
    CooperativeProfitDistributionRun,
    CooperativeProgram,
    CooperativeRevenueEvent,
    CooperativeVerificationStatus,
    CooperativeWithdrawalRequest,
    CooperativeWithdrawalStatus,
    Currency,
    User,
)


class CooperativeReportRepository:
    """
    Read-only aggregation repository for reporting and dashboards.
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
    def _money(value: Any) -> Decimal:
        """
        Normalize numeric aggregates to Decimal(0.00)-compatible values.

        Args:
            value: Aggregate value from SQLAlchemy/DB.

        Returns:
            Decimal value.
        """
        if value is None:
            return Decimal("0.00")
        if isinstance(value, Decimal):
            return value
        return Decimal(str(value))

    @staticmethod
    def _normalize_status_key(value: Any) -> str:
        """
        Convert enum/string values to plain strings for response payloads.

        Args:
            value: Enum or raw value.

        Returns:
            String representation.
        """
        if hasattr(value, "value"):
            return str(value.value)
        return str(value)

    def _apply_program_filter(self, stmt, model, program_id: Optional[int]):
        """
        Apply program_id filter when provided.

        Args:
            stmt: SQLAlchemy selectable.
            model: ORM model with program_id.
            program_id: Optional program ID.

        Returns:
            Updated statement.
        """
        if program_id is not None:
            stmt = stmt.where(model.program_id == program_id)
        return stmt

    def _apply_date_range_filter(self, stmt, column, date_from: Optional[date], date_to: Optional[date]):
        """
        Apply inclusive date range filters to a date/datetime column.

        Args:
            stmt: SQLAlchemy selectable.
            column: Target column expression.
            date_from: Optional inclusive start date.
            date_to: Optional inclusive end date.

        Returns:
            Updated statement.
        """
        if date_from is not None:
            stmt = stmt.where(column >= date_from)
        if date_to is not None:
            stmt = stmt.where(column <= date_to)
        return stmt

    # =========================================================================
    # BASIC LOOKUPS
    # =========================================================================

    def get_program(self, program_id: int) -> Optional[CooperativeProgram]:
        """
        Fetch one cooperative program.

        Args:
            program_id: Program primary key.

        Returns:
            CooperativeProgram or None.
        """
        stmt = select(CooperativeProgram).where(CooperativeProgram.id == program_id)
        return self.db.execute(stmt).scalar_one_or_none()

    def get_contributor_with_user(self, contributor_id: int) -> Optional[CooperativeContributor]:
        """
        Fetch one contributor with the linked user preloaded.

        Args:
            contributor_id: Contributor primary key.

        Returns:
            CooperativeContributor or None.
        """
        stmt = (
            select(CooperativeContributor)
            .options(selectinload(CooperativeContributor.user))
            .where(CooperativeContributor.id == contributor_id)
        )
        return self.db.execute(stmt).scalar_one_or_none()

    # =========================================================================
    # DASHBOARD - MEMBER KPIS
    # =========================================================================

    def get_member_dashboard_snapshot(self, *, program_id: Optional[int] = None) -> Dict[str, int]:
        """
        Aggregate member population counts.

        Args:
            program_id: Optional program filter.

        Returns:
            Dictionary with member KPIs.
        """
        base = select(func.count(CooperativeContributor.id))
        base = self._apply_program_filter(base, CooperativeContributor, program_id)
        total_members = int(self.db.execute(base).scalar_one() or 0)

        def _count_by_status(status: CooperativeMemberStatus) -> int:
            stmt = select(func.count(CooperativeContributor.id)).where(
                CooperativeContributor.member_status == status
            )
            stmt = self._apply_program_filter(stmt, CooperativeContributor, program_id)
            return int(self.db.execute(stmt).scalar_one() or 0)

        return {
            "total_members": total_members,
            "active_members": _count_by_status(CooperativeMemberStatus.ACTIVE),
            "pending_members": _count_by_status(CooperativeMemberStatus.PENDING_APPROVAL),
            "inactive_members": _count_by_status(CooperativeMemberStatus.INACTIVE),
        }

    # =========================================================================
    # CONTRIBUTIONS
    # =========================================================================

    def get_contribution_summary(
        self,
        *,
        program_id: Optional[int] = None,
        date_from: Optional[date] = None,
        date_to: Optional[date] = None,
    ) -> Dict[str, Any]:
        """
        Aggregate contribution summary metrics.

        Date filtering uses `payment_date` primarily because it best represents
        the actual financial event date. Where `payment_date` is null, records
        outside the date filter will not be included.

        Args:
            program_id: Optional program filter.
            date_from: Optional inclusive lower bound.
            date_to: Optional inclusive upper bound.

        Returns:
            Dictionary containing totals, status/source breakdowns, and monthly trend.
        """
        stmt = select(CooperativeContribution)
        stmt = self._apply_program_filter(stmt, CooperativeContribution, program_id)
        stmt = self._apply_date_range_filter(stmt, CooperativeContribution.payment_date, date_from, date_to)
        rows = list(self.db.execute(stmt).scalars().all())

        status_counts: Dict[str, int] = defaultdict(int)
        source_counts: Dict[str, int] = defaultdict(int)
        source_amounts: Dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
        monthly_counts: Dict[str, int] = defaultdict(int)
        monthly_amounts: Dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))

        total_amount_all_statuses = Decimal("0.00")
        total_verified_amount = Decimal("0.00")

        for row in rows:
            status_key = self._normalize_status_key(row.status)
            source_key = self._normalize_status_key(row.source)

            amount = self._money(row.amount)
            total_amount_all_statuses += amount

            status_counts[status_key] += 1
            source_counts[source_key] += 1
            source_amounts[source_key] += amount

            if row.status == CooperativeVerificationStatus.VERIFIED:
                total_verified_amount += amount

            period_label = (
                row.payment_date.strftime("%Y-%m")
                if row.payment_date
                else row.period_start.strftime("%Y-%m")
            )
            monthly_counts[period_label] += 1
            monthly_amounts[period_label] += amount

        return {
            "total_count": len(rows),
            "verified_count": status_counts.get(CooperativeVerificationStatus.VERIFIED.value, 0),
            "pending_count": status_counts.get(CooperativeVerificationStatus.PENDING.value, 0),
            "rejected_count": status_counts.get(CooperativeVerificationStatus.REJECTED.value, 0),
            "total_amount_all_statuses": total_amount_all_statuses,
            "total_verified_amount": total_verified_amount,
            "status_breakdown": [
                {"status": k, "count": v}
                for k, v in sorted(status_counts.items(), key=lambda x: x[0])
            ],
            "source_breakdown": [
                {"source": k, "count": source_counts[k], "amount": source_amounts[k]}
                for k in sorted(source_counts.keys())
            ],
            "monthly_trend": [
                {"period_label": k, "count": monthly_counts[k], "amount": monthly_amounts[k]}
                for k in sorted(monthly_counts.keys())
            ],
        }

    def list_contribution_export_rows(
        self,
        *,
        program_id: Optional[int] = None,
        date_from: Optional[date] = None,
        date_to: Optional[date] = None,
    ) -> List[Dict[str, Any]]:
        """
        Return detailed contribution rows for Excel export.

        Args:
            program_id: Optional program filter.
            date_from: Optional payment_date start.
            date_to: Optional payment_date end.

        Returns:
            Row dictionaries.
        """
        stmt = (
            select(CooperativeContribution, CooperativeContributor, User)
            .join(CooperativeContributor, CooperativeContributor.id == CooperativeContribution.contributor_id)
            .join(User, User.id == CooperativeContributor.user_id)
        )
        stmt = self._apply_program_filter(stmt, CooperativeContribution, program_id)
        stmt = self._apply_date_range_filter(stmt, CooperativeContribution.payment_date, date_from, date_to)
        stmt = stmt.order_by(CooperativeContribution.id.desc())

        rows = []
        for contribution, contributor, user in self.db.execute(stmt).all():
            rows.append(
                {
                    "contribution_id": contribution.id,
                    "program_id": contribution.program_id,
                    "contributor_id": contributor.id,
                    "member_name": f"{user.first_name} {user.last_name}".strip(),
                    "membership_no": contributor.membership_no,
                    "source": self._normalize_status_key(contribution.source),
                    "status": self._normalize_status_key(contribution.status),
                    "amount": self._money(contribution.amount),
                    "payment_date": contribution.payment_date,
                    "period_start": contribution.period_start,
                    "period_end": contribution.period_end,
                    "batch_reference": contribution.batch_reference,
                    "bulk_upload_reference": contribution.bulk_upload_reference,
                }
            )
        return rows

    # =========================================================================
    # LOANS
    # =========================================================================

    def get_outstanding_loan_summary(
        self,
        *,
        program_id: Optional[int] = None,
        date_from: Optional[date] = None,
        date_to: Optional[date] = None,
        top_n: int = 10,
    ) -> Dict[str, Any]:
        """
        Aggregate loan summary focused on outstanding exposure.

        Date filtering uses `date_created` converted by DB for a practical report
        window, since a dedicated loan-start date field is not guaranteed.

        Args:
            program_id: Optional program filter.
            date_from: Optional lower bound.
            date_to: Optional upper bound.
            top_n: Number of member rows to return for highest outstanding balances.

        Returns:
            Dictionary with loan KPIs and top outstanding members.
        """
        stmt = (
            select(CooperativeLoan)
            .options(selectinload(CooperativeLoan.borrower_contributor).selectinload(CooperativeContributor.user))
        )
        stmt = self._apply_program_filter(stmt, CooperativeLoan, program_id)
        stmt = self._apply_date_range_filter(stmt, CooperativeLoan.date_created, date_from, date_to)
        loans = list(self.db.execute(stmt).scalars().all())

        status_counts: Dict[str, int] = defaultdict(int)
        status_amounts: Dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))

        total_requested_amount = Decimal("0.00")
        total_approved_amount = Decimal("0.00")
        total_outstanding_amount = Decimal("0.00")

        member_outstanding_map: Dict[int, Dict[str, Any]] = {}

        active_like_statuses = {
            CooperativeLoanStatus.APPROVED,
            CooperativeLoanStatus.PROCESSING,
            CooperativeLoanStatus.DISBURSED,
            CooperativeLoanStatus.ACTIVE,
            CooperativeLoanStatus.DEFAULTED,
        }

        for loan in loans:
            status_key = self._normalize_status_key(loan.status)
            requested_amount = self._money(loan.amount_requested)
            approved_amount = self._money(loan.approved_amount)

            total_requested_amount += requested_amount
            total_approved_amount += approved_amount
            status_counts[status_key] += 1
            status_amounts[status_key] += approved_amount if approved_amount > 0 else requested_amount

            if loan.status in active_like_statuses:
                borrower = loan.borrower_contributor
                outstanding_amount = Decimal("0.00")
                if borrower is not None:
                    outstanding_amount = self._money(borrower.outstanding_loan_balance_cached)
                else:
                    outstanding_amount = approved_amount if approved_amount > 0 else requested_amount

                total_outstanding_amount += outstanding_amount

                if borrower is not None:
                    user = borrower.user
                    member_name = (
                        f"{user.first_name} {user.last_name}".strip()
                        if user is not None
                        else (loan.borrower_full_name or "Unknown Member")
                    )
                    if borrower.id not in member_outstanding_map:
                        member_outstanding_map[borrower.id] = {
                            "contributor_id": borrower.id,
                            "member_name": member_name,
                            "membership_no": borrower.membership_no,
                            "outstanding_amount": Decimal("0.00"),
                            "active_loan_count": 0,
                        }
                    member_outstanding_map[borrower.id]["outstanding_amount"] += outstanding_amount
                    member_outstanding_map[borrower.id]["active_loan_count"] += 1

        top_outstanding_members = sorted(
            member_outstanding_map.values(),
            key=lambda x: x["outstanding_amount"],
            reverse=True,
        )[:top_n]

        return {
            "total_loans_count": len(loans),
            "active_loans_count": status_counts.get(CooperativeLoanStatus.ACTIVE.value, 0),
            "disbursed_loans_count": status_counts.get(CooperativeLoanStatus.DISBURSED.value, 0),
            "completed_loans_count": status_counts.get(CooperativeLoanStatus.COMPLETED.value, 0),
            "defaulted_loans_count": status_counts.get(CooperativeLoanStatus.DEFAULTED.value, 0),
            "total_requested_amount": total_requested_amount,
            "total_approved_amount": total_approved_amount,
            "total_outstanding_amount": total_outstanding_amount,
            "status_breakdown": [
                {"status": k, "count": status_counts[k], "amount": status_amounts[k]}
                for k in sorted(status_counts.keys())
            ],
            "top_outstanding_members": top_outstanding_members,
        }

    def list_loan_export_rows(
        self,
        *,
        program_id: Optional[int] = None,
        date_from: Optional[date] = None,
        date_to: Optional[date] = None,
    ) -> List[Dict[str, Any]]:
        """
        Return detailed loan rows for Excel export.

        Args:
            program_id: Optional program filter.
            date_from: Optional lower bound on creation date.
            date_to: Optional upper bound on creation date.

        Returns:
            Row dictionaries.
        """
        stmt = (
            select(CooperativeLoan, CooperativeContributor, User)
            .outerjoin(CooperativeContributor, CooperativeContributor.id == CooperativeLoan.borrower_contributor_id)
            .outerjoin(User, User.id == CooperativeContributor.user_id)
        )
        stmt = self._apply_program_filter(stmt, CooperativeLoan, program_id)
        stmt = self._apply_date_range_filter(stmt, CooperativeLoan.date_created, date_from, date_to)
        stmt = stmt.order_by(CooperativeLoan.id.desc())

        rows = []
        for loan, contributor, user in self.db.execute(stmt).all():
            rows.append(
                {
                    "loan_id": loan.id,
                    "program_id": loan.program_id,
                    "contributor_id": contributor.id if contributor else None,
                    "member_name": (
                        f"{user.first_name} {user.last_name}".strip()
                        if user is not None
                        else (loan.borrower_full_name or "")
                    ),
                    "membership_no": contributor.membership_no if contributor else None,
                    "status": self._normalize_status_key(loan.status),
                    "borrower_type": self._normalize_status_key(loan.borrower_type),
                    "amount_requested": self._money(loan.amount_requested),
                    "approved_amount": self._money(loan.approved_amount),
                    "interest_rate": self._money(loan.interest_rate),
                    "tenure_months": loan.tenure_months,
                    "submitted_at": loan.submitted_at,
                    "disbursed_at": loan.disbursed_at,
                    "outstanding_balance_cached": (
                        self._money(contributor.outstanding_loan_balance_cached)
                        if contributor is not None
                        else Decimal("0.00")
                    ),
                }
            )
        return rows

    # =========================================================================
    # WITHDRAWALS
    # =========================================================================

    def get_withdrawal_summary(
        self,
        *,
        program_id: Optional[int] = None,
        date_from: Optional[date] = None,
        date_to: Optional[date] = None,
    ) -> Dict[str, Any]:
        """
        Aggregate withdrawal summary metrics.

        Date filtering uses `date_created`.

        Args:
            program_id: Optional program filter.
            date_from: Optional lower bound.
            date_to: Optional upper bound.

        Returns:
            Dictionary of withdrawal KPIs and status breakdown.
        """
        stmt = select(CooperativeWithdrawalRequest)
        stmt = self._apply_program_filter(stmt, CooperativeWithdrawalRequest, program_id)
        stmt = self._apply_date_range_filter(stmt, CooperativeWithdrawalRequest.date_created, date_from, date_to)
        rows = list(self.db.execute(stmt).scalars().all())

        status_counts: Dict[str, int] = defaultdict(int)
        requested_amounts: Dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
        approved_amounts: Dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))

        total_requested_amount = Decimal("0.00")
        total_approved_amount = Decimal("0.00")
        total_paid_amount = Decimal("0.00")

        for row in rows:
            status_key = self._normalize_status_key(row.status)
            requested_amount = self._money(row.requested_amount)
            approved_amount = self._money(row.approved_amount)

            status_counts[status_key] += 1
            requested_amounts[status_key] += requested_amount
            approved_amounts[status_key] += approved_amount

            total_requested_amount += requested_amount
            total_approved_amount += approved_amount

            if row.status == CooperativeWithdrawalStatus.PAID:
                total_paid_amount += approved_amount if approved_amount > 0 else requested_amount

        return {
            "total_count": len(rows),
            "pending_count": status_counts.get(CooperativeWithdrawalStatus.PENDING_APPROVAL.value, 0),
            "approved_count": status_counts.get(CooperativeWithdrawalStatus.APPROVED.value, 0),
            "paid_count": status_counts.get(CooperativeWithdrawalStatus.PAID.value, 0),
            "rejected_count": status_counts.get(CooperativeWithdrawalStatus.REJECTED.value, 0),
            "total_requested_amount": total_requested_amount,
            "total_approved_amount": total_approved_amount,
            "total_paid_amount": total_paid_amount,
            "status_breakdown": [
                {
                    "status": k,
                    "count": status_counts[k],
                    "requested_amount": requested_amounts[k],
                    "approved_amount": approved_amounts[k],
                }
                for k in sorted(status_counts.keys())
            ],
        }

    def list_withdrawal_export_rows(
        self,
        *,
        program_id: Optional[int] = None,
        date_from: Optional[date] = None,
        date_to: Optional[date] = None,
    ) -> List[Dict[str, Any]]:
        """
        Return detailed withdrawal rows for Excel export.
        """
        stmt = (
            select(CooperativeWithdrawalRequest, CooperativeContributor, User)
            .join(CooperativeContributor, CooperativeContributor.id == CooperativeWithdrawalRequest.contributor_id)
            .join(User, User.id == CooperativeContributor.user_id)
        )
        stmt = self._apply_program_filter(stmt, CooperativeWithdrawalRequest, program_id)
        stmt = self._apply_date_range_filter(stmt, CooperativeWithdrawalRequest.date_created, date_from, date_to)
        stmt = stmt.order_by(CooperativeWithdrawalRequest.id.desc())

        rows = []
        for withdrawal, contributor, user in self.db.execute(stmt).all():
            rows.append(
                {
                    "withdrawal_id": withdrawal.id,
                    "program_id": withdrawal.program_id,
                    "contributor_id": contributor.id,
                    "member_name": f"{user.first_name} {user.last_name}".strip(),
                    "membership_no": contributor.membership_no,
                    "withdrawal_type": self._normalize_status_key(withdrawal.withdrawal_type),
                    "status": self._normalize_status_key(withdrawal.status),
                    "requested_amount": self._money(withdrawal.requested_amount),
                    "approved_amount": self._money(withdrawal.approved_amount),
                    "requested_reason": withdrawal.requested_reason,
                    "notice_date": withdrawal.notice_date,
                    "approved_at": withdrawal.approved_at,
                }
            )
        return rows

    # =========================================================================
    # INCOME / EXPENSE
    # =========================================================================

    def get_income_expense_summary(
        self,
        *,
        program_id: Optional[int] = None,
        date_from: Optional[date] = None,
        date_to: Optional[date] = None,
    ) -> Dict[str, Any]:
        """
        Aggregate income transactions, revenue events, and expenses.

        Args:
            program_id: Optional program filter.
            date_from: Optional inclusive lower bound.
            date_to: Optional inclusive upper bound.

        Returns:
            Dictionary with financial summary and breakdowns.
        """
        income_stmt = select(CooperativeIncomeTransaction)
        income_stmt = self._apply_program_filter(income_stmt, CooperativeIncomeTransaction, program_id)
        income_stmt = self._apply_date_range_filter(
            income_stmt,
            CooperativeIncomeTransaction.transaction_date,
            date_from,
            date_to,
        )
        income_rows = list(self.db.execute(income_stmt).scalars().all())

        revenue_stmt = select(CooperativeRevenueEvent)
        revenue_stmt = self._apply_program_filter(revenue_stmt, CooperativeRevenueEvent, program_id)
        revenue_stmt = self._apply_date_range_filter(
            revenue_stmt,
            CooperativeRevenueEvent.event_date,
            date_from,
            date_to,
        )
        revenue_rows = list(self.db.execute(revenue_stmt).scalars().all())

        expense_stmt = select(CooperativeExpense)
        expense_stmt = self._apply_program_filter(expense_stmt, CooperativeExpense, program_id)
        expense_stmt = self._apply_date_range_filter(
            expense_stmt,
            CooperativeExpense.expense_date,
            date_from,
            date_to,
        )
        expense_rows = list(self.db.execute(expense_stmt).scalars().all())

        income_source_counts: Dict[str, int] = defaultdict(int)
        income_source_amounts: Dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))

        revenue_type_counts: Dict[str, int] = defaultdict(int)
        revenue_type_amounts: Dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))

        expense_status_counts: Dict[str, int] = defaultdict(int)
        expense_status_amounts: Dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))

        monthly_income: Dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
        monthly_revenue: Dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
        monthly_expense: Dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))

        total_income_transaction_amount = Decimal("0.00")
        total_revenue_event_amount = Decimal("0.00")
        total_expense_amount = Decimal("0.00")

        for row in income_rows:
            source_key = self._normalize_status_key(row.source_type)
            amount = self._money(row.amount)

            income_source_counts[source_key] += 1
            income_source_amounts[source_key] += amount
            total_income_transaction_amount += amount
            monthly_income[row.transaction_date.strftime("%Y-%m")] += amount

        for row in revenue_rows:
            revenue_key = self._normalize_status_key(row.revenue_type)
            amount = self._money(row.amount)

            revenue_type_counts[revenue_key] += 1
            revenue_type_amounts[revenue_key] += amount
            total_revenue_event_amount += amount
            monthly_revenue[row.event_date.strftime("%Y-%m")] += amount

        for row in expense_rows:
            status_key = self._normalize_status_key(row.status)
            amount = self._money(row.amount)

            expense_status_counts[status_key] += 1
            expense_status_amounts[status_key] += amount
            total_expense_amount += amount
            monthly_expense[row.expense_date.strftime("%Y-%m")] += amount

        all_month_keys = sorted(
            set(monthly_income.keys()) | set(monthly_revenue.keys()) | set(monthly_expense.keys())
        )

        monthly_trend = []
        for key in all_month_keys:
            income_amount = monthly_income[key]
            revenue_amount = monthly_revenue[key]
            expense_amount = monthly_expense[key]
            monthly_trend.append(
                {
                    "period_label": key,
                    "income_amount": income_amount,
                    "revenue_event_amount": revenue_amount,
                    "expense_amount": expense_amount,
                    "net_amount": income_amount + revenue_amount - expense_amount,
                }
            )

        return {
            "total_income_transaction_amount": total_income_transaction_amount,
            "total_revenue_event_amount": total_revenue_event_amount,
            "total_expense_amount": total_expense_amount,
            "net_surplus_amount": total_income_transaction_amount + total_revenue_event_amount - total_expense_amount,
            "income_source_breakdown": [
                {"source_type": k, "count": income_source_counts[k], "amount": income_source_amounts[k]}
                for k in sorted(income_source_counts.keys())
            ],
            "revenue_type_breakdown": [
                {"revenue_type": k, "count": revenue_type_counts[k], "amount": revenue_type_amounts[k]}
                for k in sorted(revenue_type_counts.keys())
            ],
            "expense_status_breakdown": [
                {"status": k, "count": expense_status_counts[k], "amount": expense_status_amounts[k]}
                for k in sorted(expense_status_counts.keys())
            ],
            "monthly_trend": monthly_trend,
        }

    def list_income_expense_export_rows(
        self,
        *,
        program_id: Optional[int] = None,
        date_from: Optional[date] = None,
        date_to: Optional[date] = None,
    ) -> Dict[str, List[Dict[str, Any]]]:
        """
        Return detailed rows grouped by sheet for Excel export.

        Returns:
            Dictionary with keys:
            - income_transactions
            - revenue_events
            - expenses
        """
        income_stmt = select(CooperativeIncomeTransaction)
        income_stmt = self._apply_program_filter(income_stmt, CooperativeIncomeTransaction, program_id)
        income_stmt = self._apply_date_range_filter(
            income_stmt, CooperativeIncomeTransaction.transaction_date, date_from, date_to
        )
        income_stmt = income_stmt.order_by(CooperativeIncomeTransaction.id.desc())

        revenue_stmt = select(CooperativeRevenueEvent)
        revenue_stmt = self._apply_program_filter(revenue_stmt, CooperativeRevenueEvent, program_id)
        revenue_stmt = self._apply_date_range_filter(
            revenue_stmt, CooperativeRevenueEvent.event_date, date_from, date_to
        )
        revenue_stmt = revenue_stmt.order_by(CooperativeRevenueEvent.id.desc())

        expense_stmt = select(CooperativeExpense)
        expense_stmt = self._apply_program_filter(expense_stmt, CooperativeExpense, program_id)
        expense_stmt = self._apply_date_range_filter(
            expense_stmt, CooperativeExpense.expense_date, date_from, date_to
        )
        expense_stmt = expense_stmt.order_by(CooperativeExpense.id.desc())

        return {
            "income_transactions": [
                {
                    "income_transaction_id": row.id,
                    "program_id": row.program_id,
                    "source_type": self._normalize_status_key(row.source_type),
                    "amount": self._money(row.amount),
                    "transaction_date": row.transaction_date,
                    "reference": row.reference,
                    "description": row.description,
                    "verification_status": (
                        self._normalize_status_key(row.verification_status)
                        if row.verification_status is not None
                        else None
                    ),
                }
                for row in self.db.execute(income_stmt).scalars().all()
            ],
            "revenue_events": [
                {
                    "revenue_event_id": row.id,
                    "program_id": row.program_id,
                    "revenue_type": self._normalize_status_key(row.revenue_type),
                    "amount": self._money(row.amount),
                    "event_date": row.event_date,
                    "reference": row.reference,
                    "note": row.note,
                }
                for row in self.db.execute(revenue_stmt).scalars().all()
            ],
            "expenses": [
                {
                    "expense_id": row.id,
                    "program_id": row.program_id,
                    "expense_source": self._normalize_status_key(row.expense_source),
                    "status": self._normalize_status_key(row.status),
                    "amount": self._money(row.amount),
                    "expense_date": row.expense_date,
                    "vendor_name": row.vendor_name,
                    "description": row.description,
                    "posted_at": row.posted_at,
                }
                for row in self.db.execute(expense_stmt).scalars().all()
            ],
        }

    # =========================================================================
    # DISTRIBUTIONS
    # =========================================================================

    def get_distribution_dashboard_snapshot(
        self,
        *,
        program_id: Optional[int] = None,
        date_from: Optional[date] = None,
        date_to: Optional[date] = None,
    ) -> Dict[str, Any]:
        """
        Aggregate dashboard KPIs for dividend and profit distribution runs.

        Date filtering uses run creation date for consistency.

        Args:
            program_id: Optional program filter.
            date_from: Optional inclusive lower bound.
            date_to: Optional inclusive upper bound.

        Returns:
            Distribution KPI dictionary.
        """
        dividend_stmt = select(CooperativeDividendRun)
        dividend_stmt = self._apply_program_filter(dividend_stmt, CooperativeDividendRun, program_id)
        dividend_stmt = self._apply_date_range_filter(dividend_stmt, CooperativeDividendRun.date_created, date_from, date_to)
        dividend_rows = list(self.db.execute(dividend_stmt).scalars().all())

        profit_stmt = select(CooperativeProfitDistributionRun)
        profit_stmt = self._apply_program_filter(profit_stmt, CooperativeProfitDistributionRun, program_id)
        profit_stmt = self._apply_date_range_filter(
            profit_stmt, CooperativeProfitDistributionRun.date_created, date_from, date_to
        )
        profit_rows = list(self.db.execute(profit_stmt).scalars().all())

        posted_dividend_runs_count = sum(
            1 for row in dividend_rows if row.status == CooperativeDividendRunStatus.POSTED
        )
        dividend_total_posted_amount = sum(
            (self._money(row.total_dividend_amount) for row in dividend_rows if row.status == CooperativeDividendRunStatus.POSTED),
            Decimal("0.00"),
        )

        posted_profit_distribution_runs_count = sum(
            1 for row in profit_rows if row.status == CooperativeDistributionStatus.POSTED
        )
        profit_distribution_total_posted_amount = sum(
            (
                self._money(row.total_profit_amount)
                for row in profit_rows
                if row.status == CooperativeDistributionStatus.POSTED
            ),
            Decimal("0.00"),
        )

        return {
            "dividend_runs_count": len(dividend_rows),
            "posted_dividend_runs_count": posted_dividend_runs_count,
            "dividend_total_posted_amount": dividend_total_posted_amount,
            "profit_distribution_runs_count": len(profit_rows),
            "posted_profit_distribution_runs_count": posted_profit_distribution_runs_count,
            "profit_distribution_total_posted_amount": profit_distribution_total_posted_amount,
        }

    # =========================================================================
    # NOTIFICATIONS
    # =========================================================================

    def get_notification_dashboard_snapshot(
        self,
        *,
        program_id: Optional[int] = None,
        date_from: Optional[date] = None,
        date_to: Optional[date] = None,
    ) -> Dict[str, Any]:
        """
        Aggregate dashboard KPIs for notifications.

        Date filtering uses notification creation date.

        Args:
            program_id: Optional program filter.
            date_from: Optional lower bound.
            date_to: Optional upper bound.

        Returns:
            Notification KPI dictionary.
        """
        stmt = select(CooperativeNotification)
        stmt = self._apply_program_filter(stmt, CooperativeNotification, program_id)
        stmt = self._apply_date_range_filter(stmt, CooperativeNotification.date_created, date_from, date_to)
        rows = list(self.db.execute(stmt).scalars().all())

        channel_counts: Dict[str, int] = defaultdict(int)
        unread_in_app_count = 0
        failed_notifications_count = 0

        for row in rows:
            channel_key = self._normalize_status_key(row.channel)
            channel_counts[channel_key] += 1

            if row.channel == CooperativeNotificationChannel.IN_APP and row.read_at is None:
                unread_in_app_count += 1

            if row.status == CooperativeNotificationStatus.FAILED:
                failed_notifications_count += 1

        return {
            "total_notifications_count": len(rows),
            "unread_in_app_count": unread_in_app_count,
            "failed_notifications_count": failed_notifications_count,
            "channel_breakdown": [
                {"channel": k, "count": v}
                for k, v in sorted(channel_counts.items(), key=lambda x: x[0])
            ],
        }

    # =========================================================================
    # MEMBER FINANCIAL SUMMARY
    # =========================================================================

    def get_member_financial_summary(
        self,
        *,
        contributor_id: int,
        date_from: Optional[date] = None,
        date_to: Optional[date] = None,
    ) -> Optional[Dict[str, Any]]:
        """
        Build a contributor/member-level consolidated financial summary.

        Args:
            contributor_id: Contributor primary key.
            date_from: Optional inclusive start date.
            date_to: Optional inclusive end date.

        Returns:
            Dictionary payload or None if contributor not found.
        """
        contributor = self.get_contributor_with_user(contributor_id)
        if contributor is None:
            return None

        user = contributor.user

        # Contributions
        contribution_stmt = select(CooperativeContribution).where(
            CooperativeContribution.contributor_id == contributor_id
        )
        contribution_stmt = self._apply_date_range_filter(
            contribution_stmt,
            CooperativeContribution.payment_date,
            date_from,
            date_to,
        )
        contributions = list(self.db.execute(contribution_stmt).scalars().all())

        total_contribution_count = len(contributions)
        verified_contribution_count = 0
        verified_contribution_amount = Decimal("0.00")
        pending_contribution_amount = Decimal("0.00")

        for row in contributions:
            amount = self._money(row.amount)
            if row.status == CooperativeVerificationStatus.VERIFIED:
                verified_contribution_count += 1
                verified_contribution_amount += amount
            elif row.status == CooperativeVerificationStatus.PENDING:
                pending_contribution_amount += amount

        # Loans
        loan_stmt = select(CooperativeLoan).where(
            CooperativeLoan.borrower_contributor_id == contributor_id
        )
        loan_stmt = self._apply_date_range_filter(
            loan_stmt,
            CooperativeLoan.date_created,
            date_from,
            date_to,
        )
        loans = list(self.db.execute(loan_stmt).scalars().all())

        total_loan_count = len(loans)
        active_loan_count = sum(1 for row in loans if row.status == CooperativeLoanStatus.ACTIVE)
        completed_loan_count = sum(1 for row in loans if row.status == CooperativeLoanStatus.COMPLETED)
        defaulted_loan_count = sum(1 for row in loans if row.status == CooperativeLoanStatus.DEFAULTED)
        total_requested_amount = sum((self._money(row.amount_requested) for row in loans), Decimal("0.00"))
        total_approved_amount = sum((self._money(row.approved_amount) for row in loans), Decimal("0.00"))

        # Withdrawals
        withdrawal_stmt = select(CooperativeWithdrawalRequest).where(
            CooperativeWithdrawalRequest.contributor_id == contributor_id
        )
        withdrawal_stmt = self._apply_date_range_filter(
            withdrawal_stmt,
            CooperativeWithdrawalRequest.date_created,
            date_from,
            date_to,
        )
        withdrawals = list(self.db.execute(withdrawal_stmt).scalars().all())

        total_withdrawal_count = len(withdrawals)
        approved_withdrawal_count = sum(
            1 for row in withdrawals if row.status == CooperativeWithdrawalStatus.APPROVED
        )
        paid_withdrawal_count = sum(
            1 for row in withdrawals if row.status == CooperativeWithdrawalStatus.PAID
        )
        total_withdrawal_requested_amount = sum(
            (self._money(row.requested_amount) for row in withdrawals),
            Decimal("0.00"),
        )
        total_withdrawal_paid_amount = sum(
            (
                self._money(row.approved_amount) if self._money(row.approved_amount) > 0 else self._money(row.requested_amount)
                for row in withdrawals
                if row.status == CooperativeWithdrawalStatus.PAID
            ),
            Decimal("0.00"),
        )

        # Notifications
        notification_stmt = select(CooperativeNotification).where(
            CooperativeNotification.contributor_id == contributor_id
        )
        notification_stmt = self._apply_date_range_filter(
            notification_stmt,
            CooperativeNotification.date_created,
            date_from,
            date_to,
        )
        notifications = list(self.db.execute(notification_stmt).scalars().all())

        total_notification_count = len(notifications)
        unread_in_app_count = sum(
            1
            for row in notifications
            if row.channel == CooperativeNotificationChannel.IN_APP and row.read_at is None
        )
        failed_notification_count = sum(
            1 for row in notifications if row.status == CooperativeNotificationStatus.FAILED
        )

        return {
            "program_id": contributor.program_id,
            "member": {
                "contributor_id": contributor.id,
                "user_id": contributor.user_id,
                "full_name": f"{user.first_name} {user.last_name}".strip(),
                "email": user.email,
                "phone_number": user.phone_number,
                "membership_no": contributor.membership_no,
                "member_type": self._normalize_status_key(contributor.member_type),
                "member_status": self._normalize_status_key(contributor.member_status),
                "membership_class": self._normalize_status_key(contributor.membership_class),
                "joined_on": contributor.joined_on,
            },
            "contribution_summary": {
                "total_contribution_count": total_contribution_count,
                "verified_contribution_count": verified_contribution_count,
                "verified_contribution_amount": verified_contribution_amount,
                "pending_contribution_amount": pending_contribution_amount,
                "contribution_balance_cached": self._money(contributor.contribution_balance_cached),
            },
            "loan_summary": {
                "total_loan_count": total_loan_count,
                "active_loan_count": active_loan_count,
                "completed_loan_count": completed_loan_count,
                "defaulted_loan_count": defaulted_loan_count,
                "total_requested_amount": total_requested_amount,
                "total_approved_amount": total_approved_amount,
                "outstanding_loan_balance_cached": self._money(contributor.outstanding_loan_balance_cached),
            },
            "withdrawal_summary": {
                "total_withdrawal_count": total_withdrawal_count,
                "approved_withdrawal_count": approved_withdrawal_count,
                "paid_withdrawal_count": paid_withdrawal_count,
                "total_requested_amount": total_withdrawal_requested_amount,
                "total_paid_amount": total_withdrawal_paid_amount,
            },
            "notification_summary": {
                "total_notification_count": total_notification_count,
                "unread_in_app_count": unread_in_app_count,
                "failed_notification_count": failed_notification_count,
            },
            "wallet_balance_cached": self._money(contributor.wallet_balance_cached),
        }

    # =========================================================================
    # DASHBOARD ASSEMBLY
    # =========================================================================

    def get_dashboard_summary(
        self,
        *,
        program_id: Optional[int] = None,
        date_from: Optional[date] = None,
        date_to: Optional[date] = None,
    ) -> Dict[str, Any]:
        """
        Build a top-level dashboard payload from component aggregates.

        Args:
            program_id: Optional program filter.
            date_from: Optional inclusive start date.
            date_to: Optional inclusive end date.

        Returns:
            Consolidated dashboard dictionary.
        """
        members = self.get_member_dashboard_snapshot(program_id=program_id)
        contributions = self.get_contribution_summary(
            program_id=program_id,
            date_from=date_from,
            date_to=date_to,
        )
        loans = self.get_outstanding_loan_summary(
            program_id=program_id,
            date_from=date_from,
            date_to=date_to,
        )
        withdrawals = self.get_withdrawal_summary(
            program_id=program_id,
            date_from=date_from,
            date_to=date_to,
        )
        income_expense = self.get_income_expense_summary(
            program_id=program_id,
            date_from=date_from,
            date_to=date_to,
        )
        distributions = self.get_distribution_dashboard_snapshot(
            program_id=program_id,
            date_from=date_from,
            date_to=date_to,
        )
        notifications = self.get_notification_dashboard_snapshot(
            program_id=program_id,
            date_from=date_from,
            date_to=date_to,
        )

        return {
            "program_id": program_id,
            "date_from": date_from,
            "date_to": date_to,
            "members": members,
            "contributions": {
                "total_contributions_count": contributions["total_count"],
                "verified_contributions_count": contributions["verified_count"],
                "verified_contributions_amount": contributions["total_verified_amount"],
                "pending_contributions_count": contributions["pending_count"],
                "rejected_contributions_count": contributions["rejected_count"],
            },
            "loans": {
                "total_loans_count": loans["total_loans_count"],
                "active_loans_count": loans["active_loans_count"],
                "completed_loans_count": loans["completed_loans_count"],
                "disbursed_loans_count": loans["disbursed_loans_count"],
                "defaulted_loans_count": loans["defaulted_loans_count"],
                "outstanding_loan_amount": loans["total_outstanding_amount"],
            },
            "withdrawals": {
                "total_withdrawals_count": withdrawals["total_count"],
                "pending_withdrawals_count": withdrawals["pending_count"],
                "approved_withdrawals_count": withdrawals["approved_count"],
                "paid_withdrawals_count": withdrawals["paid_count"],
                "total_withdrawal_requested_amount": withdrawals["total_requested_amount"],
                "total_withdrawal_paid_amount": withdrawals["total_paid_amount"],
            },
            "income_expense": {
                "total_income_amount": income_expense["total_income_transaction_amount"],
                "total_revenue_event_amount": income_expense["total_revenue_event_amount"],
                "total_expense_amount": income_expense["total_expense_amount"],
                "net_surplus_amount": income_expense["net_surplus_amount"],
            },
            "distributions": distributions,
            "notifications": notifications,
        }