#services/cooperative_expense_category_service.py
from __future__ import annotations

"""
services/cooperative_expense_category_service.py

Service layer for the Cooperative Expense Category Module.

Purpose
-------
This service owns the business logic for cooperative expense category
management.

Covered model
-------------
- CooperativeExpenseCategory

Covered capabilities
--------------------
- CRUD for expense categories
- uniqueness validation by program
- category listing for expense creation

Business rules
--------------
- category code must be unique within a program
- category name must be unique within a program
- create/update/delete operations are audited
- delete is implemented as deactivation (soft delete)

Service responsibilities
------------------------
This service is responsible for:
- validating incoming business data
- enforcing per-program uniqueness
- orchestrating repository calls
- creating audit log entries
- owning transaction boundaries
- shaping repository output into schema responses

This service is NOT responsible for:
- HTTP transport concerns
- authentication dependency wiring
- direct SQL/ORM query construction
"""

import json
from typing import Optional

from fastapi import HTTPException, status

from app.models.all_models import ActionEnum
from app.repositories.cooperative_expense_category_repository import (
    CooperativeExpenseCategoryRepository,
)
from app.schemas.cooperative_expense_category_schemas import (
    CooperativeExpenseCategoryActionResponse,
    CooperativeExpenseCategoryCreateIn,
    CooperativeExpenseCategoryListResponse,
    CooperativeExpenseCategoryOptionListResponse,
    CooperativeExpenseCategoryOptionRead,
    CooperativeExpenseCategoryRead,
    CooperativeExpenseCategoryUpdateIn,
)


