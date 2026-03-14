from __future__ import annotations

"""
Schemas for cooperative contributor onboarding and lifecycle management.

This module groups the Pydantic request/response contracts required by the
cooperative contributor feature set:
- public onboarding
- contributor profile management
- classification and status updates
- KYC submission and review
- bank-account maintenance
- next-of-kin maintenance

The onboarding feature has both JSON and multipart variants. For the multipart
variant, the request body is still represented by ``CooperativeContributorOnboardingCreate``;
the route simply receives the JSON payload as a form field named
``payload_json`` and validates it with ``model_validate_json``.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.models.all_models import (
    CooperativeMemberStatus,
    CooperativeMemberType,
    CooperativeMembershipClass,
    CooperativeVerificationStatus,
)
from app.schemas.cooperative_program_schemas import CurrencyMiniRead


# ============================================================================
# SHARED NORMALIZATION HELPERS
# ============================================================================


def _strip_string(value: object) -> object:
    """
    Normalize incoming text values.

    Why this helper exists
    ----------------------
    Multipart forms often submit empty strings for optional values. Returning
    ``None`` for blank input keeps the database clean and avoids unnecessary
    validation errors for optional text fields.
    """
    if value is None:
        return None
    if not isinstance(value, str):
        return value

    cleaned = value.strip()
    return cleaned or None


# ============================================================================
# MINI READ MODELS
# ============================================================================


class CooperativeProgramMiniRead(BaseModel):
    """
    Small program projection embedded inside contributor responses.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    description: Optional[str] = None
    is_active: bool
    base_currency_id: Optional[int] = None
    base_currency: Optional[CurrencyMiniRead] = None


class RoleMiniRead(BaseModel):
    """
    Minimal role projection exposed through the linked user payload.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    description: Optional[str] = None


class UserMiniRead(BaseModel):
    """
    Compact user projection for contributor responses.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    first_name: str
    last_name: str
    other_names: Optional[str] = None
    email: EmailStr
    phone_number: Optional[str] = None
    is_verified: bool
    is_superuser: bool
    is_active: bool
    roles: List[RoleMiniRead] = Field(default_factory=list)


class BankMiniRead(BaseModel):
    """
    Minimal bank lookup object used in bank-account responses.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str


# ============================================================================
# BANK ACCOUNT / NEXT-OF-KIN INPUTS
# ============================================================================


class CooperativeContributorBankAccountBase(BaseModel):
    """
    Shared bank-account fields.

    The cooperative currently supports one primary payout account per
    contributor, which maps naturally to the one-to-one table structure.
    """

    bank_id: int = Field(..., ge=1)
    account_name: str = Field(..., min_length=1, max_length=255)
    account_number: str = Field(..., min_length=1, max_length=50)
    sort_code: Optional[str] = Field(default=None, max_length=50)
    iban: Optional[str] = Field(default=None, max_length=64)
    swift: Optional[str] = Field(default=None, max_length=64)
    is_primary: bool = True

    @field_validator(
        "account_name",
        "account_number",
        "sort_code",
        "iban",
        "swift",
        mode="before",
    )
    @classmethod
    def normalize_text(cls, value: object) -> object:
        return _strip_string(value)


class CooperativeContributorBankAccountCreate(CooperativeContributorBankAccountBase):
    """
    Payload for creating a contributor payout account.
    """


class CooperativeContributorBankAccountUpdate(BaseModel):
    """
    Partial bank-account update payload.

    This schema is also suitable for upsert routes, because every field is
    optional and the service decides whether to create or update the record.
    """

    bank_id: Optional[int] = Field(default=None, ge=1)
    account_name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    account_number: Optional[str] = Field(default=None, min_length=1, max_length=50)
    sort_code: Optional[str] = Field(default=None, max_length=50)
    iban: Optional[str] = Field(default=None, max_length=64)
    swift: Optional[str] = Field(default=None, max_length=64)
    is_primary: Optional[bool] = None

    @field_validator(
        "account_name",
        "account_number",
        "sort_code",
        "iban",
        "swift",
        mode="before",
    )
    @classmethod
    def normalize_text(cls, value: object) -> object:
        return _strip_string(value)


class CooperativeContributorBankAccountRead(BaseModel):
    """
    Read model for a contributor bank account.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    contributor_id: int
    bank_id: int
    bank: Optional[BankMiniRead] = None
    account_name: str
    account_number: str
    sort_code: Optional[str] = None
    iban: Optional[str] = None
    swift: Optional[str] = None
    is_primary: bool
    is_active: bool
    date_created: datetime
    date_updated: Optional[datetime] = None
    date_deleted: Optional[datetime] = None


