from __future__ import annotations

"""
services/cooperative_dividend_service.py

Service layer for the Cooperative Dividend Module.

Purpose
-------
This service orchestrates the dividend lifecycle:
- create dividend run
- calculate contribution basis
- compute allocations per contributor
- support payout options
- post wallet credits where applicable
- manage DRAFT / CALCULATED / POSTED / CANCELLED states

Core business rules
-------------------
1. A run is created in DRAFT.
2. Only DRAFT runs can be updated.
3. Allocation calculation is allowed for DRAFT and CALCULATED runs.
4. Calculation uses verified contribution basis inside the run period.
5. A run becomes CALCULATED after allocations are generated.
6. Only CALCULATED runs can be POSTED.
7. Wallet credits are created only for WALLET_CREDIT and REINVEST allocations.
8. BANK_PAYOUT allocations remain unposted in wallet.
9. POSTED and CANCELLED runs are immutable for calculation/update.
"""

import json
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, List, Optional

from fastapi import HTTPException, status

from app.models.all_models import (
    ActionEnum,
    CooperativeDividendPayoutOption,
    CooperativeDividendRunStatus,
)
from app.repositories.cooperative_dividend_repository import CooperativeDividendRepository
from app.schemas.cooperative_dividend_schemas import (
    CooperativeDividendActionResponse,
    CooperativeDividendAllocationPayoutBulkUpdateIn,
    CooperativeDividendCalculateIn,
    CooperativeDividendFilter,
    CooperativeDividendRunCancelIn,
    CooperativeDividendRunCreateIn,
    CooperativeDividendRunDetailsResponse,
    CooperativeDividendRunListItem,
    CooperativeDividendRunListResponse,
    CooperativeDividendRunRead,
    CooperativeDividendRunUpdateIn,
    CooperativeDividendSummaryResponse,
)


