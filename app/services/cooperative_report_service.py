# services/cooperative_report_service.py
from __future__ import annotations

"""
services/cooperative_report_service.py

Service layer for the Cooperative Reporting / Dashboard Module.

Purpose
-------
This service orchestrates reporting workflows and sits between the route layer
and the report repository.

Implemented capabilities
------------------------
- dashboard summaries
- contribution summaries
- outstanding loan summaries
- withdrawal summaries
- income / expense summaries
- member financial summaries
- downloadable Excel reports

Architectural rules
-------------------
- Repository owns persistence and aggregation queries.
- Service owns:
  - validation
  - authorization / role gating if needed
  - transformation into response schemas
  - Excel workbook generation
  - delivery-friendly filenames and metadata

Excel implementation
--------------------
Excel exports are generated using openpyxl and returned by the route layer as
streaming downloads. The service keeps workbook-generation logic centralized so
that HTTP routes remain clean.
"""

from datetime import datetime
from decimal import Decimal
from io import BytesIO
from typing import Any, Dict, Iterable, List, Optional

from fastapi import HTTPException, status
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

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


class CooperativeReportService:
    """
    Application service for cooperative reporting and dashboard use cases.
    """

    def __init__(self, repository: CooperativeReportRepository) -> None:
        """
        Initialize the report service.

        Args:
            repository: Reporting repository bound to the active DB session.
        """
        self.repository = repository

    # =========================================================================
    # INTERNAL HELPERS
    # =========================================================================

    @staticmethod
    def _sheet_title_fill() -> PatternFill:
        """
        Title fill style for workbook section headers.

        Returns:
            openpyxl PatternFill.
        """
        return PatternFill("solid", fgColor="1F4E78")

    @staticmethod
    def _header_fill() -> PatternFill:
        """
        Header fill style for table headers.

        Returns:
            openpyxl PatternFill.
        """
        return PatternFill("solid", fgColor="D9EAF7")

    @staticmethod
    def _thin_border() -> Border:
        """
        Standard thin border for tables.

        Returns:
            openpyxl Border.
        """
        side = Side(style="thin", color="C0C0C0")
        return Border(left=side, right=side, top=side, bottom=side)

    @staticmethod
    def _format_money_cell(cell) -> None:
        """
        Apply a standard money format to an Excel cell.

        Args:
            cell: openpyxl cell.
        """
        cell.number_format = '#,##0.00;[Red](#,##0.00);-'

    @staticmethod
    def _autosize_columns(ws) -> None:
        """
        Auto-fit worksheet columns approximately based on content length.

        Args:
            ws: Worksheet.
        """
        for column_cells in ws.columns:
            max_length = 0
            column_letter = column_cells[0].column_letter
            for cell in column_cells:
                value = "" if cell.value is None else str(cell.value)
                max_length = max(max_length, len(value))
            ws.column_dimensions[column_letter].width = min(max(max_length + 2, 12), 40)

    def _validate_program_if_supplied(self, program_id: Optional[int]) -> None:
        """
        Ensure a supplied program exists.

        Args:
            program_id: Optional cooperative program ID.

        Raises:
            HTTPException: If a non-null program ID does not exist.
        """
        if program_id is None:
            return
        program = self.repository.get_program(program_id)
        if program is None:
            raise HTTPException(status_code=404, detail="Program not found.")

    def _validate_contributor_if_supplied(self, contributor_id: Optional[int]) -> None:
        """
        Ensure a supplied contributor exists.

        Args:
            contributor_id: Optional contributor ID.

        Raises:
            HTTPException: If contributor does not exist.
        """
        if contributor_id is None:
            return
        contributor = self.repository.get_contributor_with_user(contributor_id)
        if contributor is None:
            raise HTTPException(status_code=404, detail="Contributor not found.")

    # =========================================================================
    # SUMMARY METHODS
    # =========================================================================

    def get_dashboard_summary(
        self,
        *,
        program_id: Optional[int] = None,
        date_from=None,
        date_to=None,
    ) -> CooperativeDashboardSummaryResponse:
        """
        Return dashboard summary KPIs.

        Args:
            program_id: Optional program filter.
            date_from: Optional inclusive lower bound.
            date_to: Optional inclusive upper bound.

        Returns:
            Dashboard response schema.
        """
        self._validate_program_if_supplied(program_id)
        payload = self.repository.get_dashboard_summary(
            program_id=program_id,
            date_from=date_from,
            date_to=date_to,
        )
        return CooperativeDashboardSummaryResponse.model_validate(payload)

    def get_contribution_summary(
        self,
        *,
        program_id: Optional[int] = None,
        date_from=None,
        date_to=None,
    ) -> CooperativeContributionSummaryResponse:
        """
        Return contribution summary report.

        Args:
            program_id: Optional program filter.
            date_from: Optional payment-date lower bound.
            date_to: Optional payment-date upper bound.

        Returns:
            Contribution summary response.
        """
        self._validate_program_if_supplied(program_id)
        payload = self.repository.get_contribution_summary(
            program_id=program_id,
            date_from=date_from,
            date_to=date_to,
        )
        payload["program_id"] = program_id
        payload["date_from"] = date_from
        payload["date_to"] = date_to
        return CooperativeContributionSummaryResponse.model_validate(payload)

    def get_outstanding_loan_summary(
        self,
        *,
        program_id: Optional[int] = None,
        date_from=None,
        date_to=None,
    ) -> CooperativeOutstandingLoanSummaryResponse:
        """
        Return outstanding loan summary report.

        Args:
            program_id: Optional program filter.
            date_from: Optional lower bound.
            date_to: Optional upper bound.

        Returns:
            Loan summary response.
        """
        self._validate_program_if_supplied(program_id)
        payload = self.repository.get_outstanding_loan_summary(
            program_id=program_id,
            date_from=date_from,
            date_to=date_to,
        )
        payload["program_id"] = program_id
        payload["date_from"] = date_from
        payload["date_to"] = date_to
        return CooperativeOutstandingLoanSummaryResponse.model_validate(payload)

    def get_withdrawal_summary(
        self,
        *,
        program_id: Optional[int] = None,
        date_from=None,
        date_to=None,
    ) -> CooperativeWithdrawalSummaryResponse:
        """
        Return withdrawal summary report.
        """
        self._validate_program_if_supplied(program_id)
        payload = self.repository.get_withdrawal_summary(
            program_id=program_id,
            date_from=date_from,
            date_to=date_to,
        )
        payload["program_id"] = program_id
        payload["date_from"] = date_from
        payload["date_to"] = date_to
        return CooperativeWithdrawalSummaryResponse.model_validate(payload)

    def get_income_expense_summary(
        self,
        *,
        program_id: Optional[int] = None,
        date_from=None,
        date_to=None,
    ) -> CooperativeIncomeExpenseSummaryResponse:
        """
        Return income / expense summary report.
        """
        self._validate_program_if_supplied(program_id)
        payload = self.repository.get_income_expense_summary(
            program_id=program_id,
            date_from=date_from,
            date_to=date_to,
        )
        payload["program_id"] = program_id
        payload["date_from"] = date_from
        payload["date_to"] = date_to
        return CooperativeIncomeExpenseSummaryResponse.model_validate(payload)

    def get_member_financial_summary(
        self,
        *,
        payload: CooperativeMemberFinancialSummaryFilter,
    ) -> CooperativeMemberFinancialSummaryResponse:
        """
        Return member-level financial summary.

        Args:
            payload: Member financial filter payload.

        Returns:
            Member financial summary response.
        """
        self._validate_contributor_if_supplied(payload.contributor_id)

        result = self.repository.get_member_financial_summary(
            contributor_id=payload.contributor_id,
            date_from=payload.date_from,
            date_to=payload.date_to,
        )
        if result is None:
            raise HTTPException(status_code=404, detail="Contributor not found.")

        # If caller supplied program_id, enforce contributor program match.
        if payload.program_id is not None and result["program_id"] != payload.program_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Contributor does not belong to the supplied program.",
            )

        result["date_from"] = payload.date_from
        result["date_to"] = payload.date_to
        return CooperativeMemberFinancialSummaryResponse.model_validate(result)

    # =========================================================================
    # EXCEL HELPERS
    # =========================================================================

    def _write_title(self, ws, title: str, end_col: int = 6) -> None:
        """
        Write a merged title row to a worksheet.

        Args:
            ws: Target worksheet.
            title: Title text.
            end_col: Ending column index for merged title.
        """
        ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=end_col)
        cell = ws.cell(row=1, column=1, value=title)
        cell.font = Font(bold=True, color="FFFFFF", size=12)
        cell.fill = self._sheet_title_fill()
        cell.alignment = Alignment(horizontal="left", vertical="center")

    def _write_key_value_block(
        self,
        ws,
        start_row: int,
        title: str,
        items: List[tuple[str, Any]],
    ) -> int:
        """
        Write a key-value summary block.

        Args:
            ws: Worksheet.
            start_row: Starting row.
            title: Block title.
            items: Sequence of (label, value) pairs.

        Returns:
            Next available row after the block.
        """
        ws.cell(row=start_row, column=1, value=title)
        ws.cell(row=start_row, column=1).font = Font(bold=True)
        ws.cell(row=start_row, column=1).fill = self._header_fill()

        row = start_row + 1
        for label, value in items:
            ws.cell(row=row, column=1, value=label)
            value_cell = ws.cell(row=row, column=2, value=value)
            if isinstance(value, Decimal):
                self._format_money_cell(value_cell)
            row += 1

        return row + 1

    def _write_table(
        self,
        ws,
        start_row: int,
        headers: List[str],
        rows: List[List[Any]],
        money_columns: Optional[List[int]] = None,
        date_columns: Optional[List[int]] = None,
    ) -> int:
        """
        Write a rectangular table to a worksheet.

        Args:
            ws: Worksheet.
            start_row: Starting row.
            headers: Header texts.
            rows: 2D row data.
            money_columns: 1-based indices of money columns.
            date_columns: 1-based indices of date columns.

        Returns:
            Next available row after the table.
        """
        money_columns = money_columns or []
        date_columns = date_columns or []

        for col_idx, header in enumerate(headers, start=1):
            cell = ws.cell(row=start_row, column=col_idx, value=header)
            cell.font = Font(bold=True)
            cell.fill = self._header_fill()
            cell.border = self._thin_border()
            cell.alignment = Alignment(horizontal="center")

        row_idx = start_row + 1
        for row_values in rows:
            for col_idx, value in enumerate(row_values, start=1):
                cell = ws.cell(row=row_idx, column=col_idx, value=value)
                cell.border = self._thin_border()

                if col_idx in money_columns and value is not None:
                    self._format_money_cell(cell)

                if col_idx in date_columns and value is not None:
                    cell.number_format = "yyyy-mm-dd"

            row_idx += 1

        return row_idx + 1

    def _build_dashboard_workbook(self, *, program_id=None, date_from=None, date_to=None) -> BytesIO:
        """
        Build dashboard workbook.

        Returns:
            In-memory Excel file.
        """
        summary = self.get_dashboard_summary(
            program_id=program_id,
            date_from=date_from,
            date_to=date_to,
        )

        wb = Workbook()
        ws = wb.active
        ws.title = "Dashboard"

        self._write_title(ws, "Cooperative Dashboard Summary", end_col=6)

        row = 3
        row = self._write_key_value_block(
            ws,
            row,
            "Filter Context",
            [
                ("Program ID", summary.program_id),
                ("Date From", summary.date_from),
                ("Date To", summary.date_to),
            ],
        )

        row = self._write_key_value_block(
            ws,
            row,
            "Members",
            [
                ("Total Members", summary.members.total_members),
                ("Active Members", summary.members.active_members),
                ("Pending Members", summary.members.pending_members),
                ("Inactive Members", summary.members.inactive_members),
            ],
        )

        row = self._write_key_value_block(
            ws,
            row,
            "Contributions",
            [
                ("Total Contributions Count", summary.contributions.total_contributions_count),
                ("Verified Contributions Count", summary.contributions.verified_contributions_count),
                ("Verified Contributions Amount", summary.contributions.verified_contributions_amount),
                ("Pending Contributions Count", summary.contributions.pending_contributions_count),
                ("Rejected Contributions Count", summary.contributions.rejected_contributions_count),
            ],
        )

        row = self._write_key_value_block(
            ws,
            row,
            "Loans",
            [
                ("Total Loans Count", summary.loans.total_loans_count),
                ("Active Loans Count", summary.loans.active_loans_count),
                ("Disbursed Loans Count", summary.loans.disbursed_loans_count),
                ("Completed Loans Count", summary.loans.completed_loans_count),
                ("Defaulted Loans Count", summary.loans.defaulted_loans_count),
                ("Outstanding Loan Amount", summary.loans.outstanding_loan_amount),
            ],
        )

        row = self._write_key_value_block(
            ws,
            row,
            "Withdrawals",
            [
                ("Total Withdrawals Count", summary.withdrawals.total_withdrawals_count),
                ("Pending Withdrawals Count", summary.withdrawals.pending_withdrawals_count),
                ("Approved Withdrawals Count", summary.withdrawals.approved_withdrawals_count),
                ("Paid Withdrawals Count", summary.withdrawals.paid_withdrawals_count),
                ("Requested Amount", summary.withdrawals.total_withdrawal_requested_amount),
                ("Paid Amount", summary.withdrawals.total_withdrawal_paid_amount),
            ],
        )

        row = self._write_key_value_block(
            ws,
            row,
            "Income / Expense",
            [
                ("Income Transaction Amount", summary.income_expense.total_income_amount),
                ("Revenue Event Amount", summary.income_expense.total_revenue_event_amount),
                ("Expense Amount", summary.income_expense.total_expense_amount),
                ("Net Surplus", summary.income_expense.net_surplus_amount),
            ],
        )

        row = self._write_key_value_block(
            ws,
            row,
            "Distributions",
            [
                ("Dividend Runs", summary.distributions.dividend_runs_count),
                ("Posted Dividend Runs", summary.distributions.posted_dividend_runs_count),
                ("Dividend Posted Amount", summary.distributions.dividend_total_posted_amount),
                ("Profit Distribution Runs", summary.distributions.profit_distribution_runs_count),
                ("Posted Profit Distribution Runs", summary.distributions.posted_profit_distribution_runs_count),
                ("Profit Posted Amount", summary.distributions.profit_distribution_total_posted_amount),
            ],
        )

        row = self._write_key_value_block(
            ws,
            row,
            "Notifications",
            [
                ("Total Notifications", summary.notifications.total_notifications_count),
                ("Unread In-App", summary.notifications.unread_in_app_count),
                ("Failed Notifications", summary.notifications.failed_notifications_count),
            ],
        )

        if summary.notifications.channel_breakdown:
            channel_rows = [
                [item.channel, item.count]
                for item in summary.notifications.channel_breakdown
            ]
            self._write_table(
                ws,
                row,
                ["Channel", "Count"],
                channel_rows,
            )

        self._autosize_columns(ws)

        output = BytesIO()
        wb.save(output)
        output.seek(0)
        return output

    def _build_contributions_workbook(self, *, program_id=None, date_from=None, date_to=None) -> BytesIO:
        """
        Build contribution workbook with summary and detail sheets.
        """
        summary = self.get_contribution_summary(
            program_id=program_id,
            date_from=date_from,
            date_to=date_to,
        )
        rows = self.repository.list_contribution_export_rows(
            program_id=program_id,
            date_from=date_from,
            date_to=date_to,
        )

        wb = Workbook()
        ws = wb.active
        ws.title = "Summary"
        self._write_title(ws, "Contribution Summary", end_col=5)

        row = 3
        row = self._write_key_value_block(
            ws,
            row,
            "Contribution KPIs",
            [
                ("Total Count", summary.total_count),
                ("Verified Count", summary.verified_count),
                ("Pending Count", summary.pending_count),
                ("Rejected Count", summary.rejected_count),
                ("Total Amount (All Statuses)", summary.total_amount_all_statuses),
                ("Total Verified Amount", summary.total_verified_amount),
            ],
        )

        if summary.status_breakdown:
            row = self._write_table(
                ws,
                row,
                ["Status", "Count"],
                [[item.status, item.count] for item in summary.status_breakdown],
            )

        if summary.source_breakdown:
            row = self._write_table(
                ws,
                row,
                ["Source", "Count", "Amount"],
                [[item.source, item.count, item.amount] for item in summary.source_breakdown],
                money_columns=[3],
            )

        if summary.monthly_trend:
            self._write_table(
                ws,
                row,
                ["Period", "Count", "Amount"],
                [[item.period_label, item.count, item.amount] for item in summary.monthly_trend],
                money_columns=[3],
            )

        detail_ws = wb.create_sheet("Contribution Details")
        self._write_title(detail_ws, "Contribution Detail Rows", end_col=10)
        self._write_table(
            detail_ws,
            3,
            [
                "Contribution ID",
                "Program ID",
                "Contributor ID",
                "Member Name",
                "Membership No",
                "Source",
                "Status",
                "Amount",
                "Payment Date",
                "Period Start",
                "Period End",
                "Batch Reference",
                "Bulk Upload Reference",
            ],
            [
                [
                    r["contribution_id"],
                    r["program_id"],
                    r["contributor_id"],
                    r["member_name"],
                    r["membership_no"],
                    r["source"],
                    r["status"],
                    r["amount"],
                    r["payment_date"],
                    r["period_start"],
                    r["period_end"],
                    r["batch_reference"],
                    r["bulk_upload_reference"],
                ]
                for r in rows
            ],
            money_columns=[8],
            date_columns=[9, 10, 11],
        )

        self._autosize_columns(ws)
        self._autosize_columns(detail_ws)

        output = BytesIO()
        wb.save(output)
        output.seek(0)
        return output

    def _build_loans_workbook(self, *, program_id=None, date_from=None, date_to=None) -> BytesIO:
        """
        Build outstanding loans workbook.
        """
        summary = self.get_outstanding_loan_summary(
            program_id=program_id,
            date_from=date_from,
            date_to=date_to,
        )
        rows = self.repository.list_loan_export_rows(
            program_id=program_id,
            date_from=date_from,
            date_to=date_to,
        )

        wb = Workbook()
        ws = wb.active
        ws.title = "Summary"
        self._write_title(ws, "Outstanding Loan Summary", end_col=5)

        row = 3
        row = self._write_key_value_block(
            ws,
            row,
            "Loan KPIs",
            [
                ("Total Loans Count", summary.total_loans_count),
                ("Active Loans Count", summary.active_loans_count),
                ("Disbursed Loans Count", summary.disbursed_loans_count),
                ("Completed Loans Count", summary.completed_loans_count),
                ("Defaulted Loans Count", summary.defaulted_loans_count),
                ("Total Requested Amount", summary.total_requested_amount),
                ("Total Approved Amount", summary.total_approved_amount),
                ("Total Outstanding Amount", summary.total_outstanding_amount),
            ],
        )

        if summary.status_breakdown:
            row = self._write_table(
                ws,
                row,
                ["Status", "Count", "Amount"],
                [[item.status, item.count, item.amount] for item in summary.status_breakdown],
                money_columns=[3],
            )

        if summary.top_outstanding_members:
            self._write_table(
                ws,
                row,
                ["Contributor ID", "Member Name", "Membership No", "Outstanding Amount", "Active Loan Count"],
                [
                    [
                        item.contributor_id,
                        item.member_name,
                        item.membership_no,
                        item.outstanding_amount,
                        item.active_loan_count,
                    ]
                    for item in summary.top_outstanding_members
                ],
                money_columns=[4],
            )

        detail_ws = wb.create_sheet("Loan Details")
        self._write_title(detail_ws, "Loan Detail Rows", end_col=10)
        self._write_table(
            detail_ws,
            3,
            [
                "Loan ID",
                "Program ID",
                "Contributor ID",
                "Member Name",
                "Membership No",
                "Status",
                "Borrower Type",
                "Amount Requested",
                "Approved Amount",
                "Interest Rate",
                "Tenure Months",
                "Submitted At",
                "Disbursed At",
                "Outstanding Balance Cached",
            ],
            [
                [
                    r["loan_id"],
                    r["program_id"],
                    r["contributor_id"],
                    r["member_name"],
                    r["membership_no"],
                    r["status"],
                    r["borrower_type"],
                    r["amount_requested"],
                    r["approved_amount"],
                    r["interest_rate"],
                    r["tenure_months"],
                    r["submitted_at"],
                    r["disbursed_at"],
                    r["outstanding_balance_cached"],
                ]
                for r in rows
            ],
            money_columns=[8, 9, 10, 14],
        )

        self._autosize_columns(ws)
        self._autosize_columns(detail_ws)

        output = BytesIO()
        wb.save(output)
        output.seek(0)
        return output

    def _build_withdrawals_workbook(self, *, program_id=None, date_from=None, date_to=None) -> BytesIO:
        """
        Build withdrawal workbook.
        """
        summary = self.get_withdrawal_summary(
            program_id=program_id,
            date_from=date_from,
            date_to=date_to,
        )
        rows = self.repository.list_withdrawal_export_rows(
            program_id=program_id,
            date_from=date_from,
            date_to=date_to,
        )

        wb = Workbook()
        ws = wb.active
        ws.title = "Summary"
        self._write_title(ws, "Withdrawal Summary", end_col=5)

        row = 3
        row = self._write_key_value_block(
            ws,
            row,
            "Withdrawal KPIs",
            [
                ("Total Count", summary.total_count),
                ("Pending Count", summary.pending_count),
                ("Approved Count", summary.approved_count),
                ("Paid Count", summary.paid_count),
                ("Rejected Count", summary.rejected_count),
                ("Requested Amount", summary.total_requested_amount),
                ("Approved Amount", summary.total_approved_amount),
                ("Paid Amount", summary.total_paid_amount),
            ],
        )

        if summary.status_breakdown:
            self._write_table(
                ws,
                row,
                ["Status", "Count", "Requested Amount", "Approved Amount"],
                [
                    [item.status, item.count, item.requested_amount, item.approved_amount]
                    for item in summary.status_breakdown
                ],
                money_columns=[3, 4],
            )

        detail_ws = wb.create_sheet("Withdrawal Details")
        self._write_title(detail_ws, "Withdrawal Detail Rows", end_col=10)
        self._write_table(
            detail_ws,
            3,
            [
                "Withdrawal ID",
                "Program ID",
                "Contributor ID",
                "Member Name",
                "Membership No",
                "Withdrawal Type",
                "Status",
                "Requested Amount",
                "Approved Amount",
                "Reason",
                "Notice Date",
                "Approved At",
            ],
            [
                [
                    r["withdrawal_id"],
                    r["program_id"],
                    r["contributor_id"],
                    r["member_name"],
                    r["membership_no"],
                    r["withdrawal_type"],
                    r["status"],
                    r["requested_amount"],
                    r["approved_amount"],
                    r["requested_reason"],
                    r["notice_date"],
                    r["approved_at"],
                ]
                for r in rows
            ],
            money_columns=[8, 9],
            date_columns=[11],
        )

        self._autosize_columns(ws)
        self._autosize_columns(detail_ws)

        output = BytesIO()
        wb.save(output)
        output.seek(0)
        return output

    def _build_income_expense_workbook(self, *, program_id=None, date_from=None, date_to=None) -> BytesIO:
        """
        Build income / expense workbook with multiple sheets.
        """
        summary = self.get_income_expense_summary(
            program_id=program_id,
            date_from=date_from,
            date_to=date_to,
        )
        grouped = self.repository.list_income_expense_export_rows(
            program_id=program_id,
            date_from=date_from,
            date_to=date_to,
        )

        wb = Workbook()
        ws = wb.active
        ws.title = "Summary"
        self._write_title(ws, "Income / Expense Summary", end_col=5)

        row = 3
        row = self._write_key_value_block(
            ws,
            row,
            "Financial KPIs",
            [
                ("Income Transaction Amount", summary.total_income_transaction_amount),
                ("Revenue Event Amount", summary.total_revenue_event_amount),
                ("Expense Amount", summary.total_expense_amount),
                ("Net Surplus", summary.net_surplus_amount),
            ],
        )

        if summary.income_source_breakdown:
            row = self._write_table(
                ws,
                row,
                ["Income Source", "Count", "Amount"],
                [
                    [item.source_type, item.count, item.amount]
                    for item in summary.income_source_breakdown
                ],
                money_columns=[3],
            )

        if summary.revenue_type_breakdown:
            row = self._write_table(
                ws,
                row,
                ["Revenue Type", "Count", "Amount"],
                [
                    [item.revenue_type, item.count, item.amount]
                    for item in summary.revenue_type_breakdown
                ],
                money_columns=[3],
            )

        if summary.expense_status_breakdown:
            row = self._write_table(
                ws,
                row,
                ["Expense Status", "Count", "Amount"],
                [
                    [item.status, item.count, item.amount]
                    for item in summary.expense_status_breakdown
                ],
                money_columns=[3],
            )

        if summary.monthly_trend:
            self._write_table(
                ws,
                row,
                ["Period", "Income", "Revenue", "Expense", "Net"],
                [
                    [
                        item.period_label,
                        item.income_amount,
                        item.revenue_event_amount,
                        item.expense_amount,
                        item.net_amount,
                    ]
                    for item in summary.monthly_trend
                ],
                money_columns=[2, 3, 4, 5],
            )

        income_ws = wb.create_sheet("Income Transactions")
        self._write_title(income_ws, "Income Transactions", end_col=8)
        self._write_table(
            income_ws,
            3,
            [
                "Income Transaction ID",
                "Program ID",
                "Source Type",
                "Amount",
                "Transaction Date",
                "Reference",
                "Description",
                "Verification Status",
            ],
            [
                [
                    r["income_transaction_id"],
                    r["program_id"],
                    r["source_type"],
                    r["amount"],
                    r["transaction_date"],
                    r["reference"],
                    r["description"],
                    r["verification_status"],
                ]
                for r in grouped["income_transactions"]
            ],
            money_columns=[4],
            date_columns=[5],
        )

        revenue_ws = wb.create_sheet("Revenue Events")
        self._write_title(revenue_ws, "Revenue Events", end_col=7)
        self._write_table(
            revenue_ws,
            3,
            ["Revenue Event ID", "Program ID", "Revenue Type", "Amount", "Event Date", "Reference", "Note"],
            [
                [
                    r["revenue_event_id"],
                    r["program_id"],
                    r["revenue_type"],
                    r["amount"],
                    r["event_date"],
                    r["reference"],
                    r["note"],
                ]
                for r in grouped["revenue_events"]
            ],
            money_columns=[4],
            date_columns=[5],
        )

        expense_ws = wb.create_sheet("Expenses")
        self._write_title(expense_ws, "Expenses", end_col=9)
        self._write_table(
            expense_ws,
            3,
            [
                "Expense ID",
                "Program ID",
                "Expense Source",
                "Status",
                "Amount",
                "Expense Date",
                "Vendor Name",
                "Description",
                "Posted At",
            ],
            [
                [
                    r["expense_id"],
                    r["program_id"],
                    r["expense_source"],
                    r["status"],
                    r["amount"],
                    r["expense_date"],
                    r["vendor_name"],
                    r["description"],
                    r["posted_at"],
                ]
                for r in grouped["expenses"]
            ],
            money_columns=[5],
            date_columns=[6],
        )

        for sheet in wb.worksheets:
            self._autosize_columns(sheet)

        output = BytesIO()
        wb.save(output)
        output.seek(0)
        return output

    def _build_member_financial_workbook(
        self,
        *,
        payload: CooperativeMemberFinancialSummaryFilter,
    ) -> BytesIO:
        """
        Build member financial workbook.
        """
        summary = self.get_member_financial_summary(payload=payload)

        wb = Workbook()
        ws = wb.active
        ws.title = "Member Financial"
        self._write_title(ws, "Member Financial Summary", end_col=6)

        row = 3
        row = self._write_key_value_block(
            ws,
            row,
            "Member Profile",
            [
                ("Contributor ID", summary.member.contributor_id),
                ("User ID", summary.member.user_id),
                ("Full Name", summary.member.full_name),
                ("Email", summary.member.email),
                ("Phone Number", summary.member.phone_number),
                ("Membership No", summary.member.membership_no),
                ("Member Type", summary.member.member_type),
                ("Member Status", summary.member.member_status),
                ("Membership Class", summary.member.membership_class),
                ("Joined On", summary.member.joined_on),
            ],
        )

        row = self._write_key_value_block(
            ws,
            row,
            "Contribution Summary",
            [
                ("Total Contribution Count", summary.contribution_summary.total_contribution_count),
                ("Verified Contribution Count", summary.contribution_summary.verified_contribution_count),
                ("Verified Contribution Amount", summary.contribution_summary.verified_contribution_amount),
                ("Pending Contribution Amount", summary.contribution_summary.pending_contribution_amount),
                ("Contribution Balance Cached", summary.contribution_summary.contribution_balance_cached),
            ],
        )

        row = self._write_key_value_block(
            ws,
            row,
            "Loan Summary",
            [
                ("Total Loan Count", summary.loan_summary.total_loan_count),
                ("Active Loan Count", summary.loan_summary.active_loan_count),
                ("Completed Loan Count", summary.loan_summary.completed_loan_count),
                ("Defaulted Loan Count", summary.loan_summary.defaulted_loan_count),
                ("Total Requested Amount", summary.loan_summary.total_requested_amount),
                ("Total Approved Amount", summary.loan_summary.total_approved_amount),
                ("Outstanding Loan Balance Cached", summary.loan_summary.outstanding_loan_balance_cached),
            ],
        )

        row = self._write_key_value_block(
            ws,
            row,
            "Withdrawal Summary",
            [
                ("Total Withdrawal Count", summary.withdrawal_summary.total_withdrawal_count),
                ("Approved Withdrawal Count", summary.withdrawal_summary.approved_withdrawal_count),
                ("Paid Withdrawal Count", summary.withdrawal_summary.paid_withdrawal_count),
                ("Total Requested Amount", summary.withdrawal_summary.total_requested_amount),
                ("Total Paid Amount", summary.withdrawal_summary.total_paid_amount),
            ],
        )

        row = self._write_key_value_block(
            ws,
            row,
            "Notification Summary",
            [
                ("Total Notification Count", summary.notification_summary.total_notification_count),
                ("Unread In-App Count", summary.notification_summary.unread_in_app_count),
                ("Failed Notification Count", summary.notification_summary.failed_notification_count),
                ("Wallet Balance Cached", summary.wallet_balance_cached),
            ],
        )

        self._autosize_columns(ws)

        output = BytesIO()
        wb.save(output)
        output.seek(0)
        return output

    # =========================================================================
    # PUBLIC EXCEL EXPORT
    # =========================================================================

    def generate_excel_report(
        self,
        *,
        payload: CooperativeExcelExportFilter,
    ) -> tuple[str, BytesIO]:
        """
        Generate an Excel report and return its filename with content.

        Args:
            payload: Export filter payload.

        Returns:
            Tuple of (filename, in-memory bytes buffer).
        """
        self._validate_program_if_supplied(payload.program_id)
        self._validate_contributor_if_supplied(payload.contributor_id)

        timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")

        if payload.report_type.value == "dashboard":
            filename = f"cooperative_dashboard_{timestamp}.xlsx"
            file_obj = self._build_dashboard_workbook(
                program_id=payload.program_id,
                date_from=payload.date_from,
                date_to=payload.date_to,
            )
            return filename, file_obj

        if payload.report_type.value == "contributions":
            filename = f"cooperative_contributions_report_{timestamp}.xlsx"
            file_obj = self._build_contributions_workbook(
                program_id=payload.program_id,
                date_from=payload.date_from,
                date_to=payload.date_to,
            )
            return filename, file_obj

        if payload.report_type.value == "loans":
            filename = f"cooperative_loans_report_{timestamp}.xlsx"
            file_obj = self._build_loans_workbook(
                program_id=payload.program_id,
                date_from=payload.date_from,
                date_to=payload.date_to,
            )
            return filename, file_obj

        if payload.report_type.value == "withdrawals":
            filename = f"cooperative_withdrawals_report_{timestamp}.xlsx"
            file_obj = self._build_withdrawals_workbook(
                program_id=payload.program_id,
                date_from=payload.date_from,
                date_to=payload.date_to,
            )
            return filename, file_obj

        if payload.report_type.value == "income_expense":
            filename = f"cooperative_income_expense_report_{timestamp}.xlsx"
            file_obj = self._build_income_expense_workbook(
                program_id=payload.program_id,
                date_from=payload.date_from,
                date_to=payload.date_to,
            )
            return filename, file_obj

        if payload.report_type.value == "member_financial":
            filename = f"cooperative_member_financial_report_{payload.contributor_id}_{timestamp}.xlsx"
            file_obj = self._build_member_financial_workbook(
                payload=CooperativeMemberFinancialSummaryFilter(
                    program_id=payload.program_id,
                    date_from=payload.date_from,
                    date_to=payload.date_to,
                    contributor_id=payload.contributor_id,
                )
            )
            return filename, file_obj

        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported report type.",
        )