# routes/cooperative_report_routes.py
from __future__ import annotations

"""
routes/cooperative_report_routes.py

API routes for the Cooperative Reporting / Dashboard Module.

Purpose
-------
This route module exposes HTTP endpoints for:

- dashboard summaries
- contribution summaries
- outstanding loan summaries
- withdrawal summaries
- income / expense summaries
- member financial summaries
- downloadable Excel reports

Route-layer responsibilities
----------------------------
- request parsing
- dependency injection
- query parameter handling
- response typing
- file streaming for Excel downloads

Business rules, aggregation logic, and workbook generation remain in the
service and repository layers.
"""

from datetime import date
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user
from app.db.database import get_db
from app.repositories.cooperative_report_repository import CooperativeReportRepository
from app.schemas.cooperative_report_schemas import (
    CooperativeContributionSummaryResponse,
    CooperativeDashboardSummaryResponse,
    CooperativeExcelExportFilter,
    CooperativeIncomeExpenseSummaryResponse,
    CooperativeMemberFinancialSummaryFilter,
    CooperativeMemberFinancialSummaryResponse,
    CooperativeOutstandingLoanSummaryResponse,
    CooperativeWithdrawalSummaryResponse,
)
from app.services.cooperative_report_service import CooperativeReportService

router = APIRouter(
    # prefix="/cooperative/reports",
    # tags=["Cooperative Reports"],
)


# ============================================================================
# DEPENDENCY HELPERS
# ============================================================================


def get_report_service(
    db: Session = Depends(get_db),
) -> CooperativeReportService:
    """
    Provide a fully initialized report service.

    Args:
        db: Active SQLAlchemy session.

    Returns:
        CooperativeReportService instance.
    """
    repository = CooperativeReportRepository(db)
    return CooperativeReportService(repository)


def _extract_current_user_id(current_user: Any) -> int:
    """
    Resolve authenticated user ID from different principal shapes.

    Supported principal shapes:
    - ORM user instance
    - Pydantic schema with `.id`
    - dict-like principal with `id`

    Args:
        current_user: Authenticated principal.

    Returns:
        Integer user ID.

    Raises:
        HTTPException: If the user ID cannot be resolved.
    """
    if current_user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )

    if isinstance(current_user, dict):
        user_id = current_user.get("id")
        if user_id is not None:
            return int(user_id)

    user_id = getattr(current_user, "id", None)
    if user_id is not None:
        return int(user_id)

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Unable to resolve authenticated user ID.",
    )


# ============================================================================
# SUMMARY ENDPOINTS
# ============================================================================


@router.get(
    "/cooperative/reports/dashboard",
    response_model=CooperativeDashboardSummaryResponse,
    summary="Get cooperative dashboard summary",
)
def get_dashboard_summary(
    program_id: Optional[int] = Query(None, gt=0),
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
    service: CooperativeReportService = Depends(get_report_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeDashboardSummaryResponse:
    """
    Return consolidated dashboard KPIs across the cooperative module.

    Query parameters
    ----------------
    - program_id: Optional cooperative program scope
    - date_from: Optional inclusive lower bound
    - date_to: Optional inclusive upper bound
    """
    _extract_current_user_id(current_user)
    return service.get_dashboard_summary(
        program_id=program_id,
        date_from=date_from,
        date_to=date_to,
    )


@router.get(
    "/cooperative/reports/contributions/summary",
    response_model=CooperativeContributionSummaryResponse,
    summary="Get contribution summary report",
)
def get_contribution_summary(
    program_id: Optional[int] = Query(None, gt=0),
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
    service: CooperativeReportService = Depends(get_report_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeContributionSummaryResponse:
    """
    Return aggregated contribution summary including status/source breakdowns
    and monthly trend.
    """
    _extract_current_user_id(current_user)
    return service.get_contribution_summary(
        program_id=program_id,
        date_from=date_from,
        date_to=date_to,
    )


@router.get(
    "/cooperative/reports/loans/outstanding-summary",
    response_model=CooperativeOutstandingLoanSummaryResponse,
    summary="Get outstanding loan summary report",
)
def get_outstanding_loan_summary(
    program_id: Optional[int] = Query(None, gt=0),
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
    service: CooperativeReportService = Depends(get_report_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeOutstandingLoanSummaryResponse:
    """
    Return aggregated outstanding loan summary including top members with the
    largest outstanding balances.
    """
    _extract_current_user_id(current_user)
    return service.get_outstanding_loan_summary(
        program_id=program_id,
        date_from=date_from,
        date_to=date_to,
    )


@router.get(
    "/cooperative/reports/withdrawals/summary",
    response_model=CooperativeWithdrawalSummaryResponse,
    summary="Get withdrawal summary report",
)
def get_withdrawal_summary(
    program_id: Optional[int] = Query(None, gt=0),
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
    service: CooperativeReportService = Depends(get_report_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeWithdrawalSummaryResponse:
    """
    Return aggregated withdrawal summary.
    """
    _extract_current_user_id(current_user)
    return service.get_withdrawal_summary(
        program_id=program_id,
        date_from=date_from,
        date_to=date_to,
    )


@router.get(
    "/cooperative/reports/income-expense/summary",
    response_model=CooperativeIncomeExpenseSummaryResponse,
    summary="Get income / expense summary report",
)
def get_income_expense_summary(
    program_id: Optional[int] = Query(None, gt=0),
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
    service: CooperativeReportService = Depends(get_report_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeIncomeExpenseSummaryResponse:
    """
    Return aggregated income / expense summary.
    """
    _extract_current_user_id(current_user)
    return service.get_income_expense_summary(
        program_id=program_id,
        date_from=date_from,
        date_to=date_to,
    )


@router.get(
    "/cooperative/reports/members/{contributor_id}/financial-summary",
    response_model=CooperativeMemberFinancialSummaryResponse,
    summary="Get member financial summary",
)
def get_member_financial_summary(
    contributor_id: int,
    program_id: Optional[int] = Query(None, gt=0),
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
    service: CooperativeReportService = Depends(get_report_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeMemberFinancialSummaryResponse:
    """
    Return a consolidated financial view for a specific cooperative member.
    """
    _extract_current_user_id(current_user)
    return service.get_member_financial_summary(
        payload=CooperativeMemberFinancialSummaryFilter(
            program_id=program_id,
            date_from=date_from,
            date_to=date_to,
            contributor_id=contributor_id,
        )
    )


# ============================================================================
# EXCEL EXPORT ENDPOINT
# ============================================================================


@router.get(
    "/cooperative/reports/export",
    summary="Download cooperative report as Excel",
)
def export_report_as_excel(
    report_type: str = Query(
        ...,
        description="One of: dashboard, contributions, loans, withdrawals, income_expense, member_financial",
    ),
    program_id: Optional[int] = Query(None, gt=0),
    contributor_id: Optional[int] = Query(None, gt=0),
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
    service: CooperativeReportService = Depends(get_report_service),
    current_user: Any = Depends(get_current_user),
):
    """
    Generate and download an Excel workbook for the requested report type.

    Supported report types
    ----------------------
    - dashboard
    - contributions
    - loans
    - withdrawals
    - income_expense
    - member_financial
    """
    _extract_current_user_id(current_user)

    payload = CooperativeExcelExportFilter(
        report_type=report_type,
        program_id=program_id,
        contributor_id=contributor_id,
        date_from=date_from,
        date_to=date_to,
    )

    filename, file_obj = service.generate_excel_report(payload=payload)

    headers = {
        "Content-Disposition": f'attachment; filename="{filename}"'
    }

    return StreamingResponse(
        file_obj,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers=headers,
    )