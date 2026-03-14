from __future__ import annotations

"""
services/cooperative_profit_distribution_service.py

Service layer for the Cooperative Profit Distribution Module.

Purpose
-------
This service orchestrates the profit distribution lifecycle:
- create run
- compute contribution weights
- allocate distributable profit
- optionally post to wallet
- manage DRAFT / POSTED / CANCELLED states
- support reporting and posting history

Core business rules
-------------------
1. A run is created in DRAFT.
2. Only DRAFT runs can be updated.
3. Allocation calculation is allowed only for DRAFT runs.
4. Calculation uses verified contribution basis inside the run period.
5. Because the current enum does not have CALCULATED, a calculated run remains DRAFT.
6. Only DRAFT runs with lines can be POSTED.
7. POSTED and CANCELLED runs are immutable.
8. Wallet posting is optional and controlled at post time.
"""

import json
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, List, Optional

from fastapi import HTTPException, status

from app.models.all_models import (
    ActionEnum,
    CooperativeDistributionStatus,
)
from app.repositories.cooperative_profit_distribution_repository import (
    CooperativeProfitDistributionRepository,
)
from app.schemas.cooperative_profit_distribution_schemas import (
    CooperativeProfitDistributionActionResponse,
    CooperativeProfitDistributionCalculateIn,
    CooperativeProfitDistributionFilter,
    CooperativeProfitDistributionPostIn,
    CooperativeProfitDistributionRunCancelIn,
    CooperativeProfitDistributionRunCreateIn,
    CooperativeProfitDistributionRunDetailsResponse,
    CooperativeProfitDistributionRunListItem,
    CooperativeProfitDistributionRunListResponse,
    CooperativeProfitDistributionRunRead,
    CooperativeProfitDistributionRunUpdateIn,
    CooperativeProfitDistributionSummaryResponse,
)


