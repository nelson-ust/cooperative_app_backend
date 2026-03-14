#repositories/cooperative_expense_category_repository.py
from __future__ import annotations

"""
repositories/cooperative_expense_category_repository.py

Persistence repository for the Cooperative Expense Category Module.

Purpose
-------
This repository centralizes all database-facing operations required for
cooperative expense category management.

Covered model
-------------
- CooperativeExpenseCategory

Covered capabilities
--------------------
- create expense category
- read expense category by ID
- update expense category
- soft delete / deactivate expense category
- list expense categories by program
- uniqueness support queries by program
- lightweight category listing for expense creation

Repository boundary
-------------------
This repository only handles persistence and ORM retrieval/update behavior.
Business validation such as uniqueness rules and HTTP semantics are handled
in the service layer.
"""

import datetime
from typing import Any, List, Optional, Tuple

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.all_models import (
    ActionEnum,
    AuditLog,
    CooperativeExpenseCategory,
)


class CooperativeExpenseCategoryRepository:
    """
    Repository for cooperative expense category persistence.

    Why this repository exists
    --------------------------
    The expense category module is intentionally simple, but it still benefits
    from a dedicated persistence layer so that:
    - the service layer can focus on validation and orchestration
    - database query logic remains centralized
    - uniqueness helper lookups can be reused consistently
    - route handlers stay thin and transport-focused

    Transaction model
    -----------------
    This repository generally:
    - adds/updates/deletes ORM rows
    - flushes and refreshes affected instances
    - does not commit automatically except when the service explicitly chooses
      to call `commit()`

    The service layer should own the transaction boundary.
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
        category_id: int,
    ) -> Optional[CooperativeExpenseCategory]:
        """
        Fetch an expense category by ID.

        Args:
            category_id: Category primary key.

        Returns:
            Category row or None.
        """
        stmt = select(CooperativeExpenseCategory).where(
            CooperativeExpenseCategory.id == category_id
        )
        return self.db.execute(stmt).scalar_one_or_none()

    def get_by_code(
        self,
        *,
        program_id: int,
        code: str,
    ) -> Optional[CooperativeExpenseCategory]:
        """
        Fetch a category by program and exact code.

        Notes
        -----
        Category codes are normalized to uppercase by callers before persistence,
        but this method also normalizes the incoming lookup value to ensure
        consistent behavior.

        Args:
            program_id: Cooperative program ID.
            code: Category code.

        Returns:
            Category row or None.
        """
        normalized_code = code.strip().upper()

        stmt = select(CooperativeExpenseCategory).where(
            CooperativeExpenseCategory.program_id == program_id,
            CooperativeExpenseCategory.code == normalized_code,
        )
        return self.db.execute(stmt).scalar_one_or_none()

    def get_by_name(
        self,
        *,
        program_id: int,
        name: str,
    ) -> Optional[CooperativeExpenseCategory]:
        """
        Fetch a category by program and case-insensitive name.

        Args:
            program_id: Cooperative program ID.
            name: Category name.

        Returns:
            Category row or None.
        """
        normalized_name = name.strip().lower()

        stmt = select(CooperativeExpenseCategory).where(
            CooperativeExpenseCategory.program_id == program_id,
            func.lower(CooperativeExpenseCategory.name) == normalized_name,
        )
        return self.db.execute(stmt).scalar_one_or_none()

    # =========================================================================
    # LISTING
    # =========================================================================

    def list_categories(
        self,
        *,
        program_id: int,
        include_inactive: bool = False,
        search: Optional[str] = None,
        skip: int = 0,
        limit: int = 100,
    ) -> Tuple[int, List[CooperativeExpenseCategory]]:
        """
        List expense categories by program.

        Supported filters
        -----------------
        - program_id
        - include_inactive
        - optional free-text search across code, name, description

        Args:
            program_id: Cooperative program ID.
            include_inactive: Whether to include inactive categories.
            search: Optional search term.
            skip: Pagination offset.
            limit: Pagination limit.

        Returns:
            Tuple of (total_count, rows).
        """
        filters = [CooperativeExpenseCategory.program_id == program_id]

        # By default only active rows are returned, which is what most
        # application screens need.
        if not include_inactive:
            filters.append(CooperativeExpenseCategory.is_active.is_(True))

        if search:
            pattern = f"%{search.strip()}%"
            filters.append(
                or_(
                    CooperativeExpenseCategory.code.ilike(pattern),
                    CooperativeExpenseCategory.name.ilike(pattern),
                    CooperativeExpenseCategory.description.ilike(pattern),
                )
            )

        count_stmt = select(func.count(CooperativeExpenseCategory.id)).where(*filters)
        total = self.db.execute(count_stmt).scalar_one()

        stmt = (
            select(CooperativeExpenseCategory)
            .where(*filters)
            .order_by(
                CooperativeExpenseCategory.name.asc(),
                CooperativeExpenseCategory.id.asc(),
            )
            .offset(skip)
            .limit(limit)
        )

        rows = list(self.db.execute(stmt).scalars().all())
        return total, rows

    def list_active_category_options(
        self,
        *,
        program_id: int,
    ) -> List[CooperativeExpenseCategory]:
        """
        List active categories for expense creation dropdowns.

        This is a lightweight convenience query for frontend forms where only
        currently active categories should be selectable.

        Args:
            program_id: Cooperative program ID.

        Returns:
            Active category rows ordered by name.
        """
        stmt = (
            select(CooperativeExpenseCategory)
            .where(
                CooperativeExpenseCategory.program_id == program_id,
                CooperativeExpenseCategory.is_active.is_(True),
            )
            .order_by(
                CooperativeExpenseCategory.name.asc(),
                CooperativeExpenseCategory.id.asc(),
            )
        )
        return list(self.db.execute(stmt).scalars().all())

    # =========================================================================
    # CREATE / UPDATE / DELETE
    # =========================================================================

    def create(
        self,
        *,
        program_id: int,
        code: str,
        name: str,
        description: Optional[str],
    ) -> CooperativeExpenseCategory:
        """
        Create an expense category row.

        Args:
            program_id: Cooperative program ID.
            code: Category code.
            name: Category name.
            description: Optional category description.

        Returns:
            Created category row.
        """
        row = CooperativeExpenseCategory(
            program_id=program_id,
            code=code.strip().upper(),
            name=name.strip(),
            description=description,
        )
        self.db.add(row)

        # Flush so the database assigns the primary key immediately.
        self.db.flush()

        # Refresh to ensure ORM state is synchronized with persisted values.
        self.db.refresh(row)
        return row

    def update(
        self,
        category: CooperativeExpenseCategory,
        *,
        code: Optional[str] = None,
        name: Optional[str] = None,
        description: Optional[str] = None,
        is_active: Optional[bool] = None,
    ) -> CooperativeExpenseCategory:
        """
        Update mutable category fields.

        Update behavior
        ---------------
        - code and name are normalized
        - `description` is replaced when explicitly provided
        - `is_active=False` sets `date_deleted`
        - `is_active=True` clears `date_deleted`

        Args:
            category: Existing category row.
            code: Optional new code.
            name: Optional new name.
            description: Optional new description.
            is_active: Optional new active state.

        Returns:
            Updated category row.
        """
        if code is not None:
            category.code = code.strip().upper()

        if name is not None:
            category.name = name.strip()

        if description is not None:
            category.description = description

        if is_active is not None:
            category.is_active = is_active

            # Maintain the soft-delete timestamp consistently with the active flag.
            if is_active is False:
                category.date_deleted = self._utcnow()
            else:
                category.date_deleted = None

        self.db.flush()
        self.db.refresh(category)
        return category

    def soft_delete(
        self,
        category: CooperativeExpenseCategory,
    ) -> CooperativeExpenseCategory:
        """
        Soft delete (deactivate) an expense category.

        Why soft delete
        ---------------
        Expense categories may already be referenced by historical expense rows.
        Deactivating instead of hard-deleting preserves referential integrity and
        keeps past records meaningful.

        Args:
            category: Existing category row.

        Returns:
            Updated category row.
        """
        category.is_active = False
        category.date_deleted = self._utcnow()

        self.db.flush()
        self.db.refresh(category)
        return category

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
            model: Source model label.
            model_id: Source model primary key.
            changes: Optional serialized audit payload.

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
        Flush pending ORM changes to the database.
        """
        self.db.flush()

    def refresh(self, instance: Any) -> None:
        """
        Refresh an ORM instance from the database.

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

