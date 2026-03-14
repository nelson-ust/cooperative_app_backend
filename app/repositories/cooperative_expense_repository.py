
from __future__ import annotations

"""
repositories/cooperative_expense_repository.py

Persistence repository for the Cooperative Expense Management Module.

Purpose
-------
This repository centralizes all database-facing operations required for
cooperative expense management.

Covered model
-------------
- CooperativeExpense

Supporting related models
-------------------------
- CooperativeRequest
- CooperativeRequestWorkflow
- CooperativeWalletTransaction
- AuditLog

Covered capabilities
--------------------
- expense creation
- receipt upload persistence support
- request/workflow linkage lookups
- approval and rejection state persistence
- posting into wallet where appropriate
- tracking posted_wallet_tx_id
- expense lifecycle transitions
- finance reporting support

Repository boundary
-------------------
This repository only handles:
- ORM reads
- ORM writes
- filtered listings
- reporting-oriented aggregation helpers
- wallet posting persistence helpers
- audit log persistence

This repository does NOT:
- enforce HTTP semantics
- make authorization decisions
- upload files to S3
- decide approval policy
- decide posting eligibility rules

Those responsibilities belong to the service layer.
"""

import datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional, Sequence, Tuple

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models.all_models import (
    ActionEnum,
    AuditLog,
    CooperativeExpense,
    CooperativeExpenseCategory,
    CooperativeExpenseSource,
    CooperativeExpenseStatus,
    CooperativeRequest,
    CooperativeRequestWorkflow,
    CooperativeWalletTransaction,
    CooperativeWalletTxType,
)


