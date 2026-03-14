#services/cooperative_expense_service.py
from __future__ import annotations

"""
services/cooperative_expense_service.py

Service layer for the Cooperative Expense Management Module.

Purpose
-------
This service owns the business logic for cooperative expense workflows.

Covered model
-------------
- CooperativeExpense

Supporting related models
-------------------------
- CooperativeRequest
- CooperativeRequestWorkflow
- CooperativeWalletTransaction

Covered capabilities
--------------------
- expense creation
- receipt upload persistence orchestration
- request/workflow linkage
- approval and rejection handling
- posting into wallet where appropriate
- tracking posted_wallet_tx_id
- expense lifecycle transitions
- finance reporting support

Design principles
-----------------
- Repository handles persistence only.
- Service handles:
  - validation
  - orchestration
  - lifecycle transitions
  - request/workflow status synchronization
  - posting eligibility decisions
  - reporting response shaping
  - transaction boundaries
  - audit logging coordination

Important notes
---------------
- This service does not upload files to S3 directly.
- This service does not expose HTTP transport concerns.
- Authorization checks can be strengthened in the route layer and/or here later.
"""

import json
from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional

from fastapi import HTTPException, status

from app.models.all_models import (
    ActionEnum,
    CooperativeExpenseSource,
    CooperativeExpenseStatus,
    CooperativeRequestStatus,
    CooperativeWalletTxType,
)
from app.repositories.cooperative_expense_repository import CooperativeExpenseRepository
from app.schemas.cooperative_expense_schemas import (
    CooperativeExpenseActionResponse,
    CooperativeExpenseApproveIn,
    CooperativeExpenseCreateIn,
    CooperativeExpenseDetailResponse,
    CooperativeExpenseLifecycleEntryRead,
    CooperativeExpenseListResponse,
    CooperativeExpensePostIn,
    CooperativeExpenseRead,
    CooperativeExpenseReceiptAttachIn,
    CooperativeExpenseRejectIn,
    CooperativeExpenseReportFilterIn,
    CooperativeExpenseReportResponse,
    CooperativeExpenseReportTotalsRead,
    CooperativeExpenseStatusTransitionIn,
    CooperativeExpenseSummaryRead,
    CooperativeExpenseSummaryListResponse,
    CooperativeExpenseUpdateIn,
)


