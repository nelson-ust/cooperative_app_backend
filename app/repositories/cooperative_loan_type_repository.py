from __future__ import annotations

"""
repositories/cooperative_loan_type_repository.py

Repository layer for the Cooperative Loan Type module.

Purpose
-------
This repository handles persistence and validation logic for the
`CooperativeLoanType` model.

Responsibilities
----------------
- create loan types
- update loan types
- get a loan type by id
- list loan types
- validate program-level uniqueness for code and name
- validate tenure and amount rules
- provide loan-type configuration data used during loan creation

Design note
-----------
The database model already enforces:
- unique (program_id, code)
- unique (program_id, name)
- tenure check constraint

This repository repeats those checks at the application layer so users receive
clear business-friendly errors before a database integrity error is raised.
"""

from decimal import Decimal
from typing import List, Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.all_models import CooperativeLoanType, CooperativeProgram


class CooperativeLoanTypeRepository:
    """
    Persistence and validation repository for cooperative loan types.
    """

    def __init__(self, db: Session):
        """
        Initialize the repository with the active SQLAlchemy session.
        """
        self.db = db

    # =========================================================================
    # Internal validation helpers
    # =========================================================================

    def _get_program(self, program_id: int) -> CooperativeProgram:
        """
        Resolve the owning cooperative program.

        Raises
        ------
        HTTP 404 if the program does not exist.
        """
        program = (
            self.db.query(CooperativeProgram)
            .filter(CooperativeProgram.id == program_id)
            .first()
        )
        if not program:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Cooperative program not found.",
            )
        return program

    def _get_loan_type_or_404(self, loan_type_id: int) -> CooperativeLoanType:
        """
        Resolve a loan type by id.

        Raises
        ------
        HTTP 404 if the loan type does not exist.
        """
        loan_type = (
            self.db.query(CooperativeLoanType)
            .filter(CooperativeLoanType.id == loan_type_id)
            .first()
        )
        if not loan_type:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Cooperative loan type not found.",
            )
        return loan_type

    def _validate_program_scoped_uniqueness(
        self,
        *,
        program_id: int,
        code: Optional[str] = None,
        name: Optional[str] = None,
        exclude_loan_type_id: Optional[int] = None,
    ) -> None:
        """
        Validate program-level uniqueness for loan type code and name.

        Why this helper exists
        ----------------------
        The model defines uniqueness per program for both:
        - code
        - name

        This method performs a pre-save validation to provide clearer error
        messages than a raw database integrity exception.
        """
        if code is not None:
            code_query = self.db.query(CooperativeLoanType).filter(
                CooperativeLoanType.program_id == program_id,
                CooperativeLoanType.code == code,
            )
            if exclude_loan_type_id is not None:
                code_query = code_query.filter(CooperativeLoanType.id != exclude_loan_type_id)

            if code_query.first():
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"A loan type with code '{code}' already exists in this program.",
                )

        if name is not None:
            name_query = self.db.query(CooperativeLoanType).filter(
                CooperativeLoanType.program_id == program_id,
                CooperativeLoanType.name == name,
            )
            if exclude_loan_type_id is not None:
                name_query = name_query.filter(CooperativeLoanType.id != exclude_loan_type_id)

            if name_query.first():
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"A loan type with name '{name}' already exists in this program.",
                )

    def _validate_business_rules(
        self,
        *,
        max_tenure_months: int,
        max_amount: Optional[Decimal],
    ) -> None:
        """
        Validate loan-type business rules beyond the database constraints.

        Rules validated
        ---------------
        - max_tenure_months must be between 1 and 12
        - max_amount, when supplied, must be greater than zero

        Note
        ----
        Some of these are also validated in the schema and model. Re-validating
        them here keeps repository behavior safe even if this class is called
        outside normal API schema flows.
        """
        if not (1 <= max_tenure_months <= 12):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="max_tenure_months must be between 1 and 12.",
            )

        if max_amount is not None and max_amount <= 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="max_amount must be greater than zero when provided.",
            )

    # =========================================================================
    # CRUD operations
    # =========================================================================

    def create_loan_type(self, payload) -> CooperativeLoanType:
        """
        Create a cooperative loan type.

        Flow
        ----
        1. validate owning program exists
        2. validate program-scoped uniqueness for code and name
        3. validate business rules
        4. persist the record
        """
        self._get_program(payload.program_id)

        self._validate_program_scoped_uniqueness(
            program_id=payload.program_id,
            code=payload.code,
            name=payload.name,
        )

        self._validate_business_rules(
            max_tenure_months=payload.max_tenure_months,
            max_amount=payload.max_amount,
        )

        loan_type = CooperativeLoanType(
            program_id=payload.program_id,
            code=payload.code,
            name=payload.name,
            category=payload.category,
            description=payload.description,
            interest_rate_member=payload.interest_rate_member,
            interest_rate_non_member=payload.interest_rate_non_member,
            processing_fee_amount=payload.processing_fee_amount,
            processing_fee_percent=payload.processing_fee_percent,
            max_tenure_months=payload.max_tenure_months,
            max_amount=payload.max_amount,
            requires_vendor_details=payload.requires_vendor_details,
        )

        self.db.add(loan_type)
        self.db.flush()
        self.db.refresh(loan_type)
        return loan_type

    def update_loan_type(self, loan_type_id: int, payload) -> CooperativeLoanType:
        """
        Update an existing cooperative loan type.

        Update behavior
        ---------------
        This method supports partial updates. Only fields provided in the input
        payload are changed.
        """
        loan_type = self._get_loan_type_or_404(loan_type_id)

        new_code = payload.code if payload.code is not None else loan_type.code
        new_name = payload.name if payload.name is not None else loan_type.name
        new_max_tenure = (
            payload.max_tenure_months
            if payload.max_tenure_months is not None
            else loan_type.max_tenure_months
        )
        new_max_amount = payload.max_amount if payload.max_amount is not None else loan_type.max_amount

        self._validate_program_scoped_uniqueness(
            program_id=loan_type.program_id,
            code=new_code,
            name=new_name,
            exclude_loan_type_id=loan_type.id,
        )

        self._validate_business_rules(
            max_tenure_months=new_max_tenure,
            max_amount=new_max_amount,
        )

        # Apply only the fields supplied by the caller.
        if payload.code is not None:
            loan_type.code = payload.code
        if payload.name is not None:
            loan_type.name = payload.name
        if payload.category is not None:
            loan_type.category = payload.category
        if payload.description is not None:
            loan_type.description = payload.description

        if payload.interest_rate_member is not None:
            loan_type.interest_rate_member = payload.interest_rate_member
        if payload.interest_rate_non_member is not None:
            loan_type.interest_rate_non_member = payload.interest_rate_non_member

        if payload.processing_fee_amount is not None:
            loan_type.processing_fee_amount = payload.processing_fee_amount
        if payload.processing_fee_percent is not None:
            loan_type.processing_fee_percent = payload.processing_fee_percent

        if payload.max_tenure_months is not None:
            loan_type.max_tenure_months = payload.max_tenure_months
        if payload.max_amount is not None:
            loan_type.max_amount = payload.max_amount

        if payload.requires_vendor_details is not None:
            loan_type.requires_vendor_details = payload.requires_vendor_details

        self.db.flush()
        self.db.refresh(loan_type)
        return loan_type

    def get_loan_type(self, loan_type_id: int) -> CooperativeLoanType:
        """
        Get a single loan type by id.
        """
        return self._get_loan_type_or_404(loan_type_id)

    def list_loan_types(
        self,
        *,
        program_id: Optional[int] = None,
        include_inactive: bool = False,
        skip: int = 0,
        limit: int = 100,
    ) -> List[CooperativeLoanType]:
        """
        List cooperative loan types with optional filters.

        Parameters
        ----------
        program_id:
            Optional filter to restrict results to a specific program.
        include_inactive:
            Whether inactive loan types should be included.
        skip:
            Pagination offset.
        limit:
            Pagination size.
        """
        query = self.db.query(CooperativeLoanType)

        if program_id is not None:
            query = query.filter(CooperativeLoanType.program_id == program_id)

        if not include_inactive:
            query = query.filter(CooperativeLoanType.is_active.is_(True))

        return (
            query.order_by(CooperativeLoanType.name.asc())
            .offset(skip)
            .limit(limit)
            .all()
        )

    def get_loan_type_config(self, loan_type_id: int) -> CooperativeLoanType:
        """
        Retrieve the focused configuration of a loan type for loan-creation use.

        Why this helper exists
        ----------------------
        Loan creation and computation often only need the configuration aspects
        of a loan type. Returning the same ORM object is sufficient here, while
        the route can expose it through a specialized response schema.
        """
        return self._get_loan_type_or_404(loan_type_id)