class CooperativeProfitDistributionService:
    """
    Application service for cooperative profit distribution runs and lines.
    """

    def __init__(self, repository: CooperativeProfitDistributionRepository) -> None:
        self.repository = repository

    # =========================================================================
    # INTERNAL HELPERS
    # =========================================================================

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

    @staticmethod
    def _quantize_weight(value: Decimal) -> Decimal:
        return value.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)

    @staticmethod
    def _to_audit_json(payload: dict[str, Any]) -> str:
        return json.dumps(payload, default=str)

    def _ensure_program_exists(self, program_id: int) -> None:
        program = self.repository.get_program(program_id)
        if program is None:
            raise HTTPException(status_code=404, detail="Program not found.")

    def _ensure_currency_exists_if_supplied(self, currency_id: Optional[int]) -> None:
        if currency_id is None:
            return
        currency = self.repository.get_currency(currency_id)
        if currency is None:
            raise HTTPException(status_code=404, detail="Currency not found.")

    def _ensure_finance_write_access(self, acting_user_id: int) -> None:
        """
        Restrict mutation endpoints to finance-style users or superusers.
        """
        user = self.repository.get_user_by_id(acting_user_id)
        if user is None:
            raise HTTPException(status_code=404, detail="Authenticated user not found.")

        if getattr(user, "is_superuser", False):
            return

        allowed_roles = {"FINANCIAL_SECRETARY", "TREASURER", "PRESIDENT"}
        if any(self.repository.user_has_role(acting_user_id, role) for role in allowed_roles):
            return

        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to manage profit distribution runs.",
        )

    def _get_run_or_404(self, run_id: int):
        run = self.repository.get_run_by_id(run_id)
        if run is None:
            raise HTTPException(status_code=404, detail="Profit distribution run not found.")
        return run

    def _ensure_run_mutable_for_update(self, run) -> None:
        if run.status != CooperativeDistributionStatus.DRAFT:
            raise HTTPException(
                status_code=400,
                detail="Only DRAFT profit distribution runs can be updated.",
            )

    def _ensure_run_mutable_for_calculation(self, run) -> None:
        if run.status in {
            CooperativeDistributionStatus.POSTED,
            CooperativeDistributionStatus.CANCELLED,
        }:
            raise HTTPException(
                status_code=400,
                detail="Posted or cancelled runs cannot be recalculated.",
            )

    def _ensure_run_postable(self, run) -> None:
        if run.status != CooperativeDistributionStatus.DRAFT:
            raise HTTPException(
                status_code=400,
                detail="Only DRAFT runs with calculated lines can be posted.",
            )

    def _build_run_read(self, run) -> CooperativeProfitDistributionRunRead:
        return CooperativeProfitDistributionRunRead.model_validate(run)

    # =========================================================================
    # CRUD
    # =========================================================================

    def create_run(
        self,
        *,
        payload: CooperativeProfitDistributionRunCreateIn,
        acting_user_id: int,
    ) -> CooperativeProfitDistributionActionResponse:
        """
        Create a new profit distribution run in DRAFT state.
        """
        self._ensure_finance_write_access(acting_user_id)
        self._ensure_program_exists(payload.program_id)
        self._ensure_currency_exists_if_supplied(payload.currency_id)

        try:
            run = self.repository.create_run(
                program_id=payload.program_id,
                period_start=payload.period_start,
                period_end=payload.period_end,
                distributable_profit=payload.distributable_profit,
                currency_id=payload.currency_id,
                prepared_by_user_id=acting_user_id,
                note=payload.note,
            )

            self.repository.create_audit_log(
                user_id=acting_user_id,
                action=ActionEnum.CREATE,
                model="CooperativeProfitDistributionRun",
                model_id=run.id,
                changes=self._to_audit_json(
                    {
                        "program_id": run.program_id,
                        "period_start": run.period_start,
                        "period_end": run.period_end,
                        "distributable_profit": run.distributable_profit,
                        "currency_id": run.currency_id,
                        "status": run.status.value,
                    }
                ),
            )

            self.repository.commit()
            refreshed = self.repository.get_run_by_id(run.id)
            return CooperativeProfitDistributionActionResponse(
                message="Profit distribution run created successfully.",
                run=self._build_run_read(refreshed),
            )
        except HTTPException:
            self.repository.rollback()
            raise
        except Exception as exc:
            self.repository.rollback()
            raise HTTPException(
                status_code=500,
                detail=f"Failed to create profit distribution run: {exc}",
            ) from exc

    def update_run(
        self,
        *,
        run_id: int,
        payload: CooperativeProfitDistributionRunUpdateIn,
        acting_user_id: int,
    ) -> CooperativeProfitDistributionActionResponse:
        """
        Update a DRAFT run.
        """
        self._ensure_finance_write_access(acting_user_id)
        run = self._get_run_or_404(run_id)
        self._ensure_run_mutable_for_update(run)

        if payload.currency_id is not None:
            self._ensure_currency_exists_if_supplied(payload.currency_id)

        try:
            updated = self.repository.update_run(
                run,
                distributable_profit=payload.distributable_profit,
                currency_id=payload.currency_id,
                note=payload.note,
            )

            self.repository.create_audit_log(
                user_id=acting_user_id,
                action=ActionEnum.UPDATE,
                model="CooperativeProfitDistributionRun",
                model_id=updated.id,
                changes=self._to_audit_json(
                    {
                        "distributable_profit": updated.distributable_profit,
                        "currency_id": updated.currency_id,
                        "note": updated.note,
                    }
                ),
            )

            self.repository.commit()
            refreshed = self.repository.get_run_by_id(updated.id)
            return CooperativeProfitDistributionActionResponse(
                message="Profit distribution run updated successfully.",
                run=self._build_run_read(refreshed),
            )
        except Exception as exc:
            self.repository.rollback()
            raise HTTPException(
                status_code=500,
                detail=f"Failed to update profit distribution run: {exc}",
            ) from exc

    # =========================================================================
    # DETAILS / LIST / SUMMARY
    # =========================================================================

    def get_run_details(
        self,
        *,
        run_id: int,
    ) -> CooperativeProfitDistributionRunDetailsResponse:
        """
        Return a run with its lines and posting history summary.
        """
        run = self._get_run_or_404(run_id)
        lines = self.repository.list_lines_for_run(run.id)
        total_allocated_amount = sum(
            (self._money(item.profit_share_amount) for item in lines),
            Decimal("0.00"),
        )
        total_posted_lines = sum(1 for item in lines if item.posted_wallet_tx_id is not None)

        from app.schemas.cooperative_profit_distribution_schemas import (
            CooperativeProfitDistributionLineRead,
        )

        return CooperativeProfitDistributionRunDetailsResponse(
            run=self._build_run_read(run),
            lines=[
                CooperativeProfitDistributionLineRead.model_validate(item)
                for item in lines
            ],
            total_lines=len(lines),
            total_allocated_amount=self._quantize_money(total_allocated_amount),
            total_posted_lines=total_posted_lines,
        )

    def list_runs(
        self,
        *,
        filters: CooperativeProfitDistributionFilter,
    ) -> CooperativeProfitDistributionRunListResponse:
        """
        List runs with pagination and filters.
        """
        if filters.program_id is not None:
            self._ensure_program_exists(filters.program_id)

        runs = self.repository.list_runs(
            program_id=filters.program_id,
            status=filters.status,
            period_start_from=filters.period_start_from,
            period_end_to=filters.period_end_to,
            skip=filters.skip,
            limit=filters.limit,
        )
        total = self.repository.count_runs(
            program_id=filters.program_id,
            status=filters.status,
            period_start_from=filters.period_start_from,
            period_end_to=filters.period_end_to,
        )

        items: List[CooperativeProfitDistributionRunListItem] = []
        for run in runs:
            lines = list(run.lines or [])
            total_allocated = sum(
                (self._money(line.profit_share_amount) for line in lines),
                Decimal("0.00"),
            )
            total_posted_lines = sum(1 for line in lines if line.posted_wallet_tx_id is not None)

            items.append(
                CooperativeProfitDistributionRunListItem(
                    id=run.id,
                    program_id=run.program_id,
                    period_start=run.period_start,
                    period_end=run.period_end,
                    currency_id=run.currency_id,
                    total_contributions=run.total_contributions,
                    distributable_profit=run.distributable_profit,
                    status=run.status,
                    total_lines=len(lines),
                    total_allocated_amount=self._quantize_money(total_allocated),
                    total_posted_lines=total_posted_lines,
                    posted_at=run.posted_at,
                )
            )

        return CooperativeProfitDistributionRunListResponse(
            items=items,
            total=total,
            skip=filters.skip,
            limit=filters.limit,
        )

    def get_summary(
        self,
        *,
        program_id: Optional[int] = None,
        status: Optional[CooperativeDistributionStatus] = None,
    ) -> CooperativeProfitDistributionSummaryResponse:
        """
        Return aggregate summary and posting history totals.
        """
        if program_id is not None:
            self._ensure_program_exists(program_id)

        payload = self.repository.get_summary(
            program_id=program_id,
            status=status,
        )
        return CooperativeProfitDistributionSummaryResponse.model_validate(payload)

    # =========================================================================
    # CALCULATION
    # =========================================================================

    def calculate_run(
        self,
        *,
        run_id: int,
        payload: CooperativeProfitDistributionCalculateIn,
        acting_user_id: int,
    ) -> CooperativeProfitDistributionActionResponse:
        """
        Calculate contribution weights and create profit distribution lines.

        Steps
        -----
        1. Validate run mutability.
        2. Pull verified contribution basis per contributor inside run period.
        3. Delete existing lines if recalculating.
        4. Compute weights and profit shares.
        5. Persist lines and summary totals on the run.
        """
        self._ensure_finance_write_access(acting_user_id)
        run = self._get_run_or_404(run_id)
        self._ensure_run_mutable_for_calculation(run)

        try:
            basis_rows = self.repository.get_verified_contribution_basis_by_contributor(
                program_id=run.program_id,
                period_start=run.period_start,
                period_end=run.period_end,
            )

            total_contributions = sum(
                (self._money(item["basis_amount"]) for item in basis_rows),
                Decimal("0.00"),
            )
            total_contributions = self._quantize_money(total_contributions)

            if total_contributions <= 0:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        "No verified contribution basis found for the selected period. "
                        "Cannot calculate profit distribution lines."
                    ),
                )

            self.repository.delete_lines_for_run(run.id)

            distributable_profit = self._quantize_money(self._money(run.distributable_profit))
            lines_created = []

            running_total = Decimal("0.00")
            for index, item in enumerate(basis_rows):
                contributor_id = int(item["contributor_id"])
                contributed_amount = self._quantize_money(self._money(item["basis_amount"]))
                weight = self._quantize_weight(contributed_amount / total_contributions)

                if index < len(basis_rows) - 1:
                    profit_share_amount = self._quantize_money(distributable_profit * weight)
                    running_total += profit_share_amount
                else:
                    profit_share_amount = self._quantize_money(distributable_profit - running_total)

                line = self.repository.create_line(
                    run_id=run.id,
                    contributor_id=contributor_id,
                    contribution_weight=weight,
                    contributed_amount=contributed_amount,
                    profit_share_amount=profit_share_amount,
                )
                lines_created.append(line)

            total_revenue = (
                self._quantize_money(self._money(payload.total_revenue))
                if payload.total_revenue is not None
                else None
            )
            total_profit = (
                self._quantize_money(self._money(payload.total_profit))
                if payload.total_profit is not None
                else None
            )

            updated_run = self.repository.mark_run_calculated(
                run,
                total_contributions=total_contributions,
                total_revenue=total_revenue,
                total_profit=total_profit,
                note=payload.note or run.note,
            )

            self.repository.create_audit_log(
                user_id=acting_user_id,
                action=ActionEnum.UPDATE,
                model="CooperativeProfitDistributionRun",
                model_id=updated_run.id,
                changes=self._to_audit_json(
                    {
                        "status": updated_run.status.value,
                        "total_contributions": updated_run.total_contributions,
                        "lines_count": len(lines_created),
                        "distributable_profit": updated_run.distributable_profit,
                    }
                ),
            )

            self.repository.commit()
            refreshed = self.repository.get_run_by_id(updated_run.id)
            return CooperativeProfitDistributionActionResponse(
                message="Profit distribution run calculated successfully.",
                run=self._build_run_read(refreshed),
            )
        except HTTPException:
            self.repository.rollback()
            raise
        except Exception as exc:
            self.repository.rollback()
            raise HTTPException(
                status_code=500,
                detail=f"Failed to calculate profit distribution run: {exc}",
            ) from exc

    # =========================================================================
    # POSTING
    # =========================================================================

    def post_run(
        self,
        *,
        run_id: int,
        payload: CooperativeProfitDistributionPostIn,
        acting_user_id: int,
    ) -> CooperativeProfitDistributionActionResponse:
        """
        Post a DRAFT run that already has calculated lines.

        If post_to_wallet is true:
        - create wallet credit for each line
        - store posted_wallet_tx_id on the line

        If post_to_wallet is false:
        - run is still marked POSTED
        - posting history remains available via run status / posted_at / posted_by_user_id
        """
        self._ensure_finance_write_access(acting_user_id)
        run = self._get_run_or_404(run_id)
        self._ensure_run_postable(run)

        lines = self.repository.list_lines_for_run(run.id)
        if not lines:
            raise HTTPException(
                status_code=400,
                detail="Cannot post a run without calculated lines.",
            )

        try:
            if payload.post_to_wallet:
                for line in lines:
                    if line.posted_wallet_tx_id is not None:
                        continue

                    wallet_tx = self.repository.create_wallet_transaction(
                        program_id=run.program_id,
                        contributor_id=line.contributor_id,
                        amount=self._money(line.profit_share_amount),
                        currency_id=run.currency_id,
                        reference_table="cooperative_profit_distribution_lines",
                        reference_id=line.id,
                        narration=(
                            f"Profit distribution credit for run #{run.id} "
                            f"({run.period_start} to {run.period_end})"
                        ),
                        created_by_user_id=acting_user_id,
                    )
                    self.repository.set_line_posted_wallet_tx(
                        line,
                        wallet_tx_id=wallet_tx.id,
                    )

            if payload.note:
                run.note = payload.note

            updated_run = self.repository.mark_run_posted(
                run,
                posted_by_user_id=acting_user_id,
            )

            self.repository.create_audit_log(
                user_id=acting_user_id,
                action=ActionEnum.APPROVE,
                model="CooperativeProfitDistributionRun",
                model_id=updated_run.id,
                changes=self._to_audit_json(
                    {
                        "status": updated_run.status.value,
                        "posted_at": updated_run.posted_at,
                        "posted_by_user_id": updated_run.posted_by_user_id,
                        "post_to_wallet": payload.post_to_wallet,
                    }
                ),
            )

            self.repository.commit()
            refreshed = self.repository.get_run_by_id(updated_run.id)
            return CooperativeProfitDistributionActionResponse(
                message="Profit distribution run posted successfully.",
                run=self._build_run_read(refreshed),
            )
        except Exception as exc:
            self.repository.rollback()
            raise HTTPException(
                status_code=500,
                detail=f"Failed to post profit distribution run: {exc}",
            ) from exc

    # =========================================================================
    # CANCELLATION
    # =========================================================================

    def cancel_run(
        self,
        *,
        run_id: int,
        payload: CooperativeProfitDistributionRunCancelIn,
        acting_user_id: int,
    ) -> CooperativeProfitDistributionActionResponse:
        """
        Cancel a run.

        Cancellation rules
        ------------------
        - DRAFT runs may be cancelled.
        - POSTED runs may not be cancelled here because posted wallet credits
          may already exist and would require reversal logic.
        """
        self._ensure_finance_write_access(acting_user_id)
        run = self._get_run_or_404(run_id)

        if run.status == CooperativeDistributionStatus.POSTED:
            raise HTTPException(
                status_code=400,
                detail="Posted profit distribution runs cannot be cancelled without reversal flow.",
            )
        if run.status == CooperativeDistributionStatus.CANCELLED:
            raise HTTPException(
                status_code=400,
                detail="Profit distribution run is already cancelled.",
            )

        try:
            updated_run = self.repository.mark_run_cancelled(
                run,
                note=payload.note or run.note,
            )

            self.repository.create_audit_log(
                user_id=acting_user_id,
                action=ActionEnum.REJECT,
                model="CooperativeProfitDistributionRun",
                model_id=updated_run.id,
                changes=self._to_audit_json(
                    {
                        "status": updated_run.status.value,
                        "note": updated_run.note,
                    }
                ),
            )

            self.repository.commit()
            refreshed = self.repository.get_run_by_id(updated_run.id)
            return CooperativeProfitDistributionActionResponse(
                message="Profit distribution run cancelled successfully.",
                run=self._build_run_read(refreshed),
            )
        except Exception as exc:
            self.repository.rollback()
            raise HTTPException(
                status_code=500,
                detail=f"Failed to cancel profit distribution run: {exc}",
            ) from exc