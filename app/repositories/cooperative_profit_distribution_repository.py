from __future__ import annotations

"""
repositories/cooperative_profit_distribution_repository.py

Persistence repository for the Cooperative Profit Distribution Module.

Responsibilities
----------------
This repository centralizes database-facing logic for:
- profit distribution run creation / update / fetch / listing
- line creation / deletion / lookup
- contribution basis aggregation
- wallet transaction creation for posted lines
- contributor wallet balance updates
- audit logging
- program / currency / user role lookups

Important boundaries
--------------------
The repository does not make HTTP-layer decisions and does not own business
workflow authorization. Those belong to the service layer.
"""

import datetime
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models.all_models import (
    ActionEnum,
    AuditLog,
    CooperativeContribution,
    CooperativeContributor,
    CooperativeDistributionStatus,
    CooperativeProfitDistributionLine,
    CooperativeProfitDistributionRun,
    CooperativeProgram,
    CooperativeVerificationStatus,
    CooperativeWalletTransaction,
    CooperativeWalletTxType,
    Currency,
    Role,
    User,
    UserRoleAssociation,
)


class CooperativeProfitDistributionRepository:
    """
    Repository for profit distribution runs, lines, and related persistence logic.
    """

    def __init__(self, db: Session) -> None:
        self.db = db

    # =========================================================================
    # INTERNAL HELPERS
    # =========================================================================

    @staticmethod
    def _utcnow() -> datetime.datetime:
        return datetime.datetime.utcnow()

    @staticmethod
    def _money(value: Any) -> Decimal:
        if value is None:
            return Decimal("0.00")
        if isinstance(value, Decimal):
            return value
        return Decimal(str(value))

    @staticmethod
    def _quantize_money(value: Decimal) -> Decimal:
        return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    # =========================================================================
    # TRANSACTION HELPERS
    # =========================================================================

    def commit(self) -> None:
        self.db.commit()

    def rollback(self) -> None:
        self.db.rollback()

    # =========================================================================
    # BASIC LOOKUPS
    # =========================================================================

    def get_program(self, program_id: int) -> Optional[CooperativeProgram]:
        stmt = select(CooperativeProgram).where(CooperativeProgram.id == program_id)
        return self.db.execute(stmt).scalar_one_or_none()

    def get_currency(self, currency_id: int) -> Optional[Currency]:
        stmt = select(Currency).where(Currency.id == currency_id)
        return self.db.execute(stmt).scalar_one_or_none()

    def get_user_by_id(self, user_id: int) -> Optional[User]:
        stmt = select(User).where(User.id == user_id)
        return self.db.execute(stmt).scalar_one_or_none()

    def user_has_role(self, user_id: int, role_code: str) -> bool:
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
    # RUN CRUD
    # =========================================================================

    def create_run(
        self,
        *,
        program_id: int,
        period_start,
        period_end,
        distributable_profit: Decimal,
        currency_id: Optional[int],
        prepared_by_user_id: Optional[int],
        note: Optional[str],
    ) -> CooperativeProfitDistributionRun:
        """
        Create a profit distribution run in DRAFT state.
        """
        row = CooperativeProfitDistributionRun(
            program_id=program_id,
            period_start=period_start,
            period_end=period_end,
            currency_id=currency_id,
            distributable_profit=distributable_profit,
            status=CooperativeDistributionStatus.DRAFT,
            prepared_by_user_id=prepared_by_user_id,
            note=note,
        )
        self.db.add(row)
        self.db.flush()
        self.db.refresh(row)
        return row

    def get_run_by_id(
        self,
        run_id: int,
    ) -> Optional[CooperativeProfitDistributionRun]:
        """
        Fetch one run with lines.
        """
        stmt = (
            select(CooperativeProfitDistributionRun)
            .options(selectinload(CooperativeProfitDistributionRun.lines))
            .where(CooperativeProfitDistributionRun.id == run_id)
        )
        return self.db.execute(stmt).scalar_one_or_none()

    def list_runs(
        self,
        *,
        program_id: Optional[int] = None,
        status: Optional[CooperativeDistributionStatus] = None,
        period_start_from=None,
        period_end_to=None,
        skip: int = 0,
        limit: int = 100,
    ) -> List[CooperativeProfitDistributionRun]:
        """
        List runs with filters.
        """
        stmt = (
            select(CooperativeProfitDistributionRun)
            .options(selectinload(CooperativeProfitDistributionRun.lines))
            .order_by(CooperativeProfitDistributionRun.id.desc())
        )

        if program_id is not None:
            stmt = stmt.where(CooperativeProfitDistributionRun.program_id == program_id)
        if status is not None:
            stmt = stmt.where(CooperativeProfitDistributionRun.status == status)
        if period_start_from is not None:
            stmt = stmt.where(CooperativeProfitDistributionRun.period_start >= period_start_from)
        if period_end_to is not None:
            stmt = stmt.where(CooperativeProfitDistributionRun.period_end <= period_end_to)

        stmt = stmt.offset(skip).limit(limit)
        return list(self.db.execute(stmt).scalars().all())

    def count_runs(
        self,
        *,
        program_id: Optional[int] = None,
        status: Optional[CooperativeDistributionStatus] = None,
        period_start_from=None,
        period_end_to=None,
    ) -> int:
        """
        Count runs using the same filters as list_runs.
        """
        stmt = select(func.count(CooperativeProfitDistributionRun.id))

        if program_id is not None:
            stmt = stmt.where(CooperativeProfitDistributionRun.program_id == program_id)
        if status is not None:
            stmt = stmt.where(CooperativeProfitDistributionRun.status == status)
        if period_start_from is not None:
            stmt = stmt.where(CooperativeProfitDistributionRun.period_start >= period_start_from)
        if period_end_to is not None:
            stmt = stmt.where(CooperativeProfitDistributionRun.period_end <= period_end_to)

        return int(self.db.execute(stmt).scalar_one() or 0)

    def update_run(
        self,
        run: CooperativeProfitDistributionRun,
        *,
        distributable_profit: Optional[Decimal] = None,
        currency_id: Optional[int] = None,
        note: Optional[str] = None,
    ) -> CooperativeProfitDistributionRun:
        """
        Update mutable fields on a run.
        """
        if distributable_profit is not None:
            run.distributable_profit = distributable_profit
        if currency_id is not None:
            run.currency_id = currency_id
        if note is not None:
            run.note = note

        self.db.flush()
        self.db.refresh(run)
        return run

    def mark_run_calculated(
        self,
        run: CooperativeProfitDistributionRun,
        *,
        total_contributions: Decimal,
        total_revenue: Optional[Decimal],
        total_profit: Optional[Decimal],
        note: Optional[str] = None,
    ) -> CooperativeProfitDistributionRun:
        """
        Persist calculated totals while keeping run in DRAFT state.

        Rationale
        ---------
        The current enum only supports DRAFT / POSTED / CANCELLED.
        Therefore a calculated-but-not-posted run remains DRAFT, with lines present.
        """
        run.total_contributions = total_contributions
        run.total_revenue = total_revenue
        run.total_profit = total_profit
        if note is not None:
            run.note = note

        self.db.flush()
        self.db.refresh(run)
        return run

    def mark_run_posted(
        self,
        run: CooperativeProfitDistributionRun,
        *,
        posted_by_user_id: int,
    ) -> CooperativeProfitDistributionRun:
        """
        Mark run as POSTED.
        """
        run.status = CooperativeDistributionStatus.POSTED
        run.posted_by_user_id = posted_by_user_id
        run.posted_at = self._utcnow()

        self.db.flush()
        self.db.refresh(run)
        return run

    def mark_run_cancelled(
        self,
        run: CooperativeProfitDistributionRun,
        *,
        note: Optional[str] = None,
    ) -> CooperativeProfitDistributionRun:
        """
        Mark run as CANCELLED.
        """
        run.status = CooperativeDistributionStatus.CANCELLED
        if note is not None:
            run.note = note

        self.db.flush()
        self.db.refresh(run)
        return run

    # =========================================================================
    # LINES
    # =========================================================================

    def delete_lines_for_run(self, run_id: int) -> int:
        """
        Delete all lines for a run.

        Returns:
            Number of deleted lines.
        """
        lines = self.list_lines_for_run(run_id)
        count = len(lines)
        for row in lines:
            self.db.delete(row)
        self.db.flush()
        return count

    def create_line(
        self,
        *,
        run_id: int,
        contributor_id: int,
        contribution_weight: Decimal,
        contributed_amount: Decimal,
        profit_share_amount: Decimal,
    ) -> CooperativeProfitDistributionLine:
        """
        Create one profit distribution line.
        """
        row = CooperativeProfitDistributionLine(
            run_id=run_id,
            contributor_id=contributor_id,
            contribution_weight=contribution_weight,
            contributed_amount=contributed_amount,
            profit_share_amount=profit_share_amount,
        )
        self.db.add(row)
        self.db.flush()
        self.db.refresh(row)
        return row

    def get_line_by_id(
        self,
        line_id: int,
    ) -> Optional[CooperativeProfitDistributionLine]:
        stmt = select(CooperativeProfitDistributionLine).where(
            CooperativeProfitDistributionLine.id == line_id
        )
        return self.db.execute(stmt).scalar_one_or_none()

    def list_lines_for_run(
        self,
        run_id: int,
    ) -> List[CooperativeProfitDistributionLine]:
        stmt = (
            select(CooperativeProfitDistributionLine)
            .where(CooperativeProfitDistributionLine.run_id == run_id)
            .order_by(CooperativeProfitDistributionLine.id.asc())
        )
        return list(self.db.execute(stmt).scalars().all())

    def set_line_posted_wallet_tx(
        self,
        line: CooperativeProfitDistributionLine,
        *,
        wallet_tx_id: int,
    ) -> CooperativeProfitDistributionLine:
        line.posted_wallet_tx_id = wallet_tx_id
        self.db.flush()
        self.db.refresh(line)
        return line

    # =========================================================================
    # CONTRIBUTION BASIS CALCULATION
    # =========================================================================

    def get_verified_contribution_basis_by_contributor(
        self,
        *,
        program_id: int,
        period_start,
        period_end,
    ) -> List[Dict[str, Any]]:
        """
        Aggregate verified contribution basis per contributor within a period.

        Returns:
            List of dicts:
            [
              {
                "contributor_id": 1,
                "basis_amount": Decimal("10000.00"),
              },
              ...
            ]
        """
        stmt = select(CooperativeContribution).where(
            CooperativeContribution.program_id == program_id,
            CooperativeContribution.status == CooperativeVerificationStatus.VERIFIED,
        )
        rows = list(self.db.execute(stmt).scalars().all())

        basis_map: Dict[int, Decimal] = defaultdict(lambda: Decimal("0.00"))

        for row in rows:
            effective_date = row.payment_date or row.period_start
            if effective_date is None:
                continue
            if effective_date < period_start or effective_date > period_end:
                continue
            basis_map[row.contributor_id] += self._money(row.amount)

        return [
            {
                "contributor_id": contributor_id,
                "basis_amount": self._quantize_money(amount),
            }
            for contributor_id, amount in sorted(basis_map.items(), key=lambda x: x[0])
            if amount > 0
        ]

    # =========================================================================
    # CONTRIBUTOR / WALLET HELPERS
    # =========================================================================

    def get_contributor_by_id(
        self,
        contributor_id: int,
    ) -> Optional[CooperativeContributor]:
        stmt = select(CooperativeContributor).where(
            CooperativeContributor.id == contributor_id
        )
        return self.db.execute(stmt).scalar_one_or_none()

    def create_wallet_transaction(
        self,
        *,
        program_id: int,
        contributor_id: int,
        amount: Decimal,
        currency_id: Optional[int],
        reference_table: str,
        reference_id: int,
        narration: Optional[str],
        created_by_user_id: Optional[int],
        tx_type: CooperativeWalletTxType = CooperativeWalletTxType.DIVIDEND_CREDIT,
    ) -> CooperativeWalletTransaction:
        """
        Create a wallet credit transaction and update cached wallet balance.
        """
        contributor = self.get_contributor_by_id(contributor_id)
        if contributor is None:
            raise ValueError("Contributor not found for wallet transaction.")

        balance_before = self._money(contributor.wallet_balance_cached)
        balance_after = self._quantize_money(balance_before + self._money(amount))

        wallet_tx = CooperativeWalletTransaction(
            program_id=program_id,
            contributor_id=contributor_id,
            tx_type=tx_type,
            direction="CREDIT",
            amount=self._quantize_money(amount),
            currency_id=currency_id,
            reference_table=reference_table,
            reference_id=reference_id,
            narration=narration,
            balance_before=balance_before,
            balance_after=balance_after,
            created_by_user_id=created_by_user_id,
        )
        self.db.add(wallet_tx)

        contributor.wallet_balance_cached = balance_after

        self.db.flush()
        self.db.refresh(wallet_tx)
        return wallet_tx

    # =========================================================================
    # SUMMARY / REPORTING
    # =========================================================================

    def get_summary(
        self,
        *,
        program_id: Optional[int] = None,
        status: Optional[CooperativeDistributionStatus] = None,
    ) -> Dict[str, Any]:
        """
        Aggregate high-level summary for profit distribution runs.
        """
        runs = self.list_runs(
            program_id=program_id,
            status=status,
            skip=0,
            limit=10000,
        )

        total_distributable_profit = Decimal("0.00")
        total_contributions = Decimal("0.00")
        total_posted_amount = Decimal("0.00")

        draft_runs = 0
        posted_runs = 0
        cancelled_runs = 0

        for run in runs:
            distributable = self._money(run.distributable_profit)
            contributions = self._money(run.total_contributions)

            total_distributable_profit += distributable
            total_contributions += contributions

            if run.status == CooperativeDistributionStatus.DRAFT:
                draft_runs += 1
            elif run.status == CooperativeDistributionStatus.POSTED:
                posted_runs += 1
                total_posted_amount += distributable
            elif run.status == CooperativeDistributionStatus.CANCELLED:
                cancelled_runs += 1

        return {
            "program_id": program_id,
            "status": status,
            "total_runs": len(runs),
            "total_distributable_profit": self._quantize_money(total_distributable_profit),
            "total_contributions": self._quantize_money(total_contributions),
            "total_posted_amount": self._quantize_money(total_posted_amount),
            "draft_runs": draft_runs,
            "posted_runs": posted_runs,
            "cancelled_runs": cancelled_runs,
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