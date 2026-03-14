# schemas/cooperative_report_schemas.py
from __future__ import annotations

"""
schemas/cooperative_report_schemas.py

Pydantic schemas for the Cooperative Reporting / Dashboard Module.

Purpose
-------
This module defines transport-layer request and response schemas for reporting
endpoints that aggregate across multiple cooperative models, including:

- CooperativeContribution
- CooperativeLoan
- CooperativeWithdrawalRequest
- CooperativeExpense
- CooperativeIncomeTransaction
- CooperativeRevenueEvent
- CooperativeDividendRun
- CooperativeProfitDistributionRun
- CooperativeNotification

Implemented report categories
-----------------------------
1. Dashboard summary
2. Contribution summary
3. Outstanding loan summary
4. Withdrawal summary
5. Income / expense summary
6. Member financial summary
7. Excel export request parameters

Design goals
------------
- Keep schema design explicit and frontend-friendly.
- Use small, composable response objects.
- Provide both high-level KPI values and status/channel breakdowns.
- Support optional date-range filtering and program/contributor scoping.
"""

from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


# ============================================================================
# HELPERS
# ============================================================================


def _clean_optional_text(value: Optional[str]) -> Optional[str]:
    """
    Normalize optional text inputs by stripping whitespace.

    Args:
        value: Optional string.

    Returns:
        Stripped string or None.
    """
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


# ============================================================================
# ENUMS
# ============================================================================


class CooperativeReportExportType(str, Enum):
    """
    Supported Excel export report types.
    """

    DASHBOARD = "dashboard"
    CONTRIBUTIONS = "contributions"
    LOANS = "loans"
    WITHDRAWALS = "withdrawals"
    INCOME_EXPENSE = "income_expense"
    MEMBER_FINANCIAL = "member_financial"


# ============================================================================
# COMMON FILTER SCHEMAS
# ============================================================================


class CooperativeReportFilterBase(BaseModel):
    """
    Base filter schema shared by reporting endpoints.

    Attributes:
        program_id: Optional cooperative program filter.
        date_from: Optional inclusive lower bound date.
        date_to: Optional inclusive upper bound date.
    """

    program_id: Optional[int] = Field(None, gt=0)
    date_from: Optional[date] = None
    date_to: Optional[date] = None

    @model_validator(mode="after")
    def validate_date_range(self) -> "CooperativeReportFilterBase":
        """
        Ensure date range is logically valid.

        Raises:
            ValueError: If date_from is after date_to.
        """
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError("date_from cannot be later than date_to.")
        return self


class CooperativeMemberFinancialSummaryFilter(CooperativeReportFilterBase):
    """
    Filter schema for member financial summary endpoints.

    Attributes:
        contributor_id: Target contributor/member ID.
    """

    contributor_id: int = Field(..., gt=0)


class CooperativeExcelExportFilter(CooperativeReportFilterBase):
    """
    Filter schema for Excel export requests.

    Attributes:
        report_type: Which workbook/report layout to generate.
        contributor_id: Required for member-level financial workbook.
    """

    report_type: CooperativeReportExportType
    contributor_id: Optional[int] = Field(None, gt=0)

    @model_validator(mode="after")
    def validate_member_report_requirements(self) -> "CooperativeExcelExportFilter":
        """
        Enforce required contributor_id for member financial exports.
        """
        if (
            self.report_type == CooperativeReportExportType.MEMBER_FINANCIAL
            and self.contributor_id is None
        ):
            raise ValueError("contributor_id is required for member_financial export.")
        return self


# ============================================================================
# SMALL REUSABLE RESPONSE SHAPES
# ============================================================================


class StatusCountItem(BaseModel):
    """
    Generic status-count pair used across summary responses.
    """

    status: str
    count: int


class ChannelCountItem(BaseModel):
    """
    Generic channel-count pair used for notification summaries.
    """

    channel: str
    count: int


class CurrencyAmountPair(BaseModel):
    """
    Generic amount response with optional currency metadata.
    """

    currency_id: Optional[int] = None
    currency_symbol: Optional[str] = None
    amount: Decimal = Field(default=Decimal("0.00"))


# ============================================================================
# DASHBOARD RESPONSE SCHEMAS
# ============================================================================


class DashboardMembersSnapshot(BaseModel):
    """
    Member population KPIs used on the dashboard.
    """

    total_members: int
    active_members: int
    pending_members: int
    inactive_members: int