class CooperativeDividendService:
    """
    Application service for cooperative dividend runs and allocations.
    """

    def __init__(self, repository: CooperativeDividendRepository) -> None:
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
            detail="You do not have permission to manage dividend runs.",
        )

    def _get_run_or_404(self, run_id: int):
        run = self.repository.get_dividend_run_by_id(run_id)
        if run is None:
            raise HTTPException(status_code=404, detail="Dividend run not found.")
        return run

    def _ensure_run_mutable_for_update(self, run) -> None:
        if run.status != CooperativeDividendRunStatus.DRAFT:
            raise HTTPException(
                status_code=400,
                detail="Only DRAFT dividend runs can be updated.",
            )

    def _ensure_run_mutable_for_calculation(self, run) -> None:
        if run.status in {
            CooperativeDividendRunStatus.POSTED,
            CooperativeDividendRunStatus.CANCELLED,
        }:
            raise HTTPException(
                status_code=400,
                detail="Posted or cancelled dividend runs cannot be recalculated.",
            )

    def _ensure_run_postable(self, run) -> None:
        if run.status != CooperativeDividendRunStatus.CALCULATED:
            raise HTTPException(
                status_code=400,
                detail="Only CALCULATED dividend runs can be posted.",
            )

    def _build_run_read(self, run) -> CooperativeDividendRunRead:
        return CooperativeDividendRunRead.model_validate(run)

    # =========================================================================
    # CRUD
    # =========================================================================

    def create_dividend_run(
        self,
        *,
        payload: CooperativeDividendRunCreateIn,
        acting_user_id: int,
    ) -> CooperativeDividendActionResponse:
        """
        Create a new dividend run in DRAFT state.
        """
        self._ensure_finance_write_access(acting_user_id)
        self._ensure_program_exists(payload.program_id)
        self._ensure_currency_exists_if_supplied(payload.currency_id)

        try:
            run = self.repository.create_dividend_run(
                program_id=payload.program_id,
                period_start=payload.period_start,
                period_end=payload.period_end,
                distributable_amount=payload.distributable_amount,
                currency_id=payload.currency_id,
                prepared_by_user_id=acting_user_id,
                note=payload.note,
            )

            self.repository.create_audit_log(
                user_id=acting_user_id,
                action=ActionEnum.CREATE,
                model="CooperativeDividendRun",
                model_id=run.id,
                changes=self._to_audit_json(
                    {
                        "program_id": run.program_id,
                        "period_start": run.period_start,
                        "period_end": run.period_end,
                        "distributable_amount": run.distributable_amount,
                        "currency_id": run.currency_id,
                        "status": run.status.value,
                    }
                ),
            )

            self.repository.commit()
            refreshed = self.repository.get_dividend_run_by_id(run.id)
            return CooperativeDividendActionResponse(
                message="Dividend run created successfully.",
                run=self._build_run_read(refreshed),
            )
        except HTTPException:
            self.repository.rollback()
            raise
        except Exception as exc:
            self.repository.rollback()
            raise HTTPException(
                status_code=500,
                detail=f"Failed to create dividend run: {exc}",
            ) from exc

    def update_dividend_run(
        self,
        *,
        run_id: int,
        payload: CooperativeDividendRunUpdateIn,
        acting_user_id: int,
    ) -> CooperativeDividendActionResponse:
        """
        Update a DRAFT dividend run.
        """
        self._ensure_finance_write_access(acting_user_id)
        run = self._get_run_or_404(run_id)
        self._ensure_run_mutable_for_update(run)

        if payload.currency_id is not None:
            self._ensure_currency_exists_if_supplied(payload.currency_id)

        try:
            updated = self.repository.update_dividend_run(
                run,
                distributable_amount=payload.distributable_amount,
                currency_id=payload.currency_id,
                note=payload.note,
            )

            self.repository.create_audit_log(
                user_id=acting_user_id,
                action=ActionEnum.UPDATE,
                model="CooperativeDividendRun",
                model_id=updated.id,
                changes=self._to_audit_json(
                    {
                        "distributable_amount": updated.distributable_amount,
                        "currency_id": updated.currency_id,
                        "note": updated.note,
                    }
                ),
            )

            self.repository.commit()
            refreshed = self.repository.get_dividend_run_by_id(updated.id)
            return CooperativeDividendActionResponse(
                message="Dividend run updated successfully.",
                run=self._build_run_read(refreshed),
            )
        except Exception as exc:
            self.repository.rollback()
            raise HTTPException(
                status_code=500,
                detail=f"Failed to update dividend run: {exc}",
            ) from exc

    # =========================================================================
    # DETAILS / LIST / SUMMARY
    # =========================================================================

    def get_dividend_run_details(
        self,
        *,
        run_id: int,
    ) -> CooperativeDividendRunDetailsResponse:
        """
        Return a run with its allocations.
        """
        run = self._get_run_or_404(run_id)
        allocations = self.repository.list_allocations_for_run(run.id)
        total_allocated_amount = sum(
            (self._money(item.dividend_amount) for item in allocations),
            Decimal("0.00"),
        )

        from app.schemas.cooperative_dividend_schemas import CooperativeDividendAllocationRead

        return CooperativeDividendRunDetailsResponse(
            run=self._build_run_read(run),
            allocations=[
                CooperativeDividendAllocationRead.model_validate(item)
                for item in allocations
            ],
            total_allocations=len(allocations),
            total_allocated_amount=self._quantize_money(total_allocated_amount),
        )

    def list_dividend_runs(
        self,
        *,
        filters: CooperativeDividendFilter,
    ) -> CooperativeDividendRunListResponse:
        """
        List dividend runs with pagination and filters.
        """
        if filters.program_id is not None:
            self._ensure_program_exists(filters.program_id)

        runs = self.repository.list_dividend_runs(
            program_id=filters.program_id,
            status=filters.status,
            period_start_from=filters.period_start_from,
            period_end_to=filters.period_end_to,
            skip=filters.skip,
            limit=filters.limit,
        )
        total = self.repository.count_dividend_runs(
            program_id=filters.program_id,
            status=filters.status,
            period_start_from=filters.period_start_from,
            period_end_to=filters.period_end_to,
        )

        items: List[CooperativeDividendRunListItem] = []
        for run in runs:
            allocations = list(run.allocations or [])
            total_allocated = sum(
                (self._money(a.dividend_amount) for a in allocations),
                Decimal("0.00"),
            )
            items.append(
                CooperativeDividendRunListItem(
                    id=run.id,
                    program_id=run.program_id,
                    period_start=run.period_start,
                    period_end=run.period_end,
                    status=run.status,
                    currency_id=run.currency_id,
                    total_contributions_basis=run.total_contributions_basis,
                    distributable_amount=run.distributable_amount,
                    total_allocations=len(allocations),
                    total_allocated_amount=self._quantize_money(total_allocated),
                    posted_at=run.posted_at,
                )
            )

        return CooperativeDividendRunListResponse(
            items=items,
            total=total,
            skip=filters.skip,
            limit=filters.limit,
        )

    def get_dividend_summary(
        self,
        *,
        program_id: Optional[int] = None,
        status: Optional[CooperativeDividendRunStatus] = None,
    ) -> CooperativeDividendSummaryResponse:
        """
        Return aggregate dividend summary.
        """
        if program_id is not None:
            self._ensure_program_exists(program_id)

        payload = self.repository.get_dividend_summary(
            program_id=program_id,
            status=status,
        )
        return CooperativeDividendSummaryResponse.model_validate(payload)

    # =========================================================================
    # CALCULATION
    # =========================================================================

    def calculate_dividend_run(
        self,
        *,
        run_id: int,
        payload: CooperativeDividendCalculateIn,
        acting_user_id: int,
    ) -> CooperativeDividendActionResponse:
        """
        Calculate contribution basis and allocations for a dividend run.

        Steps
        -----
        1. Validate run mutability.
        2. Pull verified contribution basis per contributor inside run period.
        3. Delete existing allocations if recalculating.
        4. Compute contribution weights and dividend amounts.
        5. Persist allocations.
        6. Mark run CALCULATED.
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

            total_basis = sum(
                (self._money(item["basis_amount"]) for item in basis_rows),
                Decimal("0.00"),
            )
            total_basis = self._quantize_money(total_basis)

            if total_basis <= 0:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        "No verified contribution basis found for the selected period. "
                        "Cannot calculate dividend allocations."
                    ),
                )

            # Allow recalculation while run is still mutable.
            self.repository.delete_allocations_for_run(run.id)

            distributable_amount = self._quantize_money(self._money(run.distributable_amount))
            allocations_created = []

            running_total = Decimal("0.00")
            for index, item in enumerate(basis_rows):
                contributor_id = int(item["contributor_id"])
                basis_amount = self._quantize_money(self._money(item["basis_amount"]))
                weight = self._quantize_weight(basis_amount / total_basis)

                if index < len(basis_rows) - 1:
                    dividend_amount = self._quantize_money(distributable_amount * weight)
                    running_total += dividend_amount
                else:
                    # Final row absorbs rounding remainder so totals balance exactly.
                    dividend_amount = self._quantize_money(distributable_amount - running_total)

                allocation = self.repository.create_allocation(
                    run_id=run.id,
                    contributor_id=contributor_id,
                    contribution_weight=weight,
                    contribution_amount_basis=basis_amount,
                    dividend_amount=dividend_amount,
                    payout_option=payload.default_payout_option,
                )
                allocations_created.append(allocation)

            total_income = (
                self._quantize_money(self._money(payload.total_income))
                if payload.total_income is not None
                else None
            )
            total_expenses = (
                self._quantize_money(self._money(payload.total_expenses))
                if payload.total_expenses is not None
                else None
            )
            net_surplus = None
            if total_income is not None and total_expenses is not None:
                net_surplus = self._quantize_money(total_income - total_expenses)

            updated_run = self.repository.mark_run_calculated(
                run,
                total_contributions_basis=total_basis,
                total_income=total_income,
                total_expenses=total_expenses,
                net_surplus=net_surplus,
                note=payload.note or run.note,
            )

            self.repository.create_audit_log(
                user_id=acting_user_id,
                action=ActionEnum.UPDATE,
                model="CooperativeDividendRun",
                model_id=updated_run.id,
                changes=self._to_audit_json(
                    {
                        "status": updated_run.status.value,
                        "total_contributions_basis": updated_run.total_contributions_basis,
                        "allocations_count": len(allocations_created),
                        "distributable_amount": updated_run.distributable_amount,
                        "default_payout_option": payload.default_payout_option.value,
                    }
                ),
            )

            self.repository.commit()
            refreshed = self.repository.get_dividend_run_by_id(updated_run.id)
            return CooperativeDividendActionResponse(
                message="Dividend run calculated successfully.",
                run=self._build_run_read(refreshed),
            )
        except HTTPException:
            self.repository.rollback()
            raise
        except Exception as exc:
            self.repository.rollback()
            raise HTTPException(
                status_code=500,
                detail=f"Failed to calculate dividend run: {exc}",
            ) from exc

    # =========================================================================
    # PAYOUT OPTION MANAGEMENT
    # =========================================================================

    def bulk_update_payout_options(
        self,
        *,
        run_id: int,
        payload: CooperativeDividendAllocationPayoutBulkUpdateIn,
        acting_user_id: int,
    ) -> CooperativeDividendActionResponse:
        """
        Bulk update payout options for allocations in a run.

        Allowed only before posting.
        """
        self._ensure_finance_write_access(acting_user_id)
        run = self._get_run_or_404(run_id)
        self._ensure_run_mutable_for_calculation(run)

        allocation_ids_in_run = {
            item.id for item in self.repository.list_allocations_for_run(run.id)
        }

        try:
            for item in payload.items:
                if item.allocation_id not in allocation_ids_in_run:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Allocation {item.allocation_id} does not belong to run {run.id}.",
                    )
                allocation = self.repository.get_allocation_by_id(item.allocation_id)
                self.repository.update_allocation_payout_option(
                    allocation,
                    payout_option=item.payout_option,
                )

            self.repository.create_audit_log(
                user_id=acting_user_id,
                action=ActionEnum.UPDATE,
                model="CooperativeDividendRun",
                model_id=run.id,
                changes=self._to_audit_json(
                    {
                        "payout_options_updated": [
                            {
                                "allocation_id": item.allocation_id,
                                "payout_option": item.payout_option.value,
                            }
                            for item in payload.items
                        ]
                    }
                ),
            )

            self.repository.commit()
            refreshed = self.repository.get_dividend_run_by_id(run.id)
            return CooperativeDividendActionResponse(
                message="Dividend allocation payout options updated successfully.",
                run=self._build_run_read(refreshed),
            )
        except HTTPException:
            self.repository.rollback()
            raise
        except Exception as exc:
            self.repository.rollback()
            raise HTTPException(
                status_code=500,
                detail=f"Failed to update payout options: {exc}",
            ) from exc

    # =========================================================================
    # POSTING
    # =========================================================================

    def post_dividend_run(
        self,
        *,
        run_id: int,
        acting_user_id: int,
    ) -> CooperativeDividendActionResponse:
        """
        Post a calculated dividend run.

        Wallet posting behavior
        -----------------------
        - WALLET_CREDIT: create dividend wallet credit
        - REINVEST: create dividend wallet credit as well
        - BANK_PAYOUT: no wallet posting

        The allocation keeps a reference to the created wallet transaction
        where applicable.
        """
        self._ensure_finance_write_access(acting_user_id)
        run = self._get_run_or_404(run_id)
        self._ensure_run_postable(run)

        allocations = self.repository.list_allocations_for_run(run.id)
        if not allocations:
            raise HTTPException(
                status_code=400,
                detail="Cannot post a calculated run without allocations.",
            )

        try:
            for allocation in allocations:
                if allocation.posted_wallet_tx_id is not None:
                    continue

                if allocation.payout_option in {
                    CooperativeDividendPayoutOption.WALLET_CREDIT,
                    CooperativeDividendPayoutOption.REINVEST,
                }:
                    wallet_tx = self.repository.create_wallet_transaction(
                        program_id=run.program_id,
                        contributor_id=allocation.contributor_id,
                        amount=self._money(allocation.dividend_amount),
                        currency_id=run.currency_id,
                        reference_table="cooperative_dividend_allocations",
                        reference_id=allocation.id,
                        narration=(
                            f"Dividend credit for run #{run.id} "
                            f"({run.period_start} to {run.period_end})"
                        ),
                        created_by_user_id=acting_user_id,
                    )
                    self.repository.set_allocation_posted_wallet_tx(
                        allocation,
                        wallet_tx_id=wallet_tx.id,
                    )

            updated_run = self.repository.mark_run_posted(
                run,
                posted_by_user_id=acting_user_id,
            )

            self.repository.create_audit_log(
                user_id=acting_user_id,
                action=ActionEnum.APPROVE,
                model="CooperativeDividendRun",
                model_id=updated_run.id,
                changes=self._to_audit_json(
                    {
                        "status": updated_run.status.value,
                        "posted_at": updated_run.posted_at,
                        "posted_by_user_id": updated_run.posted_by_user_id,
                    }
                ),
            )

            self.repository.commit()
            refreshed = self.repository.get_dividend_run_by_id(updated_run.id)
            return CooperativeDividendActionResponse(
                message="Dividend run posted successfully.",
                run=self._build_run_read(refreshed),
            )
        except Exception as exc:
            self.repository.rollback()
            raise HTTPException(
                status_code=500,
                detail=f"Failed to post dividend run: {exc}",
            ) from exc

    # =========================================================================
    # CANCELLATION
    # =========================================================================

    def cancel_dividend_run(
        self,
        *,
        run_id: int,
        payload: CooperativeDividendRunCancelIn,
        acting_user_id: int,
    ) -> CooperativeDividendActionResponse:
        """
        Cancel a dividend run.

        Cancellation rules
        ------------------
        - DRAFT and CALCULATED runs may be cancelled.
        - POSTED runs may not be cancelled here because wallet credits may
          already have been posted and would require reversal logic.
        """
        self._ensure_finance_write_access(acting_user_id)
        run = self._get_run_or_404(run_id)

        if run.status == CooperativeDividendRunStatus.POSTED:
            raise HTTPException(
                status_code=400,
                detail="Posted dividend runs cannot be cancelled without reversal flow.",
            )
        if run.status == CooperativeDividendRunStatus.CANCELLED:
            raise HTTPException(
                status_code=400,
                detail="Dividend run is already cancelled.",
            )

        try:
            updated_run = self.repository.mark_run_cancelled(
                run,
                note=payload.note or run.note,
            )

            self.repository.create_audit_log(
                user_id=acting_user_id,
                action=ActionEnum.REJECT,
                model="CooperativeDividendRun",
                model_id=updated_run.id,
                changes=self._to_audit_json(
                    {
                        "status": updated_run.status.value,
                        "note": updated_run.note,
                    }
                ),
            )

            self.repository.commit()
            refreshed = self.repository.get_dividend_run_by_id(updated_run.id)
            return CooperativeDividendActionResponse(
                message="Dividend run cancelled successfully.",
                run=self._build_run_read(refreshed),
            )
        except Exception as exc:
            self.repository.rollback()
            raise HTTPException(
                status_code=500,
                detail=f"Failed to cancel dividend run: {exc}",
            ) from exc