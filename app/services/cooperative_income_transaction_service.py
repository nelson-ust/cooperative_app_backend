# services/cooperative_income_transaction_service.py
from __future__ import annotations

"""
services/cooperative_income_transaction_service.py

Service layer for the Cooperative Income Transaction Module.

Purpose
-------
This service orchestrates the income transaction lifecycle and enforces
business rules for:

1. recording income transactions
2. optionally verifying or rejecting income
3. linking income to contributions or loans where relevant
4. listing income transactions with filters
5. generating summary/reporting payloads

Business rules implemented here
-------------------------------
- Program must exist.
- Currency must exist when supplied.
- Linked contribution or loan must exist when supplied.
- Linked contribution / loan must belong to the same program as the income row.
- MEMBER_CONTRIBUTION requires contribution linkage.
- LOAN_PROCESSING_FEE and LOAN_INTEREST require loan linkage.
- Only finance-style reviewers or superusers may verify/reject income rows.

Authorization rule used here
----------------------------
A user is allowed to verify/reject if:
- user.is_superuser is true, or
- the user has one of these roles:
  - FINANCIAL_SECRETARY
  - TREASURER
  - PRESIDENT

You can adjust this set easily if your cooperative workflow differs.
"""

import json
from typing import Any, Optional

from fastapi import HTTPException, status

from app.models.all_models import (
    ActionEnum,
    CooperativeIncomeSourceType,
    CooperativeVerificationStatus,
)
from app.repositories.cooperative_income_transaction_repository import (
    CooperativeIncomeTransactionRepository,
)
from app.schemas.cooperative_income_transaction_schemas import (
    CooperativeIncomeTransactionActionResponse,
    CooperativeIncomeTransactionCreateIn,
    CooperativeIncomeTransactionFilter,
    CooperativeIncomeTransactionListItem,
    CooperativeIncomeTransactionListResponse,
    CooperativeIncomeTransactionRead,
    CooperativeIncomeTransactionRejectIn,
    CooperativeIncomeTransactionSummaryResponse,
    CooperativeIncomeTransactionVerifyIn,
)