class DashboardContributionSnapshot(BaseModel):
    """
    Contribution KPIs used on the dashboard.
    """

    total_contributions_count: int
    verified_contributions_count: int
    verified_contributions_amount: Decimal
    pending_contributions_count: int
    rejected_contributions_count: int


class DashboardLoanSnapshot(BaseModel):
    """
    Loan KPIs used on the dashboard.
    """

    total_loans_count: int
    active_loans_count: int
    completed_loans_count: int
    disbursed_loans_count: int
    defaulted_loans_count: int
    outstanding_loan_amount: Decimal


class DashboardWithdrawalSnapshot(BaseModel):
    """
    Withdrawal KPIs used on the dashboard.
    """

    total_withdrawals_count: int
    pending_withdrawals_count: int
    approved_withdrawals_count: int
    paid_withdrawals_count: int
    total_withdrawal_requested_amount: Decimal
    total_withdrawal_paid_amount: Decimal


class DashboardIncomeExpenseSnapshot(BaseModel):
    """
    Income / expense KPIs used on the dashboard.
    """

    total_income_amount: Decimal
    total_revenue_event_amount: Decimal
    total_expense_amount: Decimal
    net_surplus_amount: Decimal


class DashboardDistributionSnapshot(BaseModel):
    """
    Distribution KPIs used on the dashboard.
    """

    dividend_runs_count: int
    posted_dividend_runs_count: int
    dividend_total_posted_amount: Decimal
    profit_distribution_runs_count: int
    posted_profit_distribution_runs_count: int
    profit_distribution_total_posted_amount: Decimal


class DashboardNotificationSnapshot(BaseModel):
    """
    Notification KPIs used on the dashboard.
    """

    total_notifications_count: int
    unread_in_app_count: int
    failed_notifications_count: int
    channel_breakdown: List[ChannelCountItem]


class CooperativeDashboardSummaryResponse(BaseModel):
    """
    Top-level dashboard summary response.
    """

    program_id: Optional[int] = None
    date_from: Optional[date] = None
    date_to: Optional[date] = None

    members: DashboardMembersSnapshot
    contributions: DashboardContributionSnapshot
    loans: DashboardLoanSnapshot
    withdrawals: DashboardWithdrawalSnapshot
    income_expense: DashboardIncomeExpenseSnapshot
    distributions: DashboardDistributionSnapshot
    notifications: DashboardNotificationSnapshot


# ============================================================================
# CONTRIBUTION REPORT SCHEMAS
# ============================================================================


class ContributionSourceAmountItem(BaseModel):
    """
    Contribution total by source.
    """

    source: str
    count: int
    amount: Decimal


class ContributionMonthlyTrendItem(BaseModel):
    """
    Monthly contribution trend entry.
    """

    period_label: str
    count: int
    amount: Decimal


class CooperativeContributionSummaryResponse(BaseModel):
    """
    Aggregated contribution report response.
    """

    program_id: Optional[int] = None
    date_from: Optional[date] = None
    date_to: Optional[date] = None

    total_count: int
    verified_count: int
    pending_count: int
    rejected_count: int

    total_amount_all_statuses: Decimal
    total_verified_amount: Decimal

    status_breakdown: List[StatusCountItem]
    source_breakdown: List[ContributionSourceAmountItem]
    monthly_trend: List[ContributionMonthlyTrendItem]


# ============================================================================
# LOAN REPORT SCHEMAS
# ============================================================================


class LoanStatusAmountItem(BaseModel):
    """
    Loan count and amount by status.
    """

    status: str
    count: int
    amount: Decimal


class OutstandingLoanMemberItem(BaseModel):
    """
    Member-level outstanding loan entry.
    """

    contributor_id: Optional[int] = None
    member_name: str
    membership_no: Optional[str] = None
    outstanding_amount: Decimal
    active_loan_count: int


class CooperativeOutstandingLoanSummaryResponse(BaseModel):
    """
    Aggregated outstanding loan summary.
    """

    program_id: Optional[int] = None
    date_from: Optional[date] = None
    date_to: Optional[date] = None

    total_loans_count: int
    active_loans_count: int
    disbursed_loans_count: int
    completed_loans_count: int
    defaulted_loans_count: int

    total_requested_amount: Decimal
    total_approved_amount: Decimal
    total_outstanding_amount: Decimal

    status_breakdown: List[LoanStatusAmountItem]
    top_outstanding_members: List[OutstandingLoanMemberItem]


# ============================================================================
# WITHDRAWAL REPORT SCHEMAS
# ============================================================================