class CooperativeContributorNextOfKinBase(BaseModel):
    """
    Shared next-of-kin fields.
    """

    full_name: str = Field(..., min_length=1, max_length=255)
    relationship_to_member: Optional[str] = Field(default=None, max_length=100)
    phone: Optional[str] = Field(default=None, max_length=50)
    email: Optional[EmailStr] = None
    address: Optional[str] = None

    @field_validator(
        "full_name",
        "relationship_to_member",
        "phone",
        "address",
        mode="before",
    )
    @classmethod
    def normalize_text(cls, value: object) -> object:
        return _strip_string(value)


class CooperativeContributorNextOfKinCreate(CooperativeContributorNextOfKinBase):
    """
    Payload for creating next-of-kin details.
    """


class CooperativeContributorNextOfKinUpdate(BaseModel):
    """
    Partial next-of-kin update payload.
    """

    full_name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    relationship_to_member: Optional[str] = Field(default=None, max_length=100)
    phone: Optional[str] = Field(default=None, max_length=50)
    email: Optional[EmailStr] = None
    address: Optional[str] = None

    @field_validator(
        "full_name",
        "relationship_to_member",
        "phone",
        "address",
        mode="before",
    )
    @classmethod
    def normalize_text(cls, value: object) -> object:
        return _strip_string(value)