class CooperativeExpenseService:
    """
    Application service for cooperative expense workflows.
    """

    def __init__(self, repository: CooperativeExpenseRepository) -> None:
        """
        Initialize the service.

        Args:
            repository: Expense repository bound to the active DB session.
        """
        self.repository = repository

    # =========================================================================
    # INTERNAL HELPERS
    # =========================================================================

    @staticmethod
    def _utcnow() -> datetime:
        """
        Return current UTC timestamp.
        """
        return datetime.utcnow()

    @staticmethod
    def _serialize_for_audit(payload: Dict[str, Any]) -> str:
        """
        Serialize audit payload as JSON.

        Args:
            payload: Dictionary payload.

        Returns:
            Serialized JSON string.
        """
        return json.dumps(payload, default=str)

    @staticmethod
    def _clean(value: Optional[str]) -> Optional[str]:
        """
        Normalize an optional string.

        Args:
            value: Optional input string.

        Returns:
            Stripped string or None.
        """
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    def _require_expense(self, expense_id: int):
        """
        Ensure an expense exists.

        Args:
            expense_id: Expense ID.

        Returns:
            Expense ORM row.

        Raises:
            HTTPException: If expense is not found.
        """
        expense = self.repository.get_by_id(expense_id, with_related=True)
        if expense is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Expense not found.",
            )
        return expense

    def _require_category_if_supplied(self, category_id: Optional[int]) -> None:
        """
        Ensure supplied expense category exists.

        Args:
            category_id: Optional category ID.

        Raises:
            HTTPException: If supplied category does not exist.
        """
        if category_id is None:
            return

        category = self.repository.get_category_by_id(category_id)
        if category is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Expense category not found.",
            )

    def _require_request_if_supplied(self, request_id: Optional[int]):
        """
        Ensure supplied request exists.

        Args:
            request_id: Optional linked request ID.

        Returns:
            Request ORM row or None.

        Raises:
            HTTPException: If request ID is supplied but not found.
        """
        if request_id is None:
            return None

        request = self.repository.get_request_by_id(request_id, with_workflow=True)
        if request is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Linked request not found.",
            )
        return request

    def _validate_program_consistency(
        self,
        *,
        expense_program_id: int,
        request_program_id: Optional[int],
    ) -> None:
        """
        Ensure program consistency between expense and linked request.

        Args:
            expense_program_id: Expense program ID.
            request_program_id: Linked request program ID.

        Raises:
            HTTPException: If program IDs do not match.
        """
        if request_program_id is None:
            return

        if expense_program_id != request_program_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Linked request does not belong to the supplied program.",
            )

    def _validate_editable(self, expense) -> None:
        """
        Ensure an expense is still editable.

        Editable states
        ---------------
        - DRAFT
        - SUBMITTED
        - PENDING_APPROVAL
        - APPROVED

        Not editable once posted/cancelled in this implementation.

        Args:
            expense: Expense ORM row.

        Raises:
            HTTPException: If expense cannot be edited.
        """
        allowed = {
            CooperativeExpenseStatus.DRAFT,
            CooperativeExpenseStatus.SUBMITTED,
            CooperativeExpenseStatus.PENDING_APPROVAL,
            CooperativeExpenseStatus.APPROVED,
        }
        if expense.status not in allowed:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Expense in status {expense.status.value} cannot be updated.",
            )

    def _validate_approvable(self, expense) -> None:
        """
        Ensure an expense can be approved.

        Args:
            expense: Expense ORM row.

        Raises:
            HTTPException: If expense is not in an approvable state.
        """
        allowed = {
            CooperativeExpenseStatus.SUBMITTED,
            CooperativeExpenseStatus.PENDING_APPROVAL,
        }
        if expense.status not in allowed:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Expense in status {expense.status.value} cannot be approved.",
            )

    def _validate_rejectable(self, expense) -> None:
        """
        Ensure an expense can be rejected.

        Args:
            expense: Expense ORM row.

        Raises:
            HTTPException: If expense is not in a rejectable state.
        """
        allowed = {
            CooperativeExpenseStatus.SUBMITTED,
            CooperativeExpenseStatus.PENDING_APPROVAL,
            CooperativeExpenseStatus.APPROVED,
        }
        if expense.status not in allowed:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Expense in status {expense.status.value} cannot be rejected.",
            )

    def _validate_postable(self, expense) -> None:
        """
        Ensure an expense can be posted.

        Posting rules
        -------------
        - expense must already be APPROVED
        - expense must not already have posted_wallet_tx_id
        - amount must be positive

        Args:
            expense: Expense ORM row.

        Raises:
            HTTPException: If expense is not postable.
        """
        if expense.status != CooperativeExpenseStatus.APPROVED:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Only approved expenses can be posted.",
            )

        if expense.posted_wallet_tx_id is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Expense has already been posted.",
            )

        if expense.amount <= 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Expense amount must be greater than zero before posting.",
            )

    def _derive_initial_status(
        self,
        *,
        linked_request: Optional[Any],
    ) -> CooperativeExpenseStatus:
        """
        Derive initial expense status.

        Rules
        -----
        - If linked request exists, map from request status
        - Otherwise default to DRAFT

        Args:
            linked_request: Optional linked request row.

        Returns:
            Initial expense status.
        """
        if linked_request is None:
            return CooperativeExpenseStatus.DRAFT

        request_status = linked_request.status
        value = request_status.value if hasattr(request_status, "value") else str(request_status)

        if value == CooperativeRequestStatus.DRAFT.value:
            return CooperativeExpenseStatus.DRAFT
        if value == CooperativeRequestStatus.SUBMITTED.value:
            return CooperativeExpenseStatus.SUBMITTED
        if value in {
            CooperativeRequestStatus.PENDING_APPROVAL.value,
            CooperativeRequestStatus.PARTIALLY_APPROVED.value,
        }:
            return CooperativeExpenseStatus.PENDING_APPROVAL
        if value == CooperativeRequestStatus.APPROVED.value:
            return CooperativeExpenseStatus.APPROVED
        if value == CooperativeRequestStatus.REJECTED.value:
            return CooperativeExpenseStatus.REJECTED
        if value == CooperativeRequestStatus.CANCELLED.value:
            return CooperativeExpenseStatus.CANCELLED

        return CooperativeExpenseStatus.DRAFT

    def _build_lifecycle(self, expense) -> List[CooperativeExpenseLifecycleEntryRead]:
        """
        Build a simple lifecycle timeline for an expense.

        Current implementation derives lifecycle from known timestamps and status.
        This can later be enhanced using request/workflow action logs.

        Args:
            expense: Expense ORM row.

        Returns:
            Timeline entries.
        """
        entries: List[CooperativeExpenseLifecycleEntryRead] = []

        entries.append(
            CooperativeExpenseLifecycleEntryRead(
                event="CREATED",
                status=expense.status,
                occurred_at=expense.date_created,
                note="Expense record created.",
                actor_user_id=expense.created_by_user_id,
            )
        )

        if expense.request_id is not None:
            entries.append(
                CooperativeExpenseLifecycleEntryRead(
                    event="LINKED_TO_REQUEST",
                    status=expense.status,
                    occurred_at=expense.date_created,
                    note=f"Linked to request #{expense.request_id}.",
                    actor_user_id=expense.created_by_user_id,
                )
            )

        if expense.receipt_document_url:
            entries.append(
                CooperativeExpenseLifecycleEntryRead(
                    event="RECEIPT_ATTACHED",
                    status=expense.status,
                    occurred_at=expense.date_updated or expense.date_created,
                    note="Receipt attached to expense.",
                    actor_user_id=expense.created_by_user_id,
                )
            )

        if expense.status == CooperativeExpenseStatus.APPROVED:
            entries.append(
                CooperativeExpenseLifecycleEntryRead(
                    event="APPROVED",
                    status=expense.status,
                    occurred_at=expense.date_updated or expense.date_created,
                    note="Expense approved.",
                    actor_user_id=None,
                )
            )

        if expense.status == CooperativeExpenseStatus.REJECTED:
            entries.append(
                CooperativeExpenseLifecycleEntryRead(
                    event="REJECTED",
                    status=expense.status,
                    occurred_at=expense.date_updated or expense.date_created,
                    note="Expense rejected.",
                    actor_user_id=None,
                )
            )

        if expense.posted_wallet_tx_id is not None:
            entries.append(
                CooperativeExpenseLifecycleEntryRead(
                    event="POSTED",
                    status=CooperativeExpenseStatus.POSTED,
                    occurred_at=expense.posted_at,
                    note=f"Posted to wallet transaction #{expense.posted_wallet_tx_id}.",
                    actor_user_id=expense.posted_by_user_id,
                )
            )

        if expense.status == CooperativeExpenseStatus.CANCELLED:
            entries.append(
                CooperativeExpenseLifecycleEntryRead(
                    event="CANCELLED",
                    status=expense.status,
                    occurred_at=expense.date_updated or expense.date_created,
                    note="Expense cancelled.",
                    actor_user_id=None,
                )
            )

        return entries

    # =========================================================================
    # CREATE / READ / UPDATE
    # =========================================================================

    def create_expense(
        self,
        payload: CooperativeExpenseCreateIn,
        *,
        acting_user_id: Optional[int] = None,
    ) -> CooperativeExpenseActionResponse:
        """
        Create an expense.

        Workflow
        --------
        1. Validate optional category
        2. Validate optional linked request
        3. Ensure program consistency
        4. Derive initial status
        5. Persist expense
        6. Write audit log
        7. Commit transaction

        Args:
            payload: Expense create payload.
            acting_user_id: Optional actor user ID.

        Returns:
            Action response containing the created expense.
        """
        try:
            self._require_category_if_supplied(payload.category_id)
            linked_request = self._require_request_if_supplied(payload.request_id)

            self._validate_program_consistency(
                expense_program_id=payload.program_id,
                request_program_id=linked_request.program_id if linked_request else None,
            )

            initial_status = self._derive_initial_status(linked_request=linked_request)

            expense = self.repository.create(
                program_id=payload.program_id,
                request_id=payload.request_id,
                expense_source=payload.expense_source,
                category_id=payload.category_id,
                status=initial_status,
                amount=payload.amount,
                currency_id=payload.currency_id,
                expense_date=payload.expense_date,
                vendor_name=self._clean(payload.vendor_name),
                description=self._clean(payload.description),
                receipt_document_url=self._clean(payload.receipt_document_url),
                created_by_user_id=acting_user_id,
            )

            self.repository.create_audit_log(
                user_id=acting_user_id,
                action=ActionEnum.CREATE,
                model="CooperativeExpense",
                model_id=expense.id,
                changes=self._serialize_for_audit(
                    {
                        "program_id": expense.program_id,
                        "request_id": expense.request_id,
                        "status": expense.status.value,
                        "expense_source": expense.expense_source.value,
                        "amount": str(expense.amount),
                        "category_id": expense.category_id,
                    }
                ),
            )

            self.repository.commit()

            fresh = self.repository.get_by_id(expense.id, with_related=True)
            return CooperativeExpenseActionResponse(
                message="Expense created successfully.",
                expense=CooperativeExpenseRead.model_validate(fresh),
            )

        except HTTPException:
            self.repository.rollback()
            raise
        except Exception as exc:
            self.repository.rollback()
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to create expense: {exc}",
            ) from exc

    def get_expense(
        self,
        expense_id: int,
    ) -> CooperativeExpenseRead:
        """
        Fetch a single expense.

        Args:
            expense_id: Expense ID.

        Returns:
            Expense read schema.
        """
        expense = self._require_expense(expense_id)
        return CooperativeExpenseRead.model_validate(expense)

    def get_expense_detail(
        self,
        expense_id: int,
    ) -> CooperativeExpenseDetailResponse:
        """
        Fetch a rich expense detail response.

        Args:
            expense_id: Expense ID.

        Returns:
            Expense detail response with lifecycle.
        """
        expense = self._require_expense(expense_id)
        return CooperativeExpenseDetailResponse(
            expense=CooperativeExpenseRead.model_validate(expense),
            lifecycle=self._build_lifecycle(expense),
        )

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
        date_from: Optional[Any] = None,
        date_to: Optional[Any] = None,
        search: Optional[str] = None,
        skip: int = 0,
        limit: int = 100,
    ) -> CooperativeExpenseListResponse:
        """
        List expenses using reporting-friendly filters.

        Returns full expense read models.

        Args:
            program_id: Cooperative program ID.
            category_id: Optional category filter.
            status: Optional status filter.
            expense_source: Optional source filter.
            currency_id: Optional currency filter.
            request_id: Optional linked request filter.
            posted_only: Posting filter.
            include_inactive: Whether to include inactive rows.
            date_from: Optional start date.
            date_to: Optional end date.
            search: Optional search term.
            skip: Pagination offset.
            limit: Pagination limit.

        Returns:
            Expense list response.
        """
        total, rows = self.repository.list_expenses(
            program_id=program_id,
            category_id=category_id,
            status=status,
            expense_source=expense_source,
            currency_id=currency_id,
            request_id=request_id,
            posted_only=posted_only,
            include_inactive=include_inactive,
            date_from=date_from,
            date_to=date_to,
            search=search,
            skip=skip,
            limit=limit,
        )
        return CooperativeExpenseListResponse(
            total=total,
            items=[CooperativeExpenseRead.model_validate(row) for row in rows],
        )

    def list_expense_summaries(
        self,
        filters: CooperativeExpenseReportFilterIn,
    ) -> CooperativeExpenseSummaryListResponse:
        """
        List expenses as lightweight summary rows.

        Args:
            filters: Structured report filter schema.

        Returns:
            Summary list response.
        """
        total, rows = self.repository.list_expenses(
            program_id=filters.program_id,
            category_id=filters.category_id,
            status=filters.status,
            expense_source=filters.expense_source,
            currency_id=filters.currency_id,
            request_id=filters.request_id,
            posted_only=filters.posted_only,
            include_inactive=False,
            date_from=filters.date_from,
            date_to=filters.date_to,
            search=filters.search,
            skip=filters.skip,
            limit=filters.limit,
        )
        return CooperativeExpenseSummaryListResponse(
            total=total,
            items=[CooperativeExpenseSummaryRead.model_validate(row) for row in rows],
        )

    def update_expense(
        self,
        expense_id: int,
        payload: CooperativeExpenseUpdateIn,
        *,
        acting_user_id: Optional[int] = None,
    ) -> CooperativeExpenseActionResponse:
        """
        Update an expense.

        Rules
        -----
        - expense must still be editable
        - supplied category must exist
        - posted expenses are not editable here

        Args:
            expense_id: Expense ID.
            payload: Update payload.
            acting_user_id: Optional actor user ID.

        Returns:
            Action response with updated expense.
        """
        try:
            expense = self._require_expense(expense_id)
            self._validate_editable(expense)
            self._require_category_if_supplied(payload.category_id)

            updated = self.repository.update(
                expense,
                category_id=payload.category_id,
                amount=payload.amount,
                currency_id=payload.currency_id,
                expense_date=payload.expense_date,
                vendor_name=self._clean(payload.vendor_name),
                description=self._clean(payload.description),
                receipt_document_url=self._clean(payload.receipt_document_url),
                is_active=payload.is_active,
            )

            self.repository.create_audit_log(
                user_id=acting_user_id,
                action=ActionEnum.UPDATE,
                model="CooperativeExpense",
                model_id=updated.id,
                changes=self._serialize_for_audit(
                    {
                        "category_id": updated.category_id,
                        "amount": str(updated.amount),
                        "currency_id": updated.currency_id,
                        "status": updated.status.value,
                        "is_active": updated.is_active,
                    }
                ),
            )

            self.repository.commit()

            fresh = self.repository.get_by_id(updated.id, with_related=True)
            return CooperativeExpenseActionResponse(
                message="Expense updated successfully.",
                expense=CooperativeExpenseRead.model_validate(fresh),
            )

        except HTTPException:
            self.repository.rollback()
            raise
        except Exception as exc:
            self.repository.rollback()
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to update expense: {exc}",
            ) from exc

    def attach_receipt(
        self,
        expense_id: int,
        payload: CooperativeExpenseReceiptAttachIn,
        *,
        acting_user_id: Optional[int] = None,
    ) -> CooperativeExpenseActionResponse:
        """
        Attach or replace the receipt reference for an existing expense.

        Args:
            expense_id: Expense ID.
            payload: Receipt attachment payload.
            acting_user_id: Optional actor user ID.

        Returns:
            Action response with updated expense.
        """
        try:
            expense = self._require_expense(expense_id)
            self._validate_editable(expense)

            updated = self.repository.attach_receipt(
                expense,
                receipt_document_url=self._clean(payload.receipt_document_url) or "",
            )

            self.repository.create_audit_log(
                user_id=acting_user_id,
                action=ActionEnum.UPDATE,
                model="CooperativeExpense",
                model_id=updated.id,
                changes=self._serialize_for_audit(
                    {
                        "receipt_document_url": updated.receipt_document_url,
                    }
                ),
            )

            self.repository.commit()

            fresh = self.repository.get_by_id(updated.id, with_related=True)
            return CooperativeExpenseActionResponse(
                message="Expense receipt attached successfully.",
                expense=CooperativeExpenseRead.model_validate(fresh),
            )

        except HTTPException:
            self.repository.rollback()
            raise
        except Exception as exc:
            self.repository.rollback()
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to attach expense receipt: {exc}",
            ) from exc

    # =========================================================================
    # REQUEST / WORKFLOW LINKAGE
    # =========================================================================

    def sync_expense_from_linked_request(
        self,
        expense_id: int,
        *,
        acting_user_id: Optional[int] = None,
    ) -> CooperativeExpenseActionResponse:
        """
        Synchronize expense lifecycle status from linked request status.

        This is useful when a request/workflow module drives approval state and
        the expense should reflect it.

        Args:
            expense_id: Expense ID.
            acting_user_id: Optional actor user ID.

        Returns:
            Action response with synced expense.
        """
        try:
            expense = self._require_expense(expense_id)

            if expense.request_id is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Expense is not linked to any request.",
                )

            request = self.repository.get_request_by_id(expense.request_id, with_workflow=True)
            if request is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Linked request not found.",
                )

            synced = self.repository.sync_status_from_request(
                expense,
                request_status=request.status,
            )

            self.repository.create_audit_log(
                user_id=acting_user_id,
                action=ActionEnum.UPDATE,
                model="CooperativeExpense",
                model_id=synced.id,
                changes=self._serialize_for_audit(
                    {
                        "synced_from_request_id": request.id,
                        "request_status": request.status.value,
                        "expense_status": synced.status.value,
                    }
                ),
            )

            self.repository.commit()

            fresh = self.repository.get_by_id(synced.id, with_related=True)
            return CooperativeExpenseActionResponse(
                message="Expense synchronized from linked request successfully.",
                expense=CooperativeExpenseRead.model_validate(fresh),
            )

        except HTTPException:
            self.repository.rollback()
            raise
        except Exception as exc:
            self.repository.rollback()
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to synchronize expense from request: {exc}",
            ) from exc

    # =========================================================================
    # APPROVAL / REJECTION / LIFECYCLE TRANSITIONS
    # =========================================================================

    def approve_expense(
        self,
        expense_id: int,
        payload: Optional[CooperativeExpenseApproveIn] = None,
        *,
        acting_user_id: Optional[int] = None,
    ) -> CooperativeExpenseActionResponse:
        """
        Approve an expense.

        Effects
        -------
        - Expense status becomes APPROVED
        - No wallet posting happens here; posting is a separate lifecycle step

        Args:
            expense_id: Expense ID.
            payload: Optional approval payload.
            acting_user_id: Optional actor user ID.

        Returns:
            Action response with approved expense.
        """
        try:
            expense = self._require_expense(expense_id)
            self._validate_approvable(expense)

            approved = self.repository.approve(expense)

            self.repository.create_audit_log(
                user_id=acting_user_id,
                action=ActionEnum.APPROVE,
                model="CooperativeExpense",
                model_id=approved.id,
                changes=self._serialize_for_audit(
                    {
                        "status": approved.status.value,
                        "note": payload.note if payload else None,
                    }
                ),
            )

            self.repository.commit()

            fresh = self.repository.get_by_id(approved.id, with_related=True)
            return CooperativeExpenseActionResponse(
                message="Expense approved successfully.",
                expense=CooperativeExpenseRead.model_validate(fresh),
            )

        except HTTPException:
            self.repository.rollback()
            raise
        except Exception as exc:
            self.repository.rollback()
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to approve expense: {exc}",
            ) from exc

    def reject_expense(
        self,
        expense_id: int,
        payload: CooperativeExpenseRejectIn,
        *,
        acting_user_id: Optional[int] = None,
    ) -> CooperativeExpenseActionResponse:
        """
        Reject an expense.

        Effects
        -------
        - Expense status becomes REJECTED
        - No posting occurs
        - posted_wallet_tx_id remains unchanged (normally null)

        Args:
            expense_id: Expense ID.
            payload: Rejection payload.
            acting_user_id: Optional actor user ID.

        Returns:
            Action response with rejected expense.
        """
        try:
            expense = self._require_expense(expense_id)
            self._validate_rejectable(expense)

            rejected = self.repository.reject(expense)

            self.repository.create_audit_log(
                user_id=acting_user_id,
                action=ActionEnum.REJECT,
                model="CooperativeExpense",
                model_id=rejected.id,
                changes=self._serialize_for_audit(
                    {
                        "status": rejected.status.value,
                        "reason": payload.reason,
                    }
                ),
            )

            self.repository.commit()

            fresh = self.repository.get_by_id(rejected.id, with_related=True)
            return CooperativeExpenseActionResponse(
                message="Expense rejected successfully.",
                expense=CooperativeExpenseRead.model_validate(fresh),
            )

        except HTTPException:
            self.repository.rollback()
            raise
        except Exception as exc:
            self.repository.rollback()
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to reject expense: {exc}",
            ) from exc

    def transition_expense_status(
        self,
        expense_id: int,
        payload: CooperativeExpenseStatusTransitionIn,
        *,
        acting_user_id: Optional[int] = None,
    ) -> CooperativeExpenseActionResponse:
        """
        Perform a generic lifecycle transition.

        Intended for admin/internal tools where explicit status movement is
        needed outside the more specific approve/reject/post helpers.

        Supported direct transitions in this implementation
        -----------------------------------------------
        - DRAFT -> SUBMITTED / PENDING_APPROVAL / CANCELLED
        - SUBMITTED -> PENDING_APPROVAL / APPROVED / REJECTED / CANCELLED
        - PENDING_APPROVAL -> APPROVED / REJECTED / CANCELLED
        - APPROVED -> REJECTED / CANCELLED
        - REJECTED -> CANCELLED
        - POSTED cannot be transitioned here

        Args:
            expense_id: Expense ID.
            payload: Target status transition payload.
            acting_user_id: Optional actor user ID.

        Returns:
            Action response with updated expense.
        """
        try:
            expense = self._require_expense(expense_id)
            current_status = expense.status
            target_status = payload.to_status

            allowed_map = {
                CooperativeExpenseStatus.DRAFT: {
                    CooperativeExpenseStatus.SUBMITTED,
                    CooperativeExpenseStatus.PENDING_APPROVAL,
                    CooperativeExpenseStatus.CANCELLED,
                },
                CooperativeExpenseStatus.SUBMITTED: {
                    CooperativeExpenseStatus.PENDING_APPROVAL,
                    CooperativeExpenseStatus.APPROVED,
                    CooperativeExpenseStatus.REJECTED,
                    CooperativeExpenseStatus.CANCELLED,
                },
                CooperativeExpenseStatus.PENDING_APPROVAL: {
                    CooperativeExpenseStatus.APPROVED,
                    CooperativeExpenseStatus.REJECTED,
                    CooperativeExpenseStatus.CANCELLED,
                },
                CooperativeExpenseStatus.APPROVED: {
                    CooperativeExpenseStatus.REJECTED,
                    CooperativeExpenseStatus.CANCELLED,
                },
                CooperativeExpenseStatus.REJECTED: {
                    CooperativeExpenseStatus.CANCELLED,
                },
                CooperativeExpenseStatus.POSTED: set(),
                CooperativeExpenseStatus.CANCELLED: set(),
            }

            if target_status not in allowed_map.get(current_status, set()):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        f"Expense cannot transition from {current_status.value} "
                        f"to {target_status.value}."
                    ),
                )

            updated = self.repository.update(
                expense,
                status=target_status,
            )

            self.repository.create_audit_log(
                user_id=acting_user_id,
                action=ActionEnum.UPDATE,
                model="CooperativeExpense",
                model_id=updated.id,
                changes=self._serialize_for_audit(
                    {
                        "from_status": current_status.value,
                        "to_status": target_status.value,
                        "note": payload.note,
                    }
                ),
            )

            self.repository.commit()

            fresh = self.repository.get_by_id(updated.id, with_related=True)
            return CooperativeExpenseActionResponse(
                message="Expense status transitioned successfully.",
                expense=CooperativeExpenseRead.model_validate(fresh),
            )

        except HTTPException:
            self.repository.rollback()
            raise
        except Exception as exc:
            self.repository.rollback()
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to transition expense status: {exc}",
            ) from exc

    # =========================================================================
    # POSTING INTO WALLET
    # =========================================================================

    def post_expense_to_wallet(
        self,
        expense_id: int,
        payload: Optional[CooperativeExpensePostIn] = None,
        *,
        contributor_id: int,
        acting_user_id: Optional[int] = None,
        balance_before: Optional[Decimal] = None,
        balance_after: Optional[Decimal] = None,
    ) -> CooperativeExpenseActionResponse:
        """
        Post an approved expense into the wallet.

        Why contributor_id is required
        ------------------------------
        The wallet transaction model requires a contributor_id. Since the
        CooperativeExpense model does not directly store contributor_id,
        the caller/service integration must supply the target contributor.

        Effects
        -------
        - Create CooperativeWalletTransaction with EXPENSE_DEBIT
        - Link expense.posted_wallet_tx_id
        - Set expense.status = POSTED
        - Set expense.posted_by_user_id and expense.posted_at

        Args:
            expense_id: Expense ID.
            payload: Optional posting payload.
            contributor_id: Contributor affected by wallet movement.
            acting_user_id: Optional posting user ID.
            balance_before: Optional wallet balance snapshot before posting.
            balance_after: Optional wallet balance snapshot after posting.

        Returns:
            Action response with posted expense.
        """
        try:
            expense = self._require_expense(expense_id)
            self._validate_postable(expense)

            wallet_tx = self.repository.create_wallet_transaction(
                program_id=expense.program_id,
                contributor_id=contributor_id,
                tx_type=CooperativeWalletTxType.EXPENSE_DEBIT,
                direction="DEBIT",
                amount=expense.amount,
                currency_id=expense.currency_id,
                reference_table="cooperative_expenses",
                reference_id=expense.id,
                narration=payload.note if payload else f"Expense posting #{expense.id}",
                balance_before=balance_before,
                balance_after=balance_after,
                created_by_user_id=acting_user_id,
            )

            posted = self.repository.post(
                expense,
                posted_wallet_tx_id=wallet_tx.id,
                posted_by_user_id=acting_user_id,
                posted_at=self._utcnow(),
            )

            self.repository.create_audit_log(
                user_id=acting_user_id,
                action=ActionEnum.UPDATE,
                model="CooperativeExpense",
                model_id=posted.id,
                changes=self._serialize_for_audit(
                    {
                        "status": posted.status.value,
                        "posted_wallet_tx_id": posted.posted_wallet_tx_id,
                        "contributor_id": contributor_id,
                        "note": payload.note if payload else None,
                    }
                ),
            )

            self.repository.commit()

            fresh = self.repository.get_by_id(posted.id, with_related=True)
            return CooperativeExpenseActionResponse(
                message="Expense posted to wallet successfully.",
                expense=CooperativeExpenseRead.model_validate(fresh),
            )

        except HTTPException:
            self.repository.rollback()
            raise
        except Exception as exc:
            self.repository.rollback()
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to post expense to wallet: {exc}",
            ) from exc

    # =========================================================================
    # REPORTING
    # =========================================================================

    def get_expense_report(
        self,
        filters: CooperativeExpenseReportFilterIn,
    ) -> CooperativeExpenseReportResponse:
        """
        Build finance reporting response for expenses.

        Args:
            filters: Structured report filter payload.

        Returns:
            Finance reporting response.
        """
        totals = self.repository.get_report_totals(
            program_id=filters.program_id,
            category_id=filters.category_id,
            status=filters.status,
            expense_source=filters.expense_source,
            currency_id=filters.currency_id,
            request_id=filters.request_id,
            posted_only=filters.posted_only,
            include_inactive=False,
            date_from=filters.date_from,
            date_to=filters.date_to,
            search=filters.search,
        )

        _, rows = self.repository.list_expenses(
            program_id=filters.program_id,
            category_id=filters.category_id,
            status=filters.status,
            expense_source=filters.expense_source,
            currency_id=filters.currency_id,
            request_id=filters.request_id,
            posted_only=filters.posted_only,
            include_inactive=False,
            date_from=filters.date_from,
            date_to=filters.date_to,
            search=filters.search,
            skip=filters.skip,
            limit=filters.limit,
        )

        return CooperativeExpenseReportResponse(
            filters=filters,
            totals=CooperativeExpenseReportTotalsRead(**totals),
            items=[CooperativeExpenseSummaryRead.model_validate(row) for row in rows],
        )

    # =========================================================================
    # DEACTIVATE / CANCEL
    # =========================================================================

    def deactivate_expense(
        self,
        expense_id: int,
        *,
        acting_user_id: Optional[int] = None,
    ) -> CooperativeExpenseActionResponse:
        """
        Soft-delete/deactivate an expense.

        Notes
        -----
        - This does not change financial posting history.
        - If already posted, deactivation only affects active visibility.

        Args:
            expense_id: Expense ID.
            acting_user_id: Optional actor user ID.

        Returns:
            Action response with updated expense.
        """
        try:
            expense = self._require_expense(expense_id)

            updated = self.repository.update(
                expense,
                is_active=False,
            )

            self.repository.create_audit_log(
                user_id=acting_user_id,
                action=ActionEnum.DELETE,
                model="CooperativeExpense",
                model_id=updated.id,
                changes=self._serialize_for_audit(
                    {
                        "is_active": updated.is_active,
                        "status": updated.status.value,
                    }
                ),
            )

            self.repository.commit()

            fresh = self.repository.get_by_id(updated.id, with_related=True)
            return CooperativeExpenseActionResponse(
                message="Expense deactivated successfully.",
                expense=CooperativeExpenseRead.model_validate(fresh),
            )

        except HTTPException:
            self.repository.rollback()
            raise
        except Exception as exc:
            self.repository.rollback()
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to deactivate expense: {exc}",
            ) from exc