class WithdrawalStatusAmountItem(BaseModel):
    """
    Withdrawal count and amount by status.
    """

    status: str
    count: int
    requested_amount: Decimal
    approved_amount: Decimal


class CooperativeWithdrawalSummaryResponse(BaseModel):
    """
    Aggregated withdrawal summary response.
    """

    program_id: Optional[int] = None
    date_from: Optional[date] = None
    date_to: Optional[date] = None

    total_count: int
    pending_count: int
    approved_count: int
    paid_count: int
    rejected_count: int

    total_requested_amount: Decimal
    total_approved_amount: Decimal
    total_paid_amount: Decimal

    status_breakdown: List[WithdrawalStatusAmountItem]


# ============================================================================
# INCOME / EXPENSE REPORT SCHEMAS
# ============================================================================


class IncomeSourceAmountItem(BaseModel):
    """
    Income amount by income source type.
    """

    source_type: str
    count: int
    amount: Decimal


class RevenueTypeAmountItem(BaseModel):
    """
    Revenue event amount by revenue type.
    """

    revenue_type: str
    count: int
    amount: Decimal


class ExpenseStatusAmountItem(BaseModel):
    """
    Expense amount by status.
    """

    status: str
    count: int
    amount: Decimal


class IncomeExpenseMonthlyTrendItem(BaseModel):
    """
    Monthly combined financial trend.
    """

    period_label: str
    income_amount: Decimal
    revenue_event_amount: Decimal
    expense_amount: Decimal
    net_amount: Decimal


class CooperativeIncomeExpenseSummaryResponse(BaseModel):
    """
    Aggregated income / expense summary response.
    """

    program_id: Optional[int] = None
    date_from: Optional[date] = None
    date_to: Optional[date] = None

    total_income_transaction_amount: Decimal
    total_revenue_event_amount: Decimal
    total_expense_amount: Decimal
    net_surplus_amount: Decimal

    income_source_breakdown: List[IncomeSourceAmountItem]
    revenue_type_breakdown: List[RevenueTypeAmountItem]
    expense_status_breakdown: List[ExpenseStatusAmountItem]
    monthly_trend: List[IncomeExpenseMonthlyTrendItem]


# ============================================================================
# MEMBER FINANCIAL SUMMARY SCHEMAS
# ============================================================================


class MemberIdentitySummary(BaseModel):
    """
    Identity and profile block for member financial summary.
    """

    contributor_id: int
    user_id: int
    full_name: str
    email: Optional[str] = None
    phone_number: Optional[str] = None
    membership_no: str
    member_type: str
    member_status: str
    membership_class: str
    joined_on: Optional[date] = None


class MemberContributionSummary(BaseModel):
    """
    Member contribution KPIs.
    """

    total_contribution_count: int
    verified_contribution_count: int
    verified_contribution_amount: Decimal
    pending_contribution_amount: Decimal
    contribution_balance_cached: Decimal


class MemberLoanSummary(BaseModel):
    """
    Member loan KPIs.
    """

    total_loan_count: int
    active_loan_count: int
    completed_loan_count: int
    defaulted_loan_count: int
    total_requested_amount: Decimal
    total_approved_amount: Decimal
    outstanding_loan_balance_cached: Decimal


class MemberWithdrawalSummary(BaseModel):
    """
    Member withdrawal KPIs.
    """

    total_withdrawal_count: int
    approved_withdrawal_count: int
    paid_withdrawal_count: int
    total_requested_amount: Decimal
    total_paid_amount: Decimal


class MemberNotificationSummary(BaseModel):
    """
    Member notification KPIs.
    """

    total_notification_count: int
    unread_in_app_count: int
    failed_notification_count: int


class CooperativeMemberFinancialSummaryResponse(BaseModel):
    """
    Member-level consolidated financial summary response.
    """

    program_id: int
    date_from: Optional[date] = None
    date_to: Optional[date] = None

    member: MemberIdentitySummary
    contribution_summary: MemberContributionSummary
    loan_summary: MemberLoanSummary
    withdrawal_summary: MemberWithdrawalSummary
    notification_summary: MemberNotificationSummary
    wallet_balance_cached: Decimal


# ============================================================================
# EXCEL EXPORT RESPONSE SCHEMA
# ============================================================================


class CooperativeExcelExportMetaResponse(BaseModel):
    """
    Optional metadata schema for non-download preview endpoints if needed later.
    """

    report_type: CooperativeReportExportType
    filename: str
    generated_at: datetime