class CooperativeIncomeTransactionService:
    """
    Application service for cooperative income transactions.
    """

    def __init__(self, repository: CooperativeIncomeTransactionRepository) -> None:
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

        Args:
            payload: Serializable dictionary.

        Returns:
            JSON string.
        """
        return json.dumps(payload, default=str)

    def _ensure_program_exists(self, program_id: int) -> None:
        """
        Ensure target program exists.

        Raises:
            HTTPException: If not found.
        """
        program = self.repository.get_program(program_id)
        if program is None:
            raise HTTPException(status_code=404, detail="Program not found.")

    def _ensure_currency_exists_if_supplied(self, currency_id: Optional[int]) -> None:
        """
        Ensure supplied currency exists.

        Raises:
            HTTPException: If not found.
        """
        if currency_id is None:
            return
        currency = self.repository.get_currency(currency_id)
        if currency is None:
            raise HTTPException(status_code=404, detail="Currency not found.")

    def _ensure_reviewer_allowed(self, acting_user_id: int) -> None:
        """
        Ensure current user can verify or reject income rows.

        Args:
            acting_user_id: Authenticated user ID.

        Raises:
            HTTPException: If not permitted.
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
            detail="You do not have permission to verify or reject income transactions.",
        )

    def _validate_and_resolve_links(
        self,
        *,
        payload: CooperativeIncomeTransactionCreateIn,
    ) -> None:
        """
        Validate linked contribution / loan references and their program match.

        Args:
            payload: Create payload.

        Raises:
            HTTPException: If any linked record is invalid.
        """
        if payload.contribution_id is not None:
            contribution = self.repository.get_contribution(payload.contribution_id)
            if contribution is None:
                raise HTTPException(status_code=404, detail="Linked contribution not found.")
            if contribution.program_id != payload.program_id:
                raise HTTPException(
                    status_code=400,
                    detail="Linked contribution does not belong to the supplied program.",
                )

        if payload.loan_id is not None:
            loan = self.repository.get_loan(payload.loan_id)
            if loan is None:
                raise HTTPException(status_code=404, detail="Linked loan not found.")
            if loan.program_id != payload.program_id:
                raise HTTPException(
                    status_code=400,
                    detail="Linked loan does not belong to the supplied program.",
                )

        if (
            payload.source_type == CooperativeIncomeSourceType.MEMBER_CONTRIBUTION
            and payload.contribution_id is None
        ):
            raise HTTPException(
                status_code=400,
                detail="contribution_id is required when source_type is MEMBER_CONTRIBUTION.",
            )

        if (
            payload.source_type
            in {
                CooperativeIncomeSourceType.LOAN_PROCESSING_FEE,
                CooperativeIncomeSourceType.LOAN_INTEREST,
            }
            and payload.loan_id is None
        ):
            raise HTTPException(
                status_code=400,
                detail=(
                    "loan_id is required when source_type is "
                    "LOAN_PROCESSING_FEE or LOAN_INTEREST."
                ),
            )

    @staticmethod
    def _map_list_item(row) -> CooperativeIncomeTransactionListItem:
        """
        Convert ORM row to richer list item schema.

        Args:
            row: CooperativeIncomeTransaction ORM row.

        Returns:
            List item schema.
        """
        currency = getattr(row, "currency", None)
        return CooperativeIncomeTransactionListItem(
            id=row.id,
            program_id=row.program_id,
            source_type=row.source_type,
            amount=row.amount,
            currency_id=row.currency_id,
            currency_symbol=getattr(currency, "symbol", None),
            transaction_date=row.transaction_date,
            reference=row.reference,
            description=row.description,
            verification_status=row.verification_status,
            verified_by_user_id=row.verified_by_user_id,
            verified_at=row.verified_at,
            created_by_user_id=row.created_by_user_id,
            contribution_id=row.contribution_id,
            loan_id=row.loan_id,
        )

    # =========================================================================
    # CREATE / READ / LIST
    # =========================================================================

    def create_income_transaction(
        self,
        *,
        payload: CooperativeIncomeTransactionCreateIn,
        acting_user_id: Optional[int],
    ) -> CooperativeIncomeTransactionActionResponse:
        """
        Record a new income transaction.

        Args:
            payload: Creation payload.
            acting_user_id: Authenticated user creating the record.

        Returns:
            Action response with created row.
        """
        self._ensure_program_exists(payload.program_id)
        self._ensure_currency_exists_if_supplied(payload.currency_id)
        self._validate_and_resolve_links(payload=payload)

        try:
            row = self.repository.create_income_transaction(
                program_id=payload.program_id,
                source_type=payload.source_type,
                amount=payload.amount,
                currency_id=payload.currency_id,
                transaction_date=payload.transaction_date,
                reference=payload.reference,
                description=payload.description,
                verification_status=payload.verification_status,
                created_by_user_id=acting_user_id,
                contribution_id=payload.contribution_id,
                loan_id=payload.loan_id,
            )

            self.repository.create_audit_log(
                user_id=acting_user_id,
                action=ActionEnum.CREATE,
                model="CooperativeIncomeTransaction",
                model_id=row.id,
                changes=self._to_audit_json(
                    {
                        "program_id": row.program_id,
                        "source_type": row.source_type.value,
                        "amount": row.amount,
                        "currency_id": row.currency_id,
                        "transaction_date": row.transaction_date,
                        "verification_status": (
                            row.verification_status.value if row.verification_status else None
                        ),
                        "contribution_id": row.contribution_id,
                        "loan_id": row.loan_id,
                    }
                ),
            )

            self.repository.commit()
            refreshed = self.repository.get_income_transaction_by_id(row.id)
            return CooperativeIncomeTransactionActionResponse(
                message="Income transaction recorded successfully.",
                income_transaction=CooperativeIncomeTransactionRead.model_validate(refreshed),
            )
        except HTTPException:
            self.repository.rollback()
            raise
        except Exception as exc:
            self.repository.rollback()
            raise HTTPException(
                status_code=500,
                detail=f"Failed to record income transaction: {exc}",
            ) from exc

    def get_income_transaction(
        self,
        *,
        income_transaction_id: int,
    ) -> CooperativeIncomeTransactionRead:
        """
        Fetch one income transaction.

        Args:
            income_transaction_id: Target transaction ID.

        Returns:
            Read schema.

        Raises:
            HTTPException: If not found.
        """
        row = self.repository.get_income_transaction_by_id(income_transaction_id)
        if row is None:
            raise HTTPException(status_code=404, detail="Income transaction not found.")
        return CooperativeIncomeTransactionRead.model_validate(row)

    def list_income_transactions(
        self,
        *,
        filters: CooperativeIncomeTransactionFilter,
    ) -> CooperativeIncomeTransactionListResponse:
        """
        List income transactions using filters.

        Args:
            filters: Filter object.

        Returns:
            Paginated list response.
        """
        if filters.program_id is not None:
            self._ensure_program_exists(filters.program_id)
        if filters.currency_id is not None:
            self._ensure_currency_exists_if_supplied(filters.currency_id)

        rows = self.repository.list_income_transactions(
            program_id=filters.program_id,
            currency_id=filters.currency_id,
            source_type=filters.source_type,
            verification_status=filters.verification_status,
            date_from=filters.date_from,
            date_to=filters.date_to,
            skip=filters.skip,
            limit=filters.limit,
        )
        total = self.repository.count_income_transactions(
            program_id=filters.program_id,
            currency_id=filters.currency_id,
            source_type=filters.source_type,
            verification_status=filters.verification_status,
            date_from=filters.date_from,
            date_to=filters.date_to,
        )

        return CooperativeIncomeTransactionListResponse(
            items=[self._map_list_item(row) for row in rows],
            total=total,
            skip=filters.skip,
            limit=filters.limit,
        )

    # =========================================================================
    # VERIFY / REJECT
    # =========================================================================

    def verify_income_transaction(
        self,
        *,
        income_transaction_id: int,
        payload: CooperativeIncomeTransactionVerifyIn,
        acting_user_id: int,
    ) -> CooperativeIncomeTransactionActionResponse:
        """
        Verify an income transaction.

        Args:
            income_transaction_id: Transaction ID.
            payload: Verification input.
            acting_user_id: Current reviewer.

        Returns:
            Action response.
        """
        self._ensure_reviewer_allowed(acting_user_id)

        row = self.repository.get_income_transaction_by_id(income_transaction_id)
        if row is None:
            raise HTTPException(status_code=404, detail="Income transaction not found.")

        try:
            updated = self.repository.mark_verified(
                row,
                verified_by_user_id=acting_user_id,
            )

            self.repository.create_audit_log(
                user_id=acting_user_id,
                action=ActionEnum.APPROVE,
                model="CooperativeIncomeTransaction",
                model_id=updated.id,
                changes=self._to_audit_json(
                    {
                        "verification_status": updated.verification_status.value,
                        "verified_by_user_id": updated.verified_by_user_id,
                        "verified_at": updated.verified_at,
                        "note": payload.note,
                    }
                ),
            )

            self.repository.commit()
            refreshed = self.repository.get_income_transaction_by_id(updated.id)
            return CooperativeIncomeTransactionActionResponse(
                message="Income transaction verified successfully.",
                income_transaction=CooperativeIncomeTransactionRead.model_validate(refreshed),
            )
        except Exception as exc:
            self.repository.rollback()
            raise HTTPException(
                status_code=500,
                detail=f"Failed to verify income transaction: {exc}",
            ) from exc

    def reject_income_transaction(
        self,
        *,
        income_transaction_id: int,
        payload: CooperativeIncomeTransactionRejectIn,
        acting_user_id: int,
    ) -> CooperativeIncomeTransactionActionResponse:
        """
        Reject an income transaction.

        Args:
            income_transaction_id: Transaction ID.
            payload: Rejection input.
            acting_user_id: Current reviewer.

        Returns:
            Action response.
        """
        self._ensure_reviewer_allowed(acting_user_id)

        row = self.repository.get_income_transaction_by_id(income_transaction_id)
        if row is None:
            raise HTTPException(status_code=404, detail="Income transaction not found.")

        try:
            updated = self.repository.mark_rejected(
                row,
                verified_by_user_id=acting_user_id,
            )

            self.repository.create_audit_log(
                user_id=acting_user_id,
                action=ActionEnum.REJECT,
                model="CooperativeIncomeTransaction",
                model_id=updated.id,
                changes=self._to_audit_json(
                    {
                        "verification_status": updated.verification_status.value,
                        "verified_by_user_id": updated.verified_by_user_id,
                        "verified_at": updated.verified_at,
                        "reason": payload.reason,
                    }
                ),
            )

            self.repository.commit()
            refreshed = self.repository.get_income_transaction_by_id(updated.id)
            return CooperativeIncomeTransactionActionResponse(
                message="Income transaction rejected successfully.",
                income_transaction=CooperativeIncomeTransactionRead.model_validate(refreshed),
            )
        except Exception as exc:
            self.repository.rollback()
            raise HTTPException(
                status_code=500,
                detail=f"Failed to reject income transaction: {exc}",
            ) from exc

    # =========================================================================
    # REPORTING
    # =========================================================================

    def get_income_transaction_summary(
        self,
        *,
        filters: CooperativeIncomeTransactionFilter,
    ) -> CooperativeIncomeTransactionSummaryResponse:
        """
        Return aggregate summary for income transactions.

        Args:
            filters: Filter criteria.

        Returns:
            Summary response.
        """
        if filters.program_id is not None:
            self._ensure_program_exists(filters.program_id)
        if filters.currency_id is not None:
            self._ensure_currency_exists_if_supplied(filters.currency_id)

        payload = self.repository.get_income_transaction_summary(
            program_id=filters.program_id,
            currency_id=filters.currency_id,
            source_type=filters.source_type,
            verification_status=filters.verification_status,
            date_from=filters.date_from,
            date_to=filters.date_to,
        )
        return CooperativeIncomeTransactionSummaryResponse.model_validate(payload)