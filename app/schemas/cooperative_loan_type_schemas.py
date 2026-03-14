from __future__ import annotations

"""
schemas/cooperative_loan_type_schemas.py

Pydantic schemas for the Cooperative Loan Type module.

Purpose
-------
This module defines the request/response contracts for managing
`CooperativeLoanType` records.

Why loan types matter
---------------------
A loan type represents the reusable configuration template used during
cooperative loan creation and computation. It controls things such as:

- loan code and display name
- loan category
- member vs non-member interest rate
- processing fee rules
- maximum tenure
- maximum amount
- whether vendor details are required

These configurations are later consumed by the loan management module when:
- validating loan creation input
- computing interest and payable totals
- enforcing tenure and amount restrictions
- deciding whether vendor information is mandatory

Design notes
------------
The SQLAlchemy model already enforces some constraints at the database layer,
such as:
- program-level uniqueness for code and name
- max_tenure_months range checks

These schemas add early API-level validation so invalid data is rejected before
it reaches the database, resulting in clearer error messages for API consumers.
"""

from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.all_models import CooperativeLoanCategory


class CooperativeLoanTypeBase(BaseModel):
    """
    Shared base schema for cooperative loan type payloads.

    This base captures the reusable configuration fields common to create,
    update, and read operations.
    """

    code: str = Field(
        ...,
        min_length=1,
        max_length=50,
        description="Program-scoped unique loan type code.",
    )
    name: str = Field(
        ...,
        min_length=1,
        max_length=255,
        description="Program-scoped unique display name for the loan type.",
    )
    category: CooperativeLoanCategory = Field(
        ...,
        description="Business category of the loan type.",
    )
    description: Optional[str] = Field(
        default=None,
        description="Optional descriptive note for the loan type.",
    )

    interest_rate_member: Decimal = Field(
        ...,
        ge=0,
        description="Interest rate applied to member/contributor borrowers.",
    )
    interest_rate_non_member: Decimal = Field(
        ...,
        ge=0,
        description="Interest rate applied to non-member borrowers.",
    )

    processing_fee_amount: Optional[Decimal] = Field(
        default=None,
        ge=0,
        description="Optional fixed processing fee amount.",
    )
    processing_fee_percent: Optional[Decimal] = Field(
        default=None,
        ge=0,
        description="Optional percentage-based processing fee.",
    )

    max_tenure_months: int = Field(
        ...,
        ge=1,
        le=12,
        description="Maximum allowed loan tenure in months.",
    )
    max_amount: Optional[Decimal] = Field(
        default=None,
        gt=0,
        description="Optional maximum allowed loan amount.",
    )

    requires_vendor_details: bool = Field(
        default=False,
        description="Whether vendor details are required for loans of this type.",
    )

    @model_validator(mode="after")
    def validate_processing_fee_configuration(self):
        """
        Validate that the processing fee configuration is logically acceptable.

        Business rationale
        ------------------
        A loan type may define:
        - a fixed processing fee amount
        - a percentage processing fee
        - both
        - neither

        All of those are valid in this design, but values must be non-negative,
        which is already enforced at field level. This hook is still useful as a
        dedicated extension point for future rules.
        """
        return self

    @model_validator(mode="after")
    def validate_vendor_requirement_rule(self):
        """
        Validate vendor-related expectations.

        Current behavior
        ----------------
        No hard restriction is enforced solely from the category because the
        model already has an explicit boolean field `requires_vendor_details`.

        This validator exists as a future-proof place to add rules such as:
        - auto-requiring vendors for MATERIAL loans
        - disallowing vendor details for specific categories
        """
        return self


class CooperativeLoanTypeCreate(CooperativeLoanTypeBase):
    """
    Input schema for creating a cooperative loan type.

    Includes the owning cooperative program id because loan type uniqueness is
    scoped at the program level.
    """

    program_id: int = Field(
        ...,
        gt=0,
        description="Owning cooperative program id.",
    )


class CooperativeLoanTypeUpdate(BaseModel):
    """
    Input schema for updating a cooperative loan type.

    All fields are optional to support partial updates.
    """

    code: Optional[str] = Field(default=None, min_length=1, max_length=50)
    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    category: Optional[CooperativeLoanCategory] = None
    description: Optional[str] = None

    interest_rate_member: Optional[Decimal] = Field(default=None, ge=0)
    interest_rate_non_member: Optional[Decimal] = Field(default=None, ge=0)

    processing_fee_amount: Optional[Decimal] = Field(default=None, ge=0)
    processing_fee_percent: Optional[Decimal] = Field(default=None, ge=0)

    max_tenure_months: Optional[int] = Field(default=None, ge=1, le=12)
    max_amount: Optional[Decimal] = Field(default=None, gt=0)

    requires_vendor_details: Optional[bool] = None

    @model_validator(mode="after")
    def validate_optional_processing_fee_configuration(self):
        """
        Placeholder validator for partial-update business rules.

        It currently relies on field-level validation and exists as a clean
        extension point for future logic.
        """
        return self


class CooperativeLoanTypeOut(BaseModel):
    """
    Read schema for a full cooperative loan type response.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    program_id: int
    code: str
    name: str
    category: CooperativeLoanCategory
    description: Optional[str] = None

    interest_rate_member: Decimal
    interest_rate_non_member: Decimal

    processing_fee_amount: Optional[Decimal] = None
    processing_fee_percent: Optional[Decimal] = None

    max_tenure_months: int
    max_amount: Optional[Decimal] = None

    requires_vendor_details: bool

    is_active: bool
    date_created: Optional[object] = None
    date_updated: Optional[object] = None


class CooperativeLoanTypeListItemOut(BaseModel):
    """
    Lightweight list-item schema for loan type listing endpoints.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    program_id: int
    code: str
    name: str
    category: CooperativeLoanCategory
    max_tenure_months: int
    max_amount: Optional[Decimal] = None
    requires_vendor_details: bool
    is_active: bool


class CooperativeLoanTypeConfigOut(BaseModel):
    """
    Focused configuration schema for loan creation flows.

    Why this schema exists
    ----------------------
    Loan creation screens and business logic often need only the configuration
    aspects of a loan type, not every metadata field. This schema provides a
    cleaner contract for that use case.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    program_id: int
    code: str
    name: str
    category: CooperativeLoanCategory

    interest_rate_member: Decimal
    interest_rate_non_member: Decimal

    processing_fee_amount: Optional[Decimal] = None
    processing_fee_percent: Optional[Decimal] = None

    max_tenure_months: int
    max_amount: Optional[Decimal] = None
    requires_vendor_details: bool