class CooperativeExpenseRepository:
    """
    Repository for cooperative expense persistence and related helper queries.

    Transaction model
    -----------------
    Repository methods generally:
    - add/update/delete ORM rows
    - flush and refresh affected instances
    - do not commit automatically unless the service explicitly calls commit()

    The service layer should own transaction boundaries.
    """

    def __init__(self, db: Session) -> None:
        """
        Initialize repository.

        Args:
            db: Active SQLAlchemy session.
        """
        self.db = db

    @staticmethod
    def _utcnow() -> datetime.datetime:
        """
        Return current UTC datetime.

        Returns:
            Current naive UTC datetime.
        """
        return datetime.datetime.utcnow()

    # =========================================================================
    # CORE LOOKUPS
    # =========================================================================

    def get_by_id(
        self,
        expense_id: int,
        *,
        with_related: bool = True,
    ) -> Optional[CooperativeExpense]:
        """
        Fetch an expense by ID.

        Args:
            expense_id: Expense primary key.
            with_related: Whether to eager-load useful related rows.

        Returns:
            Expense row or None.
        """
        stmt = select(CooperativeExpense)

        if with_related:
            stmt = stmt.options(
                selectinload(CooperativeExpense.category),
                selectinload(CooperativeExpense.request),
                selectinload(CooperativeExpense.currency),
                selectinload(CooperativeExpense.posted_wallet_tx),
                selectinload(CooperativeExpense.created_by_user),
                selectinload(CooperativeExpense.posted_by_user),
            )

        stmt = stmt.where(CooperativeExpense.id == expense_id)
        return self.db.execute(stmt).scalar_one_or_none()

    def get_by_request_id(
        self,
        request_id: int,
        *,
        with_related: bool = True,
    ) -> Optional[CooperativeExpense]:
        """
        Fetch an expense by linked request ID.

        Args:
            request_id: Linked request primary key.
            with_related: Whether to eager-load useful related rows.

        Returns:
            Expense row or None.
        """
        stmt = select(CooperativeExpense)

        if with_related:
            stmt = stmt.options(
                selectinload(CooperativeExpense.category),
                selectinload(CooperativeExpense.request),
                selectinload(CooperativeExpense.currency),
                selectinload(CooperativeExpense.posted_wallet_tx),
                selectinload(CooperativeExpense.created_by_user),
                selectinload(CooperativeExpense.posted_by_user),
            )

        stmt = stmt.where(CooperativeExpense.request_id == request_id)
        return self.db.execute(stmt).scalar_one_or_none()

    def get_request_by_id(
        self,
        request_id: int,
        *,
        with_workflow: bool = True,
    ) -> Optional[CooperativeRequest]:
        """
        Fetch a cooperative request by ID.

        Args:
            request_id: Request primary key.
            with_workflow: Whether to eager-load workflow.

        Returns:
            Request row or None.
        """
        stmt = select(CooperativeRequest)

        if with_workflow:
            stmt = stmt.options(
                selectinload(CooperativeRequest.workflow),
            )

        stmt = stmt.where(CooperativeRequest.id == request_id)
        return self.db.execute(stmt).scalar_one_or_none()

    def get_request_workflow_by_request_id(
        self,
        request_id: int,
    ) -> Optional[CooperativeRequestWorkflow]:
        """
        Fetch workflow by request ID.

        Args:
            request_id: Request primary key.

        Returns:
            Workflow row or None.
        """
        stmt = select(CooperativeRequestWorkflow).where(
            CooperativeRequestWorkflow.request_id == request_id
        )
        return self.db.execute(stmt).scalar_one_or_none()

    def get_category_by_id(
        self,
        category_id: int,
    ) -> Optional[CooperativeExpenseCategory]:
        """
        Fetch an expense category by ID.

        Args:
            category_id: Expense category primary key.

        Returns:
            Category row or None.
        """
        stmt = select(CooperativeExpenseCategory).where(
            CooperativeExpenseCategory.id == category_id
        )
        return self.db.execute(stmt).scalar_one_or_none()

    def get_wallet_transaction_by_id(
        self,
        wallet_tx_id: int,
    ) -> Optional[CooperativeWalletTransaction]:
        """
        Fetch a wallet transaction by ID.

        Args:
            wallet_tx_id: Wallet transaction primary key.

        Returns:
            Wallet transaction row or None.
        """
        stmt = select(CooperativeWalletTransaction).where(
            CooperativeWalletTransaction.id == wallet_tx_id
        )
        return self.db.execute(stmt).scalar_one_or_none()

    # =========================================================================
    # LISTING / FILTERING
    # =========================================================================

    def list_expenses(
        self,
        *,
        program_id: int,
        category_id: Optional[int] = None,
        status: Optional[CooperativeExpenseStatus] = None,
        expense_source: Optional[CooperativeExpenseSource] = None,
        currency_id: Optional[int] = None,
        request_id: Optional[int] = None,
        posted_only: Optional[bool] = None,
        include_inactive: bool = False,
        date_from: Optional[datetime.date] = None,
        date_to: Optional[datetime.date] = None,
        search: Optional[str] = None,
        skip: int = 0,
        limit: int = 100,
    ) -> Tuple[int, List[CooperativeExpense]]:
        """
        List expenses using reporting-friendly filters.

        Supported filters
        -----------------
        - program_id
        - category_id
        - status
        - expense_source
        - currency_id
        - request_id
        - posted_only
        - include_inactive
        - expense_date range
        - search across vendor_name and description

        Args:
            program_id: Cooperative program ID.
            category_id: Optional category filter.
            status: Optional status filter.
            expense_source: Optional source filter.
            currency_id: Optional currency filter.
            request_id: Optional linked request filter.
            posted_only: If True return only posted, if False only unposted, if None all.
            include_inactive: Whether to include inactive rows.
            date_from: Optional start date.
            date_to: Optional end date.
            search: Optional search term.
            skip: Pagination offset.
            limit: Pagination limit.

        Returns:
            Tuple of (total_count, expense_rows).
        """
        filters = [CooperativeExpense.program_id == program_id]

        if category_id is not None:
            filters.append(CooperativeExpense.category_id == category_id)

        if status is not None:
            filters.append(CooperativeExpense.status == status)

        if expense_source is not None:
            filters.append(CooperativeExpense.expense_source == expense_source)

        if currency_id is not None:
            filters.append(CooperativeExpense.currency_id == currency_id)

        if request_id is not None:
            filters.append(CooperativeExpense.request_id == request_id)

        if posted_only is True:
            filters.append(CooperativeExpense.posted_wallet_tx_id.is_not(None))
        elif posted_only is False:
            filters.append(CooperativeExpense.posted_wallet_tx_id.is_(None))

        if not include_inactive:
            filters.append(CooperativeExpense.is_active.is_(True))

        if date_from is not None:
            filters.append(CooperativeExpense.expense_date >= date_from)

        if date_to is not None:
            filters.append(CooperativeExpense.expense_date <= date_to)

        if search:
            pattern = f"%{search.strip()}%"
            filters.append(
                or_(
                    CooperativeExpense.vendor_name.ilike(pattern),
                    CooperativeExpense.description.ilike(pattern),
                )
            )

        count_stmt = select(func.count(CooperativeExpense.id)).where(*filters)
        total = self.db.execute(count_stmt).scalar_one()

        stmt = (
            select(CooperativeExpense)
            .options(
                selectinload(CooperativeExpense.category),
                selectinload(CooperativeExpense.request),
                selectinload(CooperativeExpense.currency),
                selectinload(CooperativeExpense.posted_wallet_tx),
                selectinload(CooperativeExpense.created_by_user),
                selectinload(CooperativeExpense.posted_by_user),
            )
            .where(*filters)
            .order_by(
                CooperativeExpense.expense_date.desc(),
                CooperativeExpense.id.desc(),
            )
            .offset(skip)
            .limit(limit)
        )

        rows = list(self.db.execute(stmt).scalars().unique().all())
        return total, rows

    # =========================================================================
    # REPORTING / AGGREGATION SUPPORT
    # =========================================================================

    def get_report_totals(
        self,
        *,
        program_id: int,
        category_id: Optional[int] = None,
        status: Optional[CooperativeExpenseStatus] = None,
        expense_source: Optional[CooperativeExpenseSource] = None,
        currency_id: Optional[int] = None,
        request_id: Optional[int] = None,
        posted_only: Optional[bool] = None,
        include_inactive: bool = False,
        date_from: Optional[datetime.date] = None,
        date_to: Optional[datetime.date] = None,
        search: Optional[str] = None,
    ) -> Dict[str, Decimal | int]:
        """
        Compute reporting totals for filtered expenses.

        Args:
            program_id: Cooperative program ID.
            category_id: Optional category filter.
            status: Optional status filter.
            expense_source: Optional source filter.
            currency_id: Optional currency filter.
            request_id: Optional linked request filter.
            posted_only: If True only posted, if False only unposted, if None all.
            include_inactive: Whether to include inactive rows.
            date_from: Optional start date.
            date_to: Optional end date.
            search: Optional search term.

        Returns:
            Dictionary of aggregate counts and sums.
        """
        filters = [CooperativeExpense.program_id == program_id]

        if category_id is not None:
            filters.append(CooperativeExpense.category_id == category_id)

        if status is not None:
            filters.append(CooperativeExpense.status == status)

        if expense_source is not None:
            filters.append(CooperativeExpense.expense_source == expense_source)

        if currency_id is not None:
            filters.append(CooperativeExpense.currency_id == currency_id)

        if request_id is not None:
            filters.append(CooperativeExpense.request_id == request_id)

        if posted_only is True:
            filters.append(CooperativeExpense.posted_wallet_tx_id.is_not(None))
        elif posted_only is False:
            filters.append(CooperativeExpense.posted_wallet_tx_id.is_(None))

        if not include_inactive:
            filters.append(CooperativeExpense.is_active.is_(True))

        if date_from is not None:
            filters.append(CooperativeExpense.expense_date >= date_from)

        if date_to is not None:
            filters.append(CooperativeExpense.expense_date <= date_to)

        if search:
            pattern = f"%{search.strip()}%"
            filters.append(
                or_(
                    CooperativeExpense.vendor_name.ilike(pattern),
                    CooperativeExpense.description.ilike(pattern),
                )
            )

        base_stmt = select(
            func.count(CooperativeExpense.id),
            func.coalesce(func.sum(CooperativeExpense.amount), 0),
        ).where(*filters)

        total_count, total_amount = self.db.execute(base_stmt).one()

        posted_stmt = select(
            func.count(CooperativeExpense.id),
            func.coalesce(func.sum(CooperativeExpense.amount), 0),
        ).where(
            *filters,
            CooperativeExpense.posted_wallet_tx_id.is_not(None),
        )
        posted_count, posted_amount = self.db.execute(posted_stmt).one()

        approved_stmt = select(
            func.count(CooperativeExpense.id),
            func.coalesce(func.sum(CooperativeExpense.amount), 0),
        ).where(
            *filters,
            CooperativeExpense.status == CooperativeExpenseStatus.APPROVED,
        )
        approved_count, approved_amount = self.db.execute(approved_stmt).one()

        rejected_stmt = select(
            func.count(CooperativeExpense.id),
            func.coalesce(func.sum(CooperativeExpense.amount), 0),
        ).where(
            *filters,
            CooperativeExpense.status == CooperativeExpenseStatus.REJECTED,
        )
        rejected_count, rejected_amount = self.db.execute(rejected_stmt).one()

        return {
            "total_count": int(total_count or 0),
            "total_amount": Decimal(total_amount or 0),
            "posted_count": int(posted_count or 0),
            "posted_amount": Decimal(posted_amount or 0),
            "approved_count": int(approved_count or 0),
            "approved_amount": Decimal(approved_amount or 0),
            "rejected_count": int(rejected_count or 0),
            "rejected_amount": Decimal(rejected_amount or 0),
        }

    # =========================================================================
    # CREATE / UPDATE
    # =========================================================================

    def create(
        self,
        *,
        program_id: int,
        request_id: Optional[int],
        expense_source: CooperativeExpenseSource,
        category_id: Optional[int],
        status: CooperativeExpenseStatus = CooperativeExpenseStatus.DRAFT,
        amount: Decimal,
        currency_id: Optional[int],
        expense_date: datetime.date,
        vendor_name: Optional[str],
        description: Optional[str],
        receipt_document_url: Optional[str],
        created_by_user_id: Optional[int],
    ) -> CooperativeExpense:
        """
        Create an expense row.

        Args:
            program_id: Cooperative program ID.
            request_id: Optional linked request ID.
            expense_source: Expense source.
            category_id: Optional category ID.
            status: Initial status.
            amount: Expense amount.
            currency_id: Optional currency ID.
            expense_date: Expense date.
            vendor_name: Optional vendor name.
            description: Optional description.
            receipt_document_url: Optional receipt file reference.
            created_by_user_id: Optional creator user ID.

        Returns:
            Created expense row.
        """
        row = CooperativeExpense(
            program_id=program_id,
            request_id=request_id,
            expense_source=expense_source,
            category_id=category_id,
            status=status,
            amount=amount,
            currency_id=currency_id,
            expense_date=expense_date,
            vendor_name=vendor_name,
            description=description,
            receipt_document_url=receipt_document_url,
            created_by_user_id=created_by_user_id,
        )
        self.db.add(row)
        self.db.flush()
        self.db.refresh(row)
        return row

    def update(
        self,
        expense: CooperativeExpense,
        *,
        category_id: Optional[int] = None,
        status: Optional[CooperativeExpenseStatus] = None,
        amount: Optional[Decimal] = None,
        currency_id: Optional[int] = None,
        expense_date: Optional[datetime.date] = None,
        vendor_name: Optional[str] = None,
        description: Optional[str] = None,
        receipt_document_url: Optional[str] = None,
        posted_wallet_tx_id: Optional[int] = None,
        posted_by_user_id: Optional[int] = None,
        posted_at: Optional[datetime.datetime] = None,
        is_active: Optional[bool] = None,
    ) -> CooperativeExpense:
        """
        Update mutable expense fields.

        Notes
        -----
        - This method updates only explicitly supplied fields.
        - `posted_wallet_tx_id`, `posted_by_user_id`, and `posted_at` are used
          when the expense is posted into the wallet.
        - `is_active=False` sets `date_deleted`, `is_active=True` clears it.

        Args:
            expense: Existing expense row.
            category_id: Optional new category.
            status: Optional new status.
            amount: Optional new amount.
            currency_id: Optional new currency.
            expense_date: Optional new date.
            vendor_name: Optional new vendor.
            description: Optional new description.
            receipt_document_url: Optional new receipt reference.
            posted_wallet_tx_id: Optional wallet transaction reference.
            posted_by_user_id: Optional posting user.
            posted_at: Optional posting timestamp.
            is_active: Optional active flag.

        Returns:
            Updated expense row.
        """
        if category_id is not None:
            expense.category_id = category_id

        if status is not None:
            expense.status = status

        if amount is not None:
            expense.amount = amount

        if currency_id is not None:
            expense.currency_id = currency_id

        if expense_date is not None:
            expense.expense_date = expense_date

        if vendor_name is not None:
            expense.vendor_name = vendor_name

        if description is not None:
            expense.description = description

        if receipt_document_url is not None:
            expense.receipt_document_url = receipt_document_url

        if posted_wallet_tx_id is not None:
            expense.posted_wallet_tx_id = posted_wallet_tx_id

        if posted_by_user_id is not None:
            expense.posted_by_user_id = posted_by_user_id

        if posted_at is not None:
            expense.posted_at = posted_at

        if is_active is not None:
            expense.is_active = is_active
            if is_active is False:
                expense.date_deleted = self._utcnow()
            else:
                expense.date_deleted = None

        self.db.flush()
        self.db.refresh(expense)
        return expense

    def attach_receipt(
        self,
        expense: CooperativeExpense,
        *,
        receipt_document_url: str,
    ) -> CooperativeExpense:
        """
        Attach or replace the receipt reference for an expense.

        Args:
            expense: Existing expense row.
            receipt_document_url: Stored receipt file reference.

        Returns:
            Updated expense row.
        """
        expense.receipt_document_url = receipt_document_url
        self.db.flush()
        self.db.refresh(expense)
        return expense

    # =========================================================================
    # LIFECYCLE / STATUS HELPERS
    # =========================================================================

    def mark_submitted(
        self,
        expense: CooperativeExpense,
    ) -> CooperativeExpense:
        """
        Mark an expense as submitted.

        Args:
            expense: Existing expense row.

        Returns:
            Updated expense row.
        """
        expense.status = CooperativeExpenseStatus.SUBMITTED
        self.db.flush()
        self.db.refresh(expense)
        return expense

    def mark_pending_approval(
        self,
        expense: CooperativeExpense,
    ) -> CooperativeExpense:
        """
        Mark an expense as pending approval.

        Args:
            expense: Existing expense row.

        Returns:
            Updated expense row.
        """
        expense.status = CooperativeExpenseStatus.PENDING_APPROVAL
        self.db.flush()
        self.db.refresh(expense)
        return expense

    def approve(
        self,
        expense: CooperativeExpense,
    ) -> CooperativeExpense:
        """
        Mark an expense as approved.

        Args:
            expense: Existing expense row.

        Returns:
            Updated expense row.
        """
        expense.status = CooperativeExpenseStatus.APPROVED
        self.db.flush()
        self.db.refresh(expense)
        return expense

    def reject(
        self,
        expense: CooperativeExpense,
    ) -> CooperativeExpense:
        """
        Mark an expense as rejected.

        Args:
            expense: Existing expense row.

        Returns:
            Updated expense row.
        """
        expense.status = CooperativeExpenseStatus.REJECTED
        self.db.flush()
        self.db.refresh(expense)
        return expense

    def post(
        self,
        expense: CooperativeExpense,
        *,
        posted_wallet_tx_id: int,
        posted_by_user_id: Optional[int],
        posted_at: Optional[datetime.datetime] = None,
    ) -> CooperativeExpense:
        """
        Mark an expense as posted and link the wallet transaction.

        Args:
            expense: Existing expense row.
            posted_wallet_tx_id: Linked wallet transaction ID.
            posted_by_user_id: Optional posting user.
            posted_at: Optional posting timestamp.

        Returns:
            Updated expense row.
        """
        expense.status = CooperativeExpenseStatus.POSTED
        expense.posted_wallet_tx_id = posted_wallet_tx_id
        expense.posted_by_user_id = posted_by_user_id
        expense.posted_at = posted_at or self._utcnow()

        self.db.flush()
        self.db.refresh(expense)
        return expense

    def cancel(
        self,
        expense: CooperativeExpense,
    ) -> CooperativeExpense:
        """
        Mark an expense as cancelled.

        Args:
            expense: Existing expense row.

        Returns:
            Updated expense row.
        """
        expense.status = CooperativeExpenseStatus.CANCELLED
        self.db.flush()
        self.db.refresh(expense)
        return expense

    # =========================================================================
    # WALLET POSTING SUPPORT
    # =========================================================================

    def create_wallet_transaction(
        self,
        *,
        program_id: int,
        contributor_id: int,
        tx_type: CooperativeWalletTxType = CooperativeWalletTxType.EXPENSE_DEBIT,
        direction: str = "DEBIT",
        amount: Decimal,
        currency_id: Optional[int],
        reference_table: Optional[str],
        reference_id: Optional[int],
        narration: Optional[str],
        balance_before: Optional[Decimal] = None,
        balance_after: Optional[Decimal] = None,
        created_by_user_id: Optional[int] = None,
    ) -> CooperativeWalletTransaction:
        """
        Create a cooperative wallet transaction for an expense posting.

        Notes
        -----
        The service layer decides whether posting is appropriate and what
        contributor/program balance context should be used.

        Args:
            program_id: Cooperative program ID.
            contributor_id: Contributor affected by the wallet movement.
            tx_type: Wallet transaction type.
            direction: Transaction direction, typically DEBIT for expenses.
            amount: Transaction amount.
            currency_id: Optional currency ID.
            reference_table: Optional source table name.
            reference_id: Optional source record ID.
            narration: Optional narration.
            balance_before: Optional balance snapshot before posting.
            balance_after: Optional balance snapshot after posting.
            created_by_user_id: Optional actor user ID.

        Returns:
            Created wallet transaction row.
        """
        row = CooperativeWalletTransaction(
            program_id=program_id,
            contributor_id=contributor_id,
            tx_type=tx_type,
            direction=direction,
            amount=amount,
            currency_id=currency_id,
            reference_table=reference_table,
            reference_id=reference_id,
            narration=narration,
            balance_before=balance_before,
            balance_after=balance_after,
            created_by_user_id=created_by_user_id,
        )
        self.db.add(row)
        self.db.flush()
        self.db.refresh(row)
        return row

    # =========================================================================
    # REQUEST / WORKFLOW LINKAGE SUPPORT
    # =========================================================================

    def sync_status_from_request(
        self,
        expense: CooperativeExpense,
        *,
        request_status: Any,
    ) -> CooperativeExpense:
        """
        Synchronize expense lifecycle status from linked request status.

        This helper is intentionally conservative and only maps the most common
        workflow states. The service layer should decide when to call it.

        Mapping
        -------
        - DRAFT -> DRAFT
        - SUBMITTED -> SUBMITTED
        - PENDING_APPROVAL / PARTIALLY_APPROVED -> PENDING_APPROVAL
        - APPROVED -> APPROVED
        - REJECTED -> REJECTED
        - CANCELLED -> CANCELLED

        Args:
            expense: Existing expense row.
            request_status: CooperativeRequestStatus enum value.

        Returns:
            Updated expense row.
        """
        status_value = getattr(request_status, "value", str(request_status))

        if status_value == "DRAFT":
            expense.status = CooperativeExpenseStatus.DRAFT
        elif status_value == "SUBMITTED":
            expense.status = CooperativeExpenseStatus.SUBMITTED
        elif status_value in {"PENDING_APPROVAL", "PARTIALLY_APPROVED"}:
            expense.status = CooperativeExpenseStatus.PENDING_APPROVAL
        elif status_value == "APPROVED":
            expense.status = CooperativeExpenseStatus.APPROVED
        elif status_value == "REJECTED":
            expense.status = CooperativeExpenseStatus.REJECTED
        elif status_value == "CANCELLED":
            expense.status = CooperativeExpenseStatus.CANCELLED

        self.db.flush()
        self.db.refresh(expense)
        return expense

    # =========================================================================
    # AUDIT SUPPORT
    # =========================================================================

    def create_audit_log(
        self,
        *,
        user_id: Optional[int],
        action: ActionEnum,
        model: str,
        model_id: int,
        changes: Optional[str],
    ) -> AuditLog:
        """
        Create an audit log record.

        Args:
            user_id: Optional actor user ID.
            action: Audit action enum.
            model: Model label.
            model_id: Source record primary key.
            changes: Optional serialized payload.

        Returns:
            Created audit log row.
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

    # =========================================================================
    # SESSION / TRANSACTION HELPERS
    # =========================================================================

    def flush(self) -> None:
        """
        Flush current session changes.
        """
        self.db.flush()

    def refresh(self, instance: Any) -> None:
        """
        Refresh an ORM instance.

        Args:
            instance: ORM row to refresh.
        """
        self.db.refresh(instance)

    def commit(self) -> None:
        """
        Commit the current transaction.
        """
        self.db.commit()

    def rollback(self) -> None:
        """
        Roll back the current transaction.
        """
        self.db.rollback()