class CooperativeExpenseCategoryService:
    """
    Application service for cooperative expense category workflows.

    Why this service exists
    -----------------------
    Although expense category management is a relatively small module, it still
    needs a dedicated service layer so that the application can:
    - keep business rules out of route handlers
    - reuse validation logic across endpoints
    - guarantee consistent uniqueness checks
    - centralize audit trail behavior
    - keep repository code focused purely on persistence
    """

    def __init__(self, repository: CooperativeExpenseCategoryRepository) -> None:
        """
        Initialize service.

        Args:
            repository: Expense category repository.
        """
        self.repository = repository

    # =========================================================================
    # INTERNAL HELPERS
    # =========================================================================

    @staticmethod
    def _serialize_for_audit(payload: dict) -> str:
        """
        Serialize payload for audit logging.

        Args:
            payload: Dictionary payload to serialize.

        Returns:
            JSON string suitable for the audit log `changes` field.
        """
        return json.dumps(payload, default=str)

    def _require_category(self, category_id: int):
        """
        Ensure an expense category exists.

        Args:
            category_id: Category ID.

        Returns:
            ORM category row.

        Raises:
            HTTPException: If category does not exist.
        """
        category = self.repository.get_by_id(category_id)
        if category is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Expense category not found.",
            )
        return category

    def _validate_uniqueness_for_create(
        self,
        *,
        program_id: int,
        code: str,
        name: str,
    ) -> None:
        """
        Enforce uniqueness of code and name within a program on create.

        Rules
        -----
        - `code` must be unique per program
        - `name` must be unique per program (case-insensitive)

        Args:
            program_id: Cooperative program ID.
            code: Category code.
            name: Category name.

        Raises:
            HTTPException: If uniqueness rule is violated.
        """
        existing_code = self.repository.get_by_code(
            program_id=program_id,
            code=code,
        )
        if existing_code is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An expense category with this code already exists in the program.",
            )

        existing_name = self.repository.get_by_name(
            program_id=program_id,
            name=name,
        )
        if existing_name is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An expense category with this name already exists in the program.",
            )

    def _validate_uniqueness_for_update(
        self,
        *,
        category_id: int,
        program_id: int,
        code: Optional[str],
        name: Optional[str],
    ) -> None:
        """
        Enforce uniqueness of code and name within a program on update.

        Args:
            category_id: Current category ID.
            program_id: Cooperative program ID.
            code: Optional updated code.
            name: Optional updated name.

        Raises:
            HTTPException: If uniqueness rule is violated.
        """
        if code is not None:
            existing_code = self.repository.get_by_code(
                program_id=program_id,
                code=code,
            )
            if existing_code is not None and existing_code.id != category_id:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Another expense category with this code already exists in the program.",
                )

        if name is not None:
            existing_name = self.repository.get_by_name(
                program_id=program_id,
                name=name,
            )
            if existing_name is not None and existing_name.id != category_id:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Another expense category with this name already exists in the program.",
                )

    # =========================================================================
    # CREATE
    # =========================================================================

    def create_category(
        self,
        payload: CooperativeExpenseCategoryCreateIn,
        *,
        acting_user_id: Optional[int] = None,
    ) -> CooperativeExpenseCategoryActionResponse:
        """
        Create an expense category.

        Workflow
        --------
        1. Validate per-program uniqueness for code and name
        2. Create the category row
        3. Create an audit log entry
        4. Commit the transaction
        5. Return the created category as a response schema

        Args:
            payload: Create payload.
            acting_user_id: Optional authenticated user ID performing the action.

        Returns:
            Action response containing the created category.

        Raises:
            HTTPException: If validation fails or persistence errors occur.
        """
        try:
            self._validate_uniqueness_for_create(
                program_id=payload.program_id,
                code=payload.code,
                name=payload.name,
            )

            category = self.repository.create(
                program_id=payload.program_id,
                code=payload.code,
                name=payload.name,
                description=payload.description,
            )

            # Record audit trail for traceability.
            self.repository.create_audit_log(
                user_id=acting_user_id,
                action=ActionEnum.CREATE,
                model="CooperativeExpenseCategory",
                model_id=category.id,
                changes=self._serialize_for_audit(
                    {
                        "program_id": category.program_id,
                        "code": category.code,
                        "name": category.name,
                        "description": category.description,
                        "is_active": category.is_active,
                    }
                ),
            )

            self.repository.commit()

            fresh = self.repository.get_by_id(category.id)
            return CooperativeExpenseCategoryActionResponse(
                message="Expense category created successfully.",
                category=CooperativeExpenseCategoryRead.model_validate(fresh),
            )

        except HTTPException:
            self.repository.rollback()
            raise
        except Exception as exc:
            self.repository.rollback()
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to create expense category: {exc}",
            ) from exc

    # =========================================================================
    # READ
    # =========================================================================

    def get_category(
        self,
        category_id: int,
    ) -> CooperativeExpenseCategoryRead:
        """
        Fetch a single expense category by ID.

        Args:
            category_id: Category primary key.

        Returns:
            Category read response.

        Raises:
            HTTPException: If the category does not exist.
        """
        category = self._require_category(category_id)
        return CooperativeExpenseCategoryRead.model_validate(category)

    def list_categories(
        self,
        *,
        program_id: int,
        include_inactive: bool = False,
        search: Optional[str] = None,
        skip: int = 0,
        limit: int = 100,
    ) -> CooperativeExpenseCategoryListResponse:
        """
        List expense categories for a given program.

        Args:
            program_id: Cooperative program ID.
            include_inactive: Whether inactive categories should also be returned.
            search: Optional search term.
            skip: Pagination offset.
            limit: Pagination size.

        Returns:
            Paginated category list response.
        """
        total, rows = self.repository.list_categories(
            program_id=program_id,
            include_inactive=include_inactive,
            search=search,
            skip=skip,
            limit=limit,
        )

        return CooperativeExpenseCategoryListResponse(
            total=total,
            items=[CooperativeExpenseCategoryRead.model_validate(row) for row in rows],
        )

    def list_category_options(
        self,
        *,
        program_id: int,
    ) -> CooperativeExpenseCategoryOptionListResponse:
        """
        Return lightweight active category options for expense creation screens.

        This endpoint/service method is intended for dropdowns and select inputs
        on expense creation forms where only active categories should be shown.

        Args:
            program_id: Cooperative program ID.

        Returns:
            Lightweight option list response.
        """
        rows = self.repository.list_active_category_options(program_id=program_id)

        return CooperativeExpenseCategoryOptionListResponse(
            total=len(rows),
            items=[
                CooperativeExpenseCategoryOptionRead.model_validate(row)
                for row in rows
            ],
        )

    # =========================================================================
    # UPDATE
    # =========================================================================

    def update_category(
        self,
        category_id: int,
        payload: CooperativeExpenseCategoryUpdateIn,
        *,
        acting_user_id: Optional[int] = None,
    ) -> CooperativeExpenseCategoryActionResponse:
        """
        Update an expense category.

        Workflow
        --------
        1. Ensure category exists
        2. Validate per-program uniqueness for changed code/name
        3. Update row
        4. Write audit log
        5. Commit transaction
        6. Return updated category

        Args:
            category_id: Category ID.
            payload: Update payload.
            acting_user_id: Optional authenticated user ID performing the action.

        Returns:
            Action response with the updated category.

        Raises:
            HTTPException: If validation fails or persistence errors occur.
        """
        try:
            category = self._require_category(category_id)

            self._validate_uniqueness_for_update(
                category_id=category.id,
                program_id=category.program_id,
                code=payload.code,
                name=payload.name,
            )

            updated = self.repository.update(
                category,
                code=payload.code,
                name=payload.name,
                description=payload.description,
                is_active=payload.is_active,
            )

            self.repository.create_audit_log(
                user_id=acting_user_id,
                action=ActionEnum.UPDATE,
                model="CooperativeExpenseCategory",
                model_id=updated.id,
                changes=self._serialize_for_audit(
                    {
                        "code": updated.code,
                        "name": updated.name,
                        "description": updated.description,
                        "is_active": updated.is_active,
                    }
                ),
            )

            self.repository.commit()

            fresh = self.repository.get_by_id(updated.id)
            return CooperativeExpenseCategoryActionResponse(
                message="Expense category updated successfully.",
                category=CooperativeExpenseCategoryRead.model_validate(fresh),
            )

        except HTTPException:
            self.repository.rollback()
            raise
        except Exception as exc:
            self.repository.rollback()
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to update expense category: {exc}",
            ) from exc

    # =========================================================================
    # DELETE / DEACTIVATE
    # =========================================================================

    def delete_category(
        self,
        category_id: int,
        *,
        acting_user_id: Optional[int] = None,
    ) -> CooperativeExpenseCategoryActionResponse:
        """
        Soft delete (deactivate) an expense category.

        Why deactivate instead of hard delete
        -------------------------------------
        Expense categories may already be referenced by historical expense rows.
        Deactivation preserves referential integrity and keeps reporting data
        consistent.

        Workflow
        --------
        1. Ensure category exists
        2. Soft delete/deactivate category
        3. Write audit log
        4. Commit transaction
        5. Return updated category state

        Args:
            category_id: Category ID.
            acting_user_id: Optional authenticated user ID performing the action.

        Returns:
            Action response with the deactivated category.

        Raises:
            HTTPException: If the category does not exist or persistence fails.
        """
        try:
            category = self._require_category(category_id)

            deleted = self.repository.soft_delete(category)

            self.repository.create_audit_log(
                user_id=acting_user_id,
                action=ActionEnum.DELETE,
                model="CooperativeExpenseCategory",
                model_id=deleted.id,
                changes=self._serialize_for_audit(
                    {
                        "code": deleted.code,
                        "name": deleted.name,
                        "description": deleted.description,
                        "is_active": deleted.is_active,
                        "date_deleted": deleted.date_deleted,
                    }
                ),
            )

            self.repository.commit()

            fresh = self.repository.get_by_id(deleted.id)
            return CooperativeExpenseCategoryActionResponse(
                message="Expense category deactivated successfully.",
                category=CooperativeExpenseCategoryRead.model_validate(fresh),
            )

        except HTTPException:
            self.repository.rollback()
            raise
        except Exception as exc:
            self.repository.rollback()
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to deactivate expense category: {exc}",
            ) from exc