class CooperativeContributorNextOfKinRead(BaseModel):
    """
    Read model for contributor next-of-kin details.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    contributor_id: int
    full_name: str
    relationship_to_member: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[EmailStr] = None
    address: Optional[str] = None
    is_active: bool
    date_created: datetime
    date_updated: Optional[datetime] = None
    date_deleted: Optional[datetime] = None


# ============================================================================
# ONBOARDING / PROFILE / CLASSIFICATION / KYC INPUTS
# ============================================================================


class CooperativeContributorOnboardingCreate(BaseModel):
    """
    All-in-one contributor onboarding payload.

    This payload is used by both the JSON onboarding endpoint and the multipart
    onboarding endpoint. The multipart variant sends the same JSON structure via
    a form field named ``payload_json`` while any uploaded files are sent as
    standard multipart file parts.

    Database records created atomically
    -----------------------------------
    - ``User``
    - ``UserRoleAssociation`` (contributor role)
    - ``CooperativeContributor``
    - optional ``CooperativeContributorBankAccount``
    - optional ``CooperativeContributorNextOfKin``
    """

    program_id: int = Field(..., ge=1)

    first_name: str = Field(..., min_length=1, max_length=150)
    last_name: str = Field(..., min_length=1, max_length=150)
    other_names: Optional[str] = Field(default=None, max_length=150)
    email: EmailStr
    phone_number: Optional[str] = Field(default=None, max_length=50)
    password: str = Field(..., min_length=8, max_length=128)

    member_type: CooperativeMemberType
    membership_class: CooperativeMembershipClass

    membership_no: str = Field(..., min_length=1, max_length=50)
    joined_on: Optional[date] = None

    organization_staff_code: Optional[str] = Field(default=None, max_length=100)
    former_staff_code: Optional[str] = Field(default=None, max_length=100)
    employment_start_date: Optional[date] = None
    employment_end_date: Optional[date] = None
    former_department: Optional[str] = Field(default=None, max_length=150)
    former_designation: Optional[str] = Field(default=None, max_length=150)

    monthly_contribution_amount: Optional[Decimal] = Field(
        default=None,
        gt=Decimal("0"),
        max_digits=18,
        decimal_places=2,
    )
    address: Optional[str] = None

    id_document_type: Optional[str] = Field(default=None, max_length=100)
    id_document_number: Optional[str] = Field(default=None, max_length=100)
    kyc_document_url: Optional[str] = None
    photo_url: Optional[str] = None
    signatory_url: Optional[str] = None

    bank_account: Optional[CooperativeContributorBankAccountCreate] = None
    next_of_kin: Optional[CooperativeContributorNextOfKinCreate] = None

    @classmethod
    def from_payload_json(cls, payload_json: str) -> "CooperativeContributorOnboardingCreate":
        """
        Validate an onboarding payload received as a JSON string.

        This helper is primarily used by the multipart onboarding route.
        """
        return cls.model_validate_json(payload_json)

    @field_validator(
        "first_name",
        "last_name",
        "other_names",
        "phone_number",
        "membership_no",
        "organization_staff_code",
        "former_staff_code",
        "former_department",
        "former_designation",
        "address",
        "id_document_type",
        "id_document_number",
        "kyc_document_url",
        "photo_url",
        "signatory_url",
        mode="before",
    )
    @classmethod
    def normalize_text(cls, value: object) -> object:
        return _strip_string(value)

    @model_validator(mode="after")
    def validate_member_type_constraints(self) -> "CooperativeContributorOnboardingCreate":
        """
        Enforce the contributor type rules defined for onboarding.

        Rules
        -----
        - ``EMPLOYEE`` contributors must not carry an employment end date.
        - ``NON_EMPLOYEE`` contributors are former employees and therefore must
          provide either ``former_staff_code`` or ``employment_end_date``.
        """
        if self.member_type == CooperativeMemberType.EMPLOYEE and self.employment_end_date:
            raise ValueError(
                "EMPLOYEE contributors cannot have an employment_end_date during onboarding."
            )

        if self.member_type == CooperativeMemberType.NON_EMPLOYEE:
            if not self.former_staff_code and not self.employment_end_date:
                raise ValueError(
                    "NON_EMPLOYEE contributors must include a former_staff_code or employment_end_date."
                )

        return self


class CooperativeContributorProfileUpdate(BaseModel):
    """
    Partial contributor profile update payload.

    Identity-link fields such as ``program_id`` and ``user_id`` are intentionally
    excluded to avoid breaking the contributor ↔ user relationship.
    """

    first_name: Optional[str] = Field(default=None, min_length=1, max_length=150)
    last_name: Optional[str] = Field(default=None, min_length=1, max_length=150)
    other_names: Optional[str] = Field(default=None, max_length=150)
    email: Optional[EmailStr] = None
    phone_number: Optional[str] = Field(default=None, max_length=50)

    joined_on: Optional[date] = None
    organization_staff_code: Optional[str] = Field(default=None, max_length=100)
    former_staff_code: Optional[str] = Field(default=None, max_length=100)
    employment_start_date: Optional[date] = None
    employment_end_date: Optional[date] = None
    former_department: Optional[str] = Field(default=None, max_length=150)
    former_designation: Optional[str] = Field(default=None, max_length=150)
    monthly_contribution_amount: Optional[Decimal] = Field(
        default=None,
        gt=Decimal("0"),
        max_digits=18,
        decimal_places=2,
    )
    address: Optional[str] = None
    is_active: Optional[bool] = None

    @field_validator(
        "first_name",
        "last_name",
        "other_names",
        "phone_number",
        "organization_staff_code",
        "former_staff_code",
        "former_department",
        "former_designation",
        "address",
        mode="before",
    )
    @classmethod
    def normalize_text(cls, value: object) -> object:
        return _strip_string(value)


class CooperativeContributorClassificationStatusUpdate(BaseModel):
    """
    Payload for classification and participation-state updates.

    ``member_type`` affects operational rules.
    ``membership_class`` affects borrowing eligibility.
    ``member_status`` affects whether the contributor can participate.
    """

    member_type: Optional[CooperativeMemberType] = None
    membership_class: Optional[CooperativeMembershipClass] = None
    member_status: Optional[CooperativeMemberStatus] = None

    former_staff_code: Optional[str] = Field(default=None, max_length=100)
    employment_end_date: Optional[date] = None
    former_department: Optional[str] = Field(default=None, max_length=150)
    former_designation: Optional[str] = Field(default=None, max_length=150)

    @field_validator(
        "former_staff_code",
        "former_department",
        "former_designation",
        mode="before",
    )
    @classmethod
    def normalize_text(cls, value: object) -> object:
        return _strip_string(value)


class CooperativeContributorKycSubmission(BaseModel):
    """
    Contributor KYC submission payload.

    Submitting KYC resets the verification state to ``PENDING`` until an
    authorized reviewer approves or rejects it.
    """

    id_document_type: str = Field(..., min_length=1, max_length=100)
    id_document_number: str = Field(..., min_length=1, max_length=100)
    kyc_document_url: Optional[str] = None
    photo_url: Optional[str] = None
    signatory_url: Optional[str] = None

    @field_validator(
        "id_document_type",
        "id_document_number",
        "kyc_document_url",
        "photo_url",
        "signatory_url",
        mode="before",
    )
    @classmethod
    def normalize_text(cls, value: object) -> object:
        return _strip_string(value)


class CooperativeContributorKycReview(BaseModel):
    """
    KYC review payload used by an authorized reviewer.
    """

    verification_status: CooperativeVerificationStatus
    note: Optional[str] = None

    @field_validator("note", mode="before")
    @classmethod
    def normalize_note(cls, value: object) -> object:
        return _strip_string(value)

    @model_validator(mode="after")
    def ensure_terminal_review_status(self) -> "CooperativeContributorKycReview":
        if self.verification_status == CooperativeVerificationStatus.PENDING:
            raise ValueError("KYC review cannot leave the contributor in PENDING state.")
        return self


# ============================================================================
# MAIN READ / RESPONSE MODELS
# ============================================================================


class CooperativeContributorRead(BaseModel):
    """
    Full contributor response model.

    The response is intentionally rich so the onboarding endpoint can return the
    complete outcome of the transaction without forcing the client to perform
    extra fetches for the linked user, program, bank account, or next-of-kin.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    program_id: int
    user_id: int

    program: Optional[CooperativeProgramMiniRead] = None
    user: UserMiniRead

    member_type: CooperativeMemberType
    member_status: CooperativeMemberStatus
    membership_class: CooperativeMembershipClass

    membership_no: str
    joined_on: Optional[date] = None

    organization_staff_code: Optional[str] = None
    former_staff_code: Optional[str] = None
    employment_start_date: Optional[date] = None
    employment_end_date: Optional[date] = None
    former_department: Optional[str] = None
    former_designation: Optional[str] = None

    monthly_contribution_amount: Optional[Decimal] = None
    address: Optional[str] = None

    id_document_type: Optional[str] = None
    id_document_number: Optional[str] = None
    kyc_document_url: Optional[str] = None
    kyc_verification_status: CooperativeVerificationStatus
    kyc_verified_by_user_id: Optional[int] = None
    kyc_verified_at: Optional[datetime] = None

    photo_url: Optional[str] = None
    signatory_url: Optional[str] = None

    contribution_balance_cached: Decimal
    wallet_balance_cached: Decimal
    outstanding_loan_balance_cached: Decimal

    bank_account: Optional[CooperativeContributorBankAccountRead] = None
    next_of_kin: Optional[CooperativeContributorNextOfKinRead] = None

    is_active: bool
    date_created: datetime
    date_updated: Optional[datetime] = None
    date_deleted: Optional[datetime] = None


