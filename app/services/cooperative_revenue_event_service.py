# services/cooperative_revenue_event_service.py
from __future__ import annotations

"""
services/cooperative_revenue_event_service.py

Service layer for the Cooperative Revenue Event Module.

Purpose
-------
This service orchestrates:
- creation of revenue events
- listing/filtering
- updates
- reporting summary generation
- source calculations for dividend and profit distribution modules

Business rules implemented here
-------------------------------
- program must exist
- currency must exist when supplied
- amount must be positive (already validated by schema)
- update operations require the target revenue event to exist

Authorization note
------------------
This implementation keeps reads broadly available to authenticated users and
restricts write operations to finance-style users or superusers.

Allowed roles for create/update:
- FINANCIAL_SECRETARY
- TREASURER
- PRESIDENT
"""

import json
from typing import Any, Optional

from fastapi import HTTPException, status

from app.models.all_models import ActionEnum
from app.repositories.cooperative_revenue_event_repository import (
    CooperativeRevenueEventRepository,
)
from app.schemas.cooperative_revenue_event_schemas import (
    CooperativeDividendRevenueCalculationResponse,
    CooperativeProfitDistributionRevenueCalculationResponse,
    CooperativeRevenueEventActionResponse,
    CooperativeRevenueEventCreateIn,
    CooperativeRevenueEventFilter,
    CooperativeRevenueEventListItem,
    CooperativeRevenueEventListResponse,
    CooperativeRevenueEventRead,
    CooperativeRevenueEventSummaryResponse,
    CooperativeRevenueEventUpdateIn,
)


class CooperativeRevenueEventService:
    """
    Application service for cooperative revenue events.
    """

    def __init__(self, repository: CooperativeRevenueEventRepository) -> None:
        """
        Initialize the service.

        Args:
            repository: Bound repository instance.
        """
        self.repository = repository

    # =========================================================================
    # INTERNAL HELPERS
    # =========================================================================

    @staticmethod
    def _to_audit_json(payload: dict[str, Any]) -> str:
        """
        Serialize audit payload safely.
        """
        return json.dumps(payload, default=str)

    def _ensure_program_exists(self, program_id: int) -> None:
        """
        Ensure the target cooperative program exists.
        """
        program = self.repository.get_program(program_id)
        if program is None:
            raise HTTPException(status_code=404, detail="Program not found.")

    def _ensure_currency_exists_if_supplied(self, currency_id: Optional[int]) -> None:
        """
        Ensure supplied currency exists.
        """
        if currency_id is None:
            return
        currency = self.repository.get_currency(currency_id)
        if currency is None:
            raise HTTPException(status_code=404, detail="Currency not found.")

    def _ensure_write_access(self, acting_user_id: int) -> None:
        """
        Ensure the current user is allowed to create/update revenue events.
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
            detail="You do not have permission to create or update revenue events.",
        )

    @staticmethod
    def _map_list_item(row) -> CooperativeRevenueEventListItem:
        """
        Convert ORM row into list item schema.
        """
        currency = getattr(row, "currency", None)
        return CooperativeRevenueEventListItem(
            id=row.id,
            program_id=row.program_id,
            revenue_type=row.revenue_type,
            currency_id=row.currency_id,
            currency_symbol=getattr(currency, "symbol", None),
            amount=row.amount,
            event_date=row.event_date,
            reference=row.reference,
            note=row.note,
        )

    # =========================================================================
    # CRUD
    # =========================================================================

    def create_revenue_event(
        self,
        *,
        payload: CooperativeRevenueEventCreateIn,
        acting_user_id: int,
    ) -> CooperativeRevenueEventActionResponse:
        """
        Create a revenue event.
        """
        self._ensure_write_access(acting_user_id)
        self._ensure_program_exists(payload.program_id)
        self._ensure_currency_exists_if_supplied(payload.currency_id)

        try:
            row = self.repository.create_revenue_event(
                program_id=payload.program_id,
                revenue_type=payload.revenue_type,
                currency_id=payload.currency_id,
                amount=payload.amount,
                event_date=payload.event_date,
                reference=payload.reference,
                note=payload.note,
            )

            self.repository.create_audit_log(
                user_id=acting_user_id,
                action=ActionEnum.CREATE,
                model="CooperativeRevenueEvent",
                model_id=row.id,
                changes=self._to_audit_json(
                    {
                        "program_id": row.program_id,
                        "revenue_type": row.revenue_type.value,
                        "currency_id": row.currency_id,
                        "amount": row.amount,
                        "event_date": row.event_date,
                        "reference": row.reference,
                    }
                ),
            )

            self.repository.commit()
            refreshed = self.repository.get_revenue_event_by_id(row.id)
            return CooperativeRevenueEventActionResponse(
                message="Revenue event created successfully.",
                revenue_event=CooperativeRevenueEventRead.model_validate(refreshed),
            )
        except HTTPException:
            self.repository.rollback()
            raise
        except Exception as exc:
            self.repository.rollback()
            raise HTTPException(
                status_code=500,
                detail=f"Failed to create revenue event: {exc}",
            ) from exc

    def get_revenue_event(
        self,
        *,
        revenue_event_id: int,
    ) -> CooperativeRevenueEventRead:
        """
        Fetch one revenue event by ID.
        """
        row = self.repository.get_revenue_event_by_id(revenue_event_id)
        if row is None:
            raise HTTPException(status_code=404, detail="Revenue event not found.")
        return CooperativeRevenueEventRead.model_validate(row)

    def list_revenue_events(
        self,
        *,
        filters: CooperativeRevenueEventFilter,
    ) -> CooperativeRevenueEventListResponse:
        """
        List revenue events using filters.
        """
        if filters.program_id is not None:
            self._ensure_program_exists(filters.program_id)
        if filters.currency_id is not None:
            self._ensure_currency_exists_if_supplied(filters.currency_id)

        rows = self.repository.list_revenue_events(
            program_id=filters.program_id,
            revenue_type=filters.revenue_type,
            currency_id=filters.currency_id,
            date_from=filters.date_from,
            date_to=filters.date_to,
            skip=filters.skip,
            limit=filters.limit,
        )
        total = self.repository.count_revenue_events(
            program_id=filters.program_id,
            revenue_type=filters.revenue_type,
            currency_id=filters.currency_id,
            date_from=filters.date_from,
            date_to=filters.date_to,
        )

        return CooperativeRevenueEventListResponse(
            items=[self._map_list_item(row) for row in rows],
            total=total,
            skip=filters.skip,
            limit=filters.limit,
        )

    def update_revenue_event(
        self,
        *,
        revenue_event_id: int,
        payload: CooperativeRevenueEventUpdateIn,
        acting_user_id: int,
    ) -> CooperativeRevenueEventActionResponse:
        """
        Update a revenue event.
        """
        self._ensure_write_access(acting_user_id)

        row = self.repository.get_revenue_event_by_id(revenue_event_id)
        if row is None:
            raise HTTPException(status_code=404, detail="Revenue event not found.")

        if payload.currency_id is not None:
            self._ensure_currency_exists_if_supplied(payload.currency_id)

        try:
            updated = self.repository.update_revenue_event(
                row,
                revenue_type=payload.revenue_type,
                currency_id=payload.currency_id,
                amount=payload.amount,
                event_date=payload.event_date,
                reference=payload.reference,
                note=payload.note,
            )

            self.repository.create_audit_log(
                user_id=acting_user_id,
                action=ActionEnum.UPDATE,
                model="CooperativeRevenueEvent",
                model_id=updated.id,
                changes=self._to_audit_json(
                    {
                        "revenue_type": updated.revenue_type.value,
                        "currency_id": updated.currency_id,
                        "amount": updated.amount,
                        "event_date": updated.event_date,
                        "reference": updated.reference,
                        "note": updated.note,
                    }
                ),
            )

            self.repository.commit()
            refreshed = self.repository.get_revenue_event_by_id(updated.id)
            return CooperativeRevenueEventActionResponse(
                message="Revenue event updated successfully.",
                revenue_event=CooperativeRevenueEventRead.model_validate(refreshed),
            )
        except Exception as exc:
            self.repository.rollback()
            raise HTTPException(
                status_code=500,
                detail=f"Failed to update revenue event: {exc}",
            ) from exc

    # =========================================================================
    # REPORTING
    # =========================================================================

    def get_revenue_event_summary(
        self,
        *,
        filters: CooperativeRevenueEventFilter,
    ) -> CooperativeRevenueEventSummaryResponse:
        """
        Return aggregate summary for revenue events.
        """
        if filters.program_id is not None:
            self._ensure_program_exists(filters.program_id)
        if filters.currency_id is not None:
            self._ensure_currency_exists_if_supplied(filters.currency_id)

        payload = self.repository.get_revenue_event_summary(
            program_id=filters.program_id,
            revenue_type=filters.revenue_type,
            currency_id=filters.currency_id,
            date_from=filters.date_from,
            date_to=filters.date_to,
        )
        return CooperativeRevenueEventSummaryResponse.model_validate(payload)

    # =========================================================================
    # SOURCE CALCULATIONS
    # =========================================================================

    def get_dividend_run_revenue_calculation(
        self,
        *,
        dividend_run_id: int,
    ) -> CooperativeDividendRevenueCalculationResponse:
        """
        Return revenue-related calculation context for a dividend run.

        This is useful when the frontend or finance team wants to understand
        the financial basis behind a dividend distribution source calculation.
        """
        run = self.repository.get_dividend_run_by_id(dividend_run_id)
        if run is None:
            raise HTTPException(status_code=404, detail="Dividend run not found.")

        return CooperativeDividendRevenueCalculationResponse(
            dividend_run_id=run.id,
            program_id=run.program_id,
            status=run.status,
            currency_id=run.currency_id,
            period_start=run.period_start,
            period_end=run.period_end,
            total_income=run.total_income or 0,
            total_expenses=run.total_expenses or 0,
            net_surplus=run.net_surplus or 0,
            distributable_amount=run.distributable_amount,
            note=run.note,
        )

    def get_profit_distribution_revenue_calculation(
        self,
        *,
        profit_distribution_run_id: int,
    ) -> CooperativeProfitDistributionRevenueCalculationResponse:
        """
        Return revenue-related calculation context for a profit distribution run.
        """
        run = self.repository.get_profit_distribution_run_by_id(profit_distribution_run_id)
        if run is None:
            raise HTTPException(status_code=404, detail="Profit distribution run not found.")

        return CooperativeProfitDistributionRevenueCalculationResponse(
            profit_distribution_run_id=run.id,
            program_id=run.program_id,
            status=run.status,
            currency_id=run.currency_id,
            period_start=run.period_start,
            period_end=run.period_end,
            total_revenue=run.total_revenue or 0,
            total_profit=run.total_profit or 0,
            distributable_profit=run.distributable_profit,
            note=run.note,
        )