class CooperativeContributorListResponse(BaseModel):
    """
    Paged/list response for contributor listings.
    """

    total: int
    items: List[CooperativeContributorRead]


class CooperativeContributorActionResponse(BaseModel):
    """
    Generic response wrapper for contributor actions.
    """

    message: str
    contributor: CooperativeContributorRead


class CooperativeContributorOnboardingResponse(BaseModel):
    """
    Specialized response returned after successful onboarding.
    """

    message: str
    contributor: CooperativeContributorRead



class CooperativeContributorMigrationRowError(BaseModel):
    """
    Error item returned for a failed migration row.

    The response keeps row-level feedback explicit so an administrator can fix
    only the affected spreadsheet rows and re-upload the file.
    """

    row_number: int
    membership_no: Optional[str] = None
    email: Optional[str] = None
    detail: str


class CooperativeContributorMigrationResponse(BaseModel):
    """
    Summary response returned after Excel-based contributor migration.

    Notes
    -----
    - ``total_rows`` counts non-empty data rows encountered in the spreadsheet.
    - ``created_count`` counts successfully inserted contributors.
    - ``failed_count`` counts rows that failed validation or persistence.
    - ``skipped_count`` counts intentionally ignored rows such as empty rows.
    """

    message: str
    program_id: int
    program_code: str
    total_rows: int
    processed_rows: int
    created_count: int
    failed_count: int
    skipped_count: int
    created_contributor_ids: List[int] = Field(default_factory=list)
    errors: List[CooperativeContributorMigrationRowError] = Field(default_factory=list)