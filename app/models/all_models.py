from __future__ import annotations

import datetime
from decimal import Decimal
from enum import Enum as PyEnum
from typing import List, Optional

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Enum as SQLAEnum,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from app.db.database import Base

# ============================================================================
# BASE TABLE
# ============================================================================




class BaseTable(Base):
    __abstract__ = True

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    date_created: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=datetime.datetime.utcnow,
    )
    date_updated: Mapped[Optional[datetime.datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        onupdate=datetime.datetime.utcnow,
    )
    date_deleted: Mapped[Optional[datetime.datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )


# ============================================================================
# ENUMS
# ============================================================================


class CooperativeMemberStatus(PyEnum):
    PENDING_APPROVAL = "PENDING_APPROVAL"
    ACTIVE = "ACTIVE"
    SUSPENDED = "SUSPENDED"
    INACTIVE = "INACTIVE"
    CLOSED = "CLOSED"


class CooperativeMembershipClass(PyEnum):
    CONTRIBUTING_MEMBER = "CONTRIBUTING_MEMBER"
    NON_MEMBER_BORROWER = "NON_MEMBER_BORROWER"


class CooperativeMemberType(PyEnum):
    EMPLOYEE = "EMPLOYEE"
    NON_EMPLOYEE = "NON_EMPLOYEE"  # former employee


class CooperativeAccessTokenStatus(PyEnum):
    ACTIVE = "ACTIVE"
    USED = "USED"
    REVOKED = "REVOKED"
    EXPIRED = "EXPIRED"


class CooperativeIdentifierType(PyEnum):
    EMAIL = "EMAIL"
    PHONE = "PHONE"


class CooperativeContributionSource(PyEnum):
    PAYROLL_DEDUCTION = "PAYROLL_DEDUCTION"
    DIRECT_PAYMENT = "DIRECT_PAYMENT"
    PAYMENT_GATEWAY = "PAYMENT_GATEWAY"
    BANK_TRANSFER = "BANK_TRANSFER"
    ADJUSTMENT = "ADJUSTMENT"


class CooperativeVerificationStatus(PyEnum):
    PENDING = "PENDING"
    VERIFIED = "VERIFIED"
    REJECTED = "REJECTED"


class CooperativePaymentPurpose(PyEnum):
    CONTRIBUTION = "CONTRIBUTION"
    LOAN_REPAYMENT = "LOAN_REPAYMENT"
    WITHDRAWAL = "WITHDRAWAL"
    DIVIDEND = "DIVIDEND"
    OTHER = "OTHER"


class CooperativeWalletTxType(PyEnum):
    CONTRIBUTION_CREDIT = "CONTRIBUTION_CREDIT"
    LOAN_DISBURSEMENT_DEBIT = "LOAN_DISBURSEMENT_DEBIT"
    LOAN_REPAYMENT_CREDIT = "LOAN_REPAYMENT_CREDIT"
    LOAN_PROCESSING_FEE_CREDIT = "LOAN_PROCESSING_FEE_CREDIT"
    DIVIDEND_CREDIT = "DIVIDEND_CREDIT"
    WITHDRAWAL_DEBIT = "WITHDRAWAL_DEBIT"
    EXPENSE_DEBIT = "EXPENSE_DEBIT"
    ADJUSTMENT_CREDIT = "ADJUSTMENT_CREDIT"
    ADJUSTMENT_DEBIT = "ADJUSTMENT_DEBIT"


class CooperativeLoanBorrowerType(PyEnum):
    CONTRIBUTOR = "CONTRIBUTOR"
    NON_MEMBER_BORROWER = "NON_MEMBER_BORROWER"
    EXTERNAL_NON_MEMBER = "EXTERNAL_NON_MEMBER"


class CooperativeLoanCategory(PyEnum):
    NORMAL = "NORMAL"
    SPECIAL = "SPECIAL"
    MATERIAL = "MATERIAL"


class CooperativeLoanStatus(PyEnum):
    DRAFT = "DRAFT"
    SUBMITTED = "SUBMITTED"
    PENDING_APPROVAL = "PENDING_APPROVAL"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    RETURNED = "RETURNED"
    PROCESSING = "PROCESSING"
    DISBURSED = "DISBURSED"
    ACTIVE = "ACTIVE"
    COMPLETED = "COMPLETED"
    DEFAULTED = "DEFAULTED"
    CANCELLED = "CANCELLED"


class CooperativeLoanDecision(PyEnum):
    APPROVE = "APPROVE"
    REJECT = "REJECT"


class CooperativeRepaymentStatus(PyEnum):
    PENDING = "PENDING"
    PARTIAL = "PARTIAL"
    PAID = "PAID"
    OVERDUE = "OVERDUE"
    WAIVED = "WAIVED"


class CooperativeRequestType(PyEnum):
    LOAN = "LOAN"
    WITHDRAWAL = "WITHDRAWAL"
    EXPENSE = "EXPENSE"
    CONTRIBUTION_ADJUSTMENT = "CONTRIBUTION_ADJUSTMENT"


class CooperativeApprovalFlowScope(PyEnum):
    REQUEST_TYPE = "REQUEST_TYPE"
    CUSTOM = "CUSTOM"


class CooperativeApprovalStepRole(PyEnum):
    LOAN_GUARANTOR = "LOAN_GUARANTOR"
    LOAN_COMMITTEE_MEMBER = "LOAN_COMMITTEE_MEMBER"
    LOAN_COMMITTEE_CHAIR = "LOAN_COMMITTEE_CHAIR"
    FINANCIAL_SECRETARY = "FINANCIAL_SECRETARY"
    TREASURER = "TREASURER"
    PRESIDENT = "PRESIDENT"
    FINANCE_OFFICER = "FINANCE_OFFICER"
    AUDITOR = "AUDITOR"
    CUSTOM = "CUSTOM"


class CooperativeRevenueType(PyEnum):
    LOAN_INTEREST = "LOAN_INTEREST"
    INVESTMENT_RETURN = "INVESTMENT_RETURN"
    OTHER = "OTHER"


class CooperativeRequestStatus(PyEnum):
    DRAFT = "DRAFT"
    SUBMITTED = "SUBMITTED"
    PENDING_APPROVAL = "PENDING_APPROVAL"
    PARTIALLY_APPROVED = "PARTIALLY_APPROVED"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    RETURNED_FOR_CORRECTION = "RETURNED_FOR_CORRECTION"
    PROCESSING = "PROCESSING"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


class CooperativeApprovalWorkflowStatus(PyEnum):
    DRAFT = "DRAFT"
    SUBMITTED = "SUBMITTED"
    IN_REVIEW = "IN_REVIEW"
    RETURNED = "RETURNED"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    CANCELLED = "CANCELLED"


class CooperativeApprovalAction(PyEnum):
    SUBMIT = "SUBMIT"
    APPROVE = "APPROVE"
    REJECT = "REJECT"
    RETURN = "RETURN"
    COMMENT = "COMMENT"
    ASSIGN = "ASSIGN"


class CooperativeDistributionStatus(PyEnum):
    DRAFT = "DRAFT"
    POSTED = "POSTED"
    CANCELLED = "CANCELLED"


class CooperativeLoanGuarantorRequirementReason(PyEnum):
    NOT_REQUIRED = "NOT_REQUIRED"
    AMOUNT_EXCEEDS_CONTRIBUTIONS = "AMOUNT_EXCEEDS_CONTRIBUTIONS"
    NON_CONTRIBUTING_MEMBER_BORROWER = "NON_CONTRIBUTING_MEMBER_BORROWER"
    NON_MEMBER_BORROWER = "NON_MEMBER_BORROWER"
    MANUAL_OVERRIDE = "MANUAL_OVERRIDE"


class CooperativeLoanGuarantorStatus(PyEnum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    REPLACED = "REPLACED"


class CooperativeWithdrawalType(PyEnum):
    PARTIAL = "PARTIAL"
    FULL = "FULL"


class CooperativeWithdrawalStatus(PyEnum):
    DRAFT = "DRAFT"
    SUBMITTED = "SUBMITTED"
    PENDING_APPROVAL = "PENDING_APPROVAL"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    PROCESSING = "PROCESSING"
    PAID = "PAID"
    CANCELLED = "CANCELLED"


class CooperativeIncomeSourceType(PyEnum):
    MEMBER_CONTRIBUTION = "MEMBER_CONTRIBUTION"
    LOAN_PROCESSING_FEE = "LOAN_PROCESSING_FEE"
    LOAN_INTEREST = "LOAN_INTEREST"
    INVESTMENT_INCOME = "INVESTMENT_INCOME"
    BANK_INTEREST = "BANK_INTEREST"
    OTHER = "OTHER"


class CooperativeExpenseStatus(PyEnum):
    DRAFT = "DRAFT"
    SUBMITTED = "SUBMITTED"
    PENDING_APPROVAL = "PENDING_APPROVAL"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    POSTED = "POSTED"
    CANCELLED = "CANCELLED"


class CooperativeDividendRunStatus(PyEnum):
    DRAFT = "DRAFT"
    CALCULATED = "CALCULATED"
    POSTED = "POSTED"
    CANCELLED = "CANCELLED"


class CooperativeDividendPayoutOption(PyEnum):
    BANK_PAYOUT = "BANK_PAYOUT"
    WALLET_CREDIT = "WALLET_CREDIT"
    REINVEST = "REINVEST"


class CooperativeNotificationChannel(PyEnum):
    EMAIL = "EMAIL"
    IN_APP = "IN_APP"
    SMS = "SMS"
    WHATSAPP = "WHATSAPP"


class CooperativeNotificationStatus(PyEnum):
    PENDING = "PENDING"
    SENT = "SENT"
    FAILED = "FAILED"
    READ = "READ"


class CooperativeExpenseSource(PyEnum):
    DIRECT = "DIRECT"
    WITHDRAWAL_CHARGE = "WITHDRAWAL_CHARGE"
    LOAN_CHARGE = "LOAN_CHARGE"
    DIVIDEND_CHARGE = "DIVIDEND_CHARGE"
    MANUAL_ADJUSTMENT = "MANUAL_ADJUSTMENT"


class CooperativePaymentGateway(PyEnum):
    PAYSTACK = "PAYSTACK"


class CooperativeContributionPaymentStatus(PyEnum):
    INITIALIZED = "INITIALIZED"
    PENDING = "PENDING"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    ABANDONED = "ABANDONED"
    CANCELLED = "CANCELLED"
    REFUNDED = "REFUNDED"



class ActionEnum(PyEnum):
    CREATE = "CREATE"
    UPDATE = "UPDATE"
    DELETE = "DELETE"
    VIEW = "VIEW"
    APPROVE = "APPROVE"
    REJECT = "REJECT"


# ============================================================================
# AUDIT TRAIL
# ============================================================================


class AuditLog(BaseTable):
    __tablename__ = "audit_logs"

    user_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    action: Mapped[ActionEnum] = mapped_column(
        SQLAEnum(ActionEnum, name="action_enum"),
        nullable=False,
        index=True,
    )
    model: Mapped[str] = mapped_column(String(150), nullable=False)
    model_id: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    changes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    user: Mapped[Optional["User"]] = relationship(foreign_keys=[user_id])


# ============================================================================
# IDENTITY / ACCESS
# ============================================================================


# class User(BaseTable):
#     __tablename__ = "users"

#     first_name: Mapped[str] = mapped_column(String(150), nullable=False)
#     last_name: Mapped[str] = mapped_column(String(150), nullable=False)
#     other_names: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)

#     email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True, index=True)
#     phone_number: Mapped[Optional[str]] = mapped_column(String(50), nullable=True, unique=True, index=True)

#     password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
#     is_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
#     is_superuser: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
#     last_login_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

#     contributor_profile: Mapped[Optional["CooperativeContributor"]] = relationship(
#         back_populates="user",
#         uselist=False,
#     )
#     role_links: Mapped[List["UserRoleAssociation"]] = relationship(
#         back_populates="user",
#         cascade="all, delete-orphan",
#     )


class User(BaseTable):
    __tablename__ = "users"

    first_name: Mapped[str] = mapped_column(String(150), nullable=False)
    last_name: Mapped[str] = mapped_column(String(150), nullable=False)
    other_names: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)

    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True, index=True)
    phone_number: Mapped[Optional[str]] = mapped_column(String(50), nullable=True, unique=True, index=True)

    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    is_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    is_superuser: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    last_login_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    contributor_profile: Mapped[Optional["CooperativeContributor"]] = relationship(
        "CooperativeContributor",
        back_populates="user",
        uselist=False,
        foreign_keys="CooperativeContributor.user_id",
    )

    role_links: Mapped[List["UserRoleAssociation"]] = relationship(
        "UserRoleAssociation",
        back_populates="user",
        cascade="all, delete-orphan",
    )


class Role(BaseTable):
    __tablename__ = "roles"

    code: Mapped[str] = mapped_column(String(100), nullable=False, unique=True, index=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False, unique=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    user_links: Mapped[List["UserRoleAssociation"]] = relationship(
        back_populates="role",
        cascade="all, delete-orphan",
    )


class UserRoleAssociation(BaseTable):
    __tablename__ = "user_role_associations"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    role_id: Mapped[int] = mapped_column(
        ForeignKey("roles.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    __table_args__ = (
        UniqueConstraint("user_id", "role_id", name="uq_user_role_association"),
    )

    user: Mapped["User"] = relationship(back_populates="role_links")
    role: Mapped["Role"] = relationship(back_populates="user_links")


# ============================================================================
# LOOKUPS
# ============================================================================


class Bank(BaseTable):
    __tablename__ = "banks"

    name: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)

    cooperative_contributor_bank_accounts: Mapped[List["CooperativeContributorBankAccount"]] = relationship(
        back_populates="bank"
    )


class Currency(BaseTable):
    __tablename__ = "currencies"

    symbol: Mapped[str] = mapped_column(String(10), nullable=False, unique=True)
    description: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)


# ============================================================================
# COOPERATIVE CORE
# ============================================================================


class CooperativeProgram(BaseTable):
    __tablename__ = "cooperative_programs"

    code: Mapped[str] = mapped_column(String(50), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    allow_non_member_employees: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    allow_external_non_members: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))

    member_interest_rate: Mapped[Decimal] = mapped_column(Numeric(10, 6), nullable=False, server_default=text("0"))
    non_member_interest_rate: Mapped[Decimal] = mapped_column(Numeric(10, 6), nullable=False, server_default=text("0"))

    enforce_withdrawal_notice_days: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    allow_partial_withdrawal: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    block_withdrawal_if_active_loan: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))

    dividend_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    dividend_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    base_currency_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("currencies.id", ondelete="SET NULL"),
        nullable=True,
    )

    __table_args__ = (
        UniqueConstraint("code", name="uq_coop_programs_code"),
    )

    base_currency: Mapped[Optional["Currency"]] = relationship()

    contributors: Mapped[List["CooperativeContributor"]] = relationship(back_populates="program", cascade="all, delete-orphan")
    loan_types: Mapped[List["CooperativeLoanType"]] = relationship(back_populates="program", cascade="all, delete-orphan")
    requests: Mapped[List["CooperativeRequest"]] = relationship(back_populates="program", cascade="all, delete-orphan")
    approval_flows: Mapped[List["CooperativeRequestApprovalFlow"]] = relationship(back_populates="program", cascade="all, delete-orphan")
    contributions: Mapped[List["CooperativeContribution"]] = relationship(back_populates="program", cascade="all, delete-orphan")
    loans: Mapped[List["CooperativeLoan"]] = relationship(back_populates="program", cascade="all, delete-orphan")
    withdrawals: Mapped[List["CooperativeWithdrawalRequest"]] = relationship(back_populates="program", cascade="all, delete-orphan")
    income_transactions: Mapped[List["CooperativeIncomeTransaction"]] = relationship(back_populates="program", cascade="all, delete-orphan")
    expense_categories: Mapped[List["CooperativeExpenseCategory"]] = relationship(back_populates="program", cascade="all, delete-orphan")
    expenses: Mapped[List["CooperativeExpense"]] = relationship(back_populates="program", cascade="all, delete-orphan")
    member_ledger_entries: Mapped[List["CooperativeMemberLedgerEntry"]] = relationship(back_populates="program", cascade="all, delete-orphan")
    wallet_transactions: Mapped[List["CooperativeWalletTransaction"]] = relationship(back_populates="program", cascade="all, delete-orphan")
    dividend_runs: Mapped[List["CooperativeDividendRun"]] = relationship(back_populates="program", cascade="all, delete-orphan")
    notifications: Mapped[List["CooperativeNotification"]] = relationship(back_populates="program", cascade="all, delete-orphan")
    revenue_events: Mapped[List["CooperativeRevenueEvent"]] = relationship(back_populates="program", cascade="all, delete-orphan")
    profit_distribution_runs: Mapped[List["CooperativeProfitDistributionRun"]] = relationship(back_populates="program", cascade="all, delete-orphan")


class CooperativeContributor(BaseTable):
    __tablename__ = "cooperative_contributors"

    program_id: Mapped[int] = mapped_column(
        ForeignKey("cooperative_programs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
        index=True,
    )

    member_type: Mapped[CooperativeMemberType] = mapped_column(
        SQLAEnum(CooperativeMemberType, name="cooperative_member_type"),
        nullable=False,
    )
    member_status: Mapped[CooperativeMemberStatus] = mapped_column(
        SQLAEnum(CooperativeMemberStatus, name="cooperative_member_status"),
        nullable=False,
        server_default=text("'PENDING_APPROVAL'"),
        index=True,
    )
    membership_class: Mapped[CooperativeMembershipClass] = mapped_column(
        SQLAEnum(CooperativeMembershipClass, name="cooperative_membership_class"),
        nullable=False,
        server_default=text("'CONTRIBUTING_MEMBER'"),
        index=True,
    )

    membership_no: Mapped[str] = mapped_column(String(50), nullable=False)
    joined_on: Mapped[Optional[datetime.date]] = mapped_column(Date, nullable=True)

    organization_staff_code: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, index=True)
    former_staff_code: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, index=True)
    employment_start_date: Mapped[Optional[datetime.date]] = mapped_column(Date, nullable=True)
    employment_end_date: Mapped[Optional[datetime.date]] = mapped_column(Date, nullable=True)
    former_department: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    former_designation: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)

    monthly_contribution_amount: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 2), nullable=True)
    address: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    id_document_type: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    id_document_number: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    kyc_document_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    kyc_verification_status: Mapped[CooperativeVerificationStatus] = mapped_column(
        SQLAEnum(CooperativeVerificationStatus, name="cooperative_kyc_verification_status"),
        nullable=False,
        server_default=text("'PENDING'"),
    )
    kyc_verified_by_user_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    kyc_verified_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    photo_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    signatory_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    contribution_balance_cached: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, server_default=text("0"))
    wallet_balance_cached: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, server_default=text("0"))
    outstanding_loan_balance_cached: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, server_default=text("0"))

    __table_args__ = (
        UniqueConstraint("program_id", "membership_no", name="uq_coop_contributor_program_membership_no"),
        CheckConstraint(
            "("
            "member_type = 'EMPLOYEE' AND employment_end_date IS NULL"
            ") OR ("
            "member_type = 'NON_EMPLOYEE' AND (former_staff_code IS NOT NULL OR employment_end_date IS NOT NULL)"
            ")",
            name="ck_coop_contributor_member_type_employment_consistency",
        ),
    )

    # program: Mapped["CooperativeProgram"] = relationship(back_populates="contributors")
    # user: Mapped["User"] = relationship(back_populates="contributor_profile", foreign_keys=[user_id])
    # kyc_verified_by_user: Mapped[Optional["User"]] = relationship(foreign_keys=[kyc_verified_by_user_id])

    program: Mapped["CooperativeProgram"] = relationship(back_populates="contributors")

    user: Mapped["User"] = relationship(
        "User",
        back_populates="contributor_profile",
        foreign_keys=[user_id],
    )

    kyc_verified_by_user: Mapped[Optional["User"]] = relationship(
        "User",
        foreign_keys=[kyc_verified_by_user_id],
    )

    bank_account: Mapped[Optional["CooperativeContributorBankAccount"]] = relationship(back_populates="contributor", uselist=False, cascade="all, delete-orphan")
    next_of_kin: Mapped[Optional["CooperativeContributorNextOfKin"]] = relationship(back_populates="contributor", uselist=False, cascade="all, delete-orphan")
    auth_challenges: Mapped[List["CooperativeContributorAccessToken"]] = relationship(back_populates="contributor", cascade="all, delete-orphan")

    contributions: Mapped[List["CooperativeContribution"]] = relationship(back_populates="contributor", cascade="all, delete-orphan")
    withdrawals: Mapped[List["CooperativeWithdrawalRequest"]] = relationship(back_populates="contributor", cascade="all, delete-orphan")
    ledger_entries: Mapped[List["CooperativeMemberLedgerEntry"]] = relationship(back_populates="contributor", cascade="all, delete-orphan")
    wallet_transactions: Mapped[List["CooperativeWalletTransaction"]] = relationship(back_populates="contributor", cascade="all, delete-orphan")
    notifications: Mapped[List["CooperativeNotification"]] = relationship(back_populates="contributor", cascade="all, delete-orphan")

    loans_as_borrower: Mapped[List["CooperativeLoan"]] = relationship(
        back_populates="borrower_contributor",
        foreign_keys="CooperativeLoan.borrower_contributor_id",
    )
    guarantor_records: Mapped[List["CooperativeLoanGuarantor"]] = relationship(
        back_populates="guarantor_contributor",
        foreign_keys="CooperativeLoanGuarantor.guarantor_contributor_id",
    )


class CooperativeContributorBankAccount(BaseTable):
    __tablename__ = "cooperative_contributor_bank_accounts"

    contributor_id: Mapped[int] = mapped_column(
        ForeignKey("cooperative_contributors.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    bank_id: Mapped[int] = mapped_column(
        ForeignKey("banks.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    account_name: Mapped[str] = mapped_column(String(255), nullable=False)
    account_number: Mapped[str] = mapped_column(String(50), nullable=False)
    sort_code: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    iban: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    swift: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))

    contributor: Mapped["CooperativeContributor"] = relationship(back_populates="bank_account")
    bank: Mapped["Bank"] = relationship(back_populates="cooperative_contributor_bank_accounts")


class CooperativeContributorNextOfKin(BaseTable):
    __tablename__ = "cooperative_contributor_next_of_kins"

    contributor_id: Mapped[int] = mapped_column(
        ForeignKey("cooperative_contributors.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )

    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    relationship_to_member: Mapped[Optional[str]] = mapped_column("relationship", String(100), nullable=True)
    phone: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    address: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    contributor: Mapped["CooperativeContributor"] = relationship(back_populates="next_of_kin")


class CooperativeLoanType(BaseTable):
    __tablename__ = "cooperative_loan_types"

    program_id: Mapped[int] = mapped_column(ForeignKey("cooperative_programs.id", ondelete="CASCADE"), nullable=False, index=True)

    code: Mapped[str] = mapped_column(String(50), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)

    category: Mapped[CooperativeLoanCategory] = mapped_column(
        SQLAEnum(CooperativeLoanCategory, name="cooperative_loan_category"),
        nullable=False,
    )
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    interest_rate_member: Mapped[Decimal] = mapped_column(Numeric(10, 6), nullable=False, server_default=text("0"))
    interest_rate_non_member: Mapped[Decimal] = mapped_column(Numeric(10, 6), nullable=False, server_default=text("0"))

    processing_fee_amount: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 2), nullable=True)
    processing_fee_percent: Mapped[Optional[Decimal]] = mapped_column(Numeric(10, 6), nullable=True)

    max_tenure_months: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("12"))
    max_amount: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 2), nullable=True)

    requires_vendor_details: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))

    __table_args__ = (
        UniqueConstraint("program_id", "code", name="uq_coop_loan_type_program_code"),
        UniqueConstraint("program_id", "name", name="uq_coop_loan_type_program_name"),
        CheckConstraint("max_tenure_months BETWEEN 1 AND 12", name="ck_coop_loan_type_max_tenure_months_range"),
    )

    program: Mapped["CooperativeProgram"] = relationship(back_populates="loan_types")
    loans: Mapped[List["CooperativeLoan"]] = relationship(back_populates="loan_type")


# ============================================================================
# AUTH CHALLENGE
# ============================================================================


class CooperativeContributorAccessToken(BaseTable):
    __tablename__ = "cooperative_contributor_access_tokens"

    contributor_id: Mapped[int] = mapped_column(ForeignKey("cooperative_contributors.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)

    identifier_type: Mapped[CooperativeIdentifierType] = mapped_column(
        SQLAEnum(CooperativeIdentifierType, name="cooperative_identifier_type"),
        nullable=False,
        index=True,
    )
    identifier_value: Mapped[str] = mapped_column(String(255), nullable=False, index=True)

    token_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    token_hint: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)

    status: Mapped[CooperativeAccessTokenStatus] = mapped_column(
        SQLAEnum(CooperativeAccessTokenStatus, name="cooperative_access_token_status"),
        nullable=False,
        server_default=text("'ACTIVE'"),
        index=True,
    )

    expires_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    used_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


    attempt_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        server_default=text("0"),
    )

    max_attempts: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        server_default=text("5"),
    )

    last_attempt_at: Mapped[Optional[datetime.datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    requested_ip: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    requested_user_agent: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)

    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_coop_auth_token_hash"),
    )

    contributor: Mapped["CooperativeContributor"] = relationship(back_populates="auth_challenges")
    user: Mapped["User"] = relationship()


# ============================================================================
# REQUEST / WORKFLOW
# ============================================================================


class CooperativeRequest(BaseTable):
    __tablename__ = "cooperative_requests"

    program_id: Mapped[int] = mapped_column(ForeignKey("cooperative_programs.id", ondelete="CASCADE"), nullable=False, index=True)
    request_no: Mapped[str] = mapped_column(String(50), nullable=False, unique=True, index=True)

    request_type: Mapped[CooperativeRequestType] = mapped_column(
        SQLAEnum(CooperativeRequestType, name="cooperative_request_type"),
        nullable=False,
        index=True,
    )
    status: Mapped[CooperativeRequestStatus] = mapped_column(
        SQLAEnum(CooperativeRequestStatus, name="cooperative_request_status"),
        nullable=False,
        server_default=text("'DRAFT'"),
        index=True,
    )

    title: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    contributor_id: Mapped[Optional[int]] = mapped_column(ForeignKey("cooperative_contributors.id", ondelete="SET NULL"), nullable=True, index=True)
    owner_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    submitted_by_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    submitted_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    program: Mapped["CooperativeProgram"] = relationship(back_populates="requests")
    contributor: Mapped[Optional["CooperativeContributor"]] = relationship(foreign_keys=[contributor_id])
    owner_user: Mapped[Optional["User"]] = relationship(foreign_keys=[owner_user_id])
    submitted_by_user: Mapped[Optional["User"]] = relationship(foreign_keys=[submitted_by_user_id])

    loan: Mapped[Optional["CooperativeLoan"]] = relationship(
        back_populates="request",
        uselist=False,
        foreign_keys="CooperativeLoan.request_id",
    )
    withdrawal_request: Mapped[Optional["CooperativeWithdrawalRequest"]] = relationship(
        back_populates="request",
        uselist=False,
        foreign_keys="CooperativeWithdrawalRequest.request_id",
    )
    expense: Mapped[Optional["CooperativeExpense"]] = relationship(
        back_populates="request",
        uselist=False,
        foreign_keys="CooperativeExpense.request_id",
    )

    workflow: Mapped[Optional["CooperativeRequestWorkflow"]] = relationship(
        back_populates="request",
        uselist=False,
        cascade="all, delete-orphan",
    )
    action_logs: Mapped[List["CooperativeRequestActionLog"]] = relationship(back_populates="request", cascade="all, delete-orphan")
    documents: Mapped[List["CooperativeRequestDocument"]] = relationship(back_populates="request", cascade="all, delete-orphan")


class CooperativeRequestApprovalFlow(BaseTable):
    __tablename__ = "cooperative_request_approval_flows"

    program_id: Mapped[int] = mapped_column(ForeignKey("cooperative_programs.id", ondelete="CASCADE"), nullable=False, index=True)

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))

    scope: Mapped[CooperativeApprovalFlowScope] = mapped_column(
        SQLAEnum(CooperativeApprovalFlowScope, name="cooperative_approval_flow_scope"),
        nullable=False,
    )
    request_type: Mapped[Optional[CooperativeRequestType]] = mapped_column(
        SQLAEnum(CooperativeRequestType, name="cooperative_request_type_flow"),
        nullable=True,
    )

    __table_args__ = (
        UniqueConstraint("program_id", "name", "version", name="uq_coop_req_flow_program_name_version"),
    )

    program: Mapped["CooperativeProgram"] = relationship(back_populates="approval_flows")
    steps: Mapped[List["CooperativeRequestApprovalStep"]] = relationship(
        back_populates="flow",
        cascade="all, delete-orphan",
        order_by="CooperativeRequestApprovalStep.step_order",
    )


class CooperativeRequestApprovalStep(BaseTable):
    __tablename__ = "cooperative_request_approval_steps"

    flow_id: Mapped[int] = mapped_column(ForeignKey("cooperative_request_approval_flows.id", ondelete="CASCADE"), nullable=False, index=True)

    step_order: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[CooperativeApprovalStepRole] = mapped_column(
        SQLAEnum(CooperativeApprovalStepRole, name="cooperative_approval_step_role"),
        nullable=False,
    )

    min_approvals: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    require_all: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    is_final: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    is_optional: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))

    condition_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)

    __table_args__ = (
        UniqueConstraint("flow_id", "step_order", name="uq_coop_req_step_flow_order"),
    )

    flow: Mapped["CooperativeRequestApprovalFlow"] = relationship(back_populates="steps")
    assignees: Mapped[List["CooperativeRequestApprovalStepAssignee"]] = relationship(back_populates="step", cascade="all, delete-orphan")


class CooperativeRequestApprovalStepAssignee(BaseTable):
    __tablename__ = "cooperative_request_approval_step_assignees"

    step_id: Mapped[int] = mapped_column(ForeignKey("cooperative_request_approval_steps.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    contributor_id: Mapped[Optional[int]] = mapped_column(ForeignKey("cooperative_contributors.id", ondelete="CASCADE"), nullable=True, index=True)

    __table_args__ = (
        CheckConstraint(
            "(user_id IS NOT NULL AND contributor_id IS NULL) OR "
            "(user_id IS NULL AND contributor_id IS NOT NULL)",
            name="ck_coop_req_step_assignee_actor_xor",
        ),
        UniqueConstraint("step_id", "user_id", name="uq_coop_req_step_user_assignee"),
        UniqueConstraint("step_id", "contributor_id", name="uq_coop_req_step_contributor_assignee"),
    )

    step: Mapped["CooperativeRequestApprovalStep"] = relationship(back_populates="assignees")
    user: Mapped[Optional["User"]] = relationship(foreign_keys=[user_id])
    contributor: Mapped[Optional["CooperativeContributor"]] = relationship(foreign_keys=[contributor_id])


class CooperativeRequestWorkflow(BaseTable):
    __tablename__ = "cooperative_request_workflows"

    program_id: Mapped[int] = mapped_column(ForeignKey("cooperative_programs.id", ondelete="CASCADE"), nullable=False, index=True)
    request_id: Mapped[int] = mapped_column(ForeignKey("cooperative_requests.id", ondelete="CASCADE"), nullable=False, unique=True, index=True)

    flow_id: Mapped[Optional[int]] = mapped_column(ForeignKey("cooperative_request_approval_flows.id", ondelete="SET NULL"), nullable=True, index=True)
    current_step_id: Mapped[Optional[int]] = mapped_column(ForeignKey("cooperative_request_approval_steps.id", ondelete="SET NULL"), nullable=True, index=True)

    status: Mapped[CooperativeApprovalWorkflowStatus] = mapped_column(
        SQLAEnum(CooperativeApprovalWorkflowStatus, name="cooperative_approval_workflow_status"),
        nullable=False,
        server_default=text("'DRAFT'"),
        index=True,
    )

    submitted_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    request: Mapped["CooperativeRequest"] = relationship(back_populates="workflow")
    flow: Mapped[Optional["CooperativeRequestApprovalFlow"]] = relationship()
    current_step: Mapped[Optional["CooperativeRequestApprovalStep"]] = relationship()


class CooperativeRequestActionLog(BaseTable):
    __tablename__ = "cooperative_request_action_logs"

    request_id: Mapped[int] = mapped_column(ForeignKey("cooperative_requests.id", ondelete="CASCADE"), nullable=False, index=True)
    workflow_id: Mapped[Optional[int]] = mapped_column(ForeignKey("cooperative_request_workflows.id", ondelete="SET NULL"), nullable=True, index=True)
    step_id: Mapped[Optional[int]] = mapped_column(ForeignKey("cooperative_request_approval_steps.id", ondelete="SET NULL"), nullable=True, index=True)

    action: Mapped[CooperativeApprovalAction] = mapped_column(
        SQLAEnum(CooperativeApprovalAction, name="cooperative_approval_action"),
        nullable=False,
    )
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    from_status: Mapped[Optional[CooperativeRequestStatus]] = mapped_column(
        SQLAEnum(CooperativeRequestStatus, name="cooperative_request_status_from"),
        nullable=True,
    )
    to_status: Mapped[Optional[CooperativeRequestStatus]] = mapped_column(
        SQLAEnum(CooperativeRequestStatus, name="cooperative_request_status_to"),
        nullable=True,
    )

    acted_by_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    acted_by_contributor_id: Mapped[Optional[int]] = mapped_column(ForeignKey("cooperative_contributors.id", ondelete="SET NULL"), nullable=True, index=True)

    acted_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (
        CheckConstraint(
            "((acted_by_user_id IS NOT NULL)::int + (acted_by_contributor_id IS NOT NULL)::int) <= 1",
            name="ck_coop_req_action_actor_max_one",
        ),
    )

    request: Mapped["CooperativeRequest"] = relationship(back_populates="action_logs")
    workflow: Mapped[Optional["CooperativeRequestWorkflow"]] = relationship()
    step: Mapped[Optional["CooperativeRequestApprovalStep"]] = relationship()

    acted_by_user: Mapped[Optional["User"]] = relationship(foreign_keys=[acted_by_user_id])
    acted_by_contributor: Mapped[Optional["CooperativeContributor"]] = relationship(foreign_keys=[acted_by_contributor_id])


class CooperativeRequestDocument(BaseTable):
    __tablename__ = "cooperative_request_documents"

    request_id: Mapped[int] = mapped_column(ForeignKey("cooperative_requests.id", ondelete="CASCADE"), nullable=False, index=True)

    document_type: Mapped[str] = mapped_column(String(100), nullable=False)
    file_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    file_url: Mapped[str] = mapped_column(Text, nullable=False)
    mime_type: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    uploaded_by_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    request: Mapped["CooperativeRequest"] = relationship(back_populates="documents")
    uploaded_by_user: Mapped[Optional["User"]] = relationship(foreign_keys=[uploaded_by_user_id])


# ============================================================================
# WALLET / LEDGER / CONTRIBUTIONS
# ============================================================================


class CooperativeWalletTransaction(BaseTable):
    __tablename__ = "cooperative_wallet_transactions"

    program_id: Mapped[int] = mapped_column(ForeignKey("cooperative_programs.id", ondelete="CASCADE"), nullable=False, index=True)
    contributor_id: Mapped[int] = mapped_column(ForeignKey("cooperative_contributors.id", ondelete="CASCADE"), nullable=False, index=True)

    tx_type: Mapped[CooperativeWalletTxType] = mapped_column(
        SQLAEnum(CooperativeWalletTxType, name="cooperative_wallet_tx_type"),
        nullable=False,
    )
    direction: Mapped[str] = mapped_column(String(10), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)

    currency_id: Mapped[Optional[int]] = mapped_column(ForeignKey("currencies.id", ondelete="SET NULL"), nullable=True)

    reference_table: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    reference_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    narration: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    balance_before: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 2), nullable=True)
    balance_after: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 2), nullable=True)

    created_by_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    program: Mapped["CooperativeProgram"] = relationship(back_populates="wallet_transactions")
    contributor: Mapped["CooperativeContributor"] = relationship(back_populates="wallet_transactions")
    currency: Mapped[Optional["Currency"]] = relationship()
    created_by_user: Mapped[Optional["User"]] = relationship(foreign_keys=[created_by_user_id])


class CooperativeContribution(BaseTable):
    __tablename__ = "cooperative_contributions"

    program_id: Mapped[int] = mapped_column(ForeignKey("cooperative_programs.id", ondelete="CASCADE"), nullable=False, index=True)
    contributor_id: Mapped[int] = mapped_column(ForeignKey("cooperative_contributors.id", ondelete="CASCADE"), nullable=False, index=True)

    source: Mapped[CooperativeContributionSource] = mapped_column(
        SQLAEnum(CooperativeContributionSource, name="cooperative_contribution_source"),
        nullable=False,
    )
    status: Mapped[CooperativeVerificationStatus] = mapped_column(
        SQLAEnum(CooperativeVerificationStatus, name="cooperative_contribution_verification_status"),
        nullable=False,
        server_default=text("'PENDING'"),
    )

    currency_id: Mapped[Optional[int]] = mapped_column(ForeignKey("currencies.id", ondelete="SET NULL"), nullable=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)

    period_start: Mapped[datetime.date] = mapped_column(Date, nullable=False, index=True)
    period_end: Mapped[Optional[datetime.date]] = mapped_column(Date, nullable=True)
    payment_date: Mapped[Optional[datetime.date]] = mapped_column(Date, nullable=True)

    evidence_s3_key: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    evidence_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    batch_reference: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, index=True)
    bulk_upload_reference: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, index=True)

    created_by_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    verified_by_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    verified_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("contributor_id", "period_start", name="uq_coop_contribution_contributor_period"),
    )

    program: Mapped["CooperativeProgram"] = relationship(back_populates="contributions")
    contributor: Mapped["CooperativeContributor"] = relationship(back_populates="contributions")
    currency: Mapped[Optional["Currency"]] = relationship()

    created_by_user: Mapped[Optional["User"]] = relationship(foreign_keys=[created_by_user_id])
    verified_by_user: Mapped[Optional["User"]] = relationship(foreign_keys=[verified_by_user_id])

    payment_record: Mapped[Optional["CooperativeContributionPayment"]] = relationship(back_populates="contribution", uselist=False)


class CooperativePaymentVerification(BaseTable):
    __tablename__ = "cooperative_payment_verifications"

    program_id: Mapped[int] = mapped_column(ForeignKey("cooperative_programs.id", ondelete="CASCADE"), nullable=False, index=True)

    purpose: Mapped[CooperativePaymentPurpose] = mapped_column(
        SQLAEnum(CooperativePaymentPurpose, name="cooperative_payment_purpose"),
        nullable=False,
    )
    verification_status: Mapped[CooperativeVerificationStatus] = mapped_column(
        SQLAEnum(CooperativeVerificationStatus, name="cooperative_payment_verification_status"),
        nullable=False,
        server_default=text("'PENDING'"),
        index=True,
    )

    contributor_id: Mapped[Optional[int]] = mapped_column(ForeignKey("cooperative_contributors.id", ondelete="SET NULL"), nullable=True, index=True)

    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    currency_id: Mapped[Optional[int]] = mapped_column(ForeignKey("currencies.id", ondelete="SET NULL"), nullable=True)

    payment_reference: Mapped[Optional[str]] = mapped_column(String(150), nullable=True, index=True)
    payment_channel: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    gateway_name: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    gateway_event_id: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)

    evidence_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    contribution_id: Mapped[Optional[int]] = mapped_column(ForeignKey("cooperative_contributions.id", ondelete="SET NULL"), nullable=True)
    loan_repayment_id: Mapped[Optional[int]] = mapped_column(ForeignKey("cooperative_loan_repayments.id", ondelete="SET NULL"), nullable=True)

    verified_by_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    verified_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    rejection_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    program: Mapped["CooperativeProgram"] = relationship()
    contributor: Mapped[Optional["CooperativeContributor"]] = relationship()
    currency: Mapped[Optional["Currency"]] = relationship()
    contribution: Mapped[Optional["CooperativeContribution"]] = relationship()
    loan_repayment: Mapped[Optional["CooperativeLoanRepayment"]] = relationship()
    verified_by_user: Mapped[Optional["User"]] = relationship(foreign_keys=[verified_by_user_id])


class CooperativeMemberLedgerEntry(BaseTable):
    __tablename__ = "cooperative_member_ledger_entries"

    program_id: Mapped[int] = mapped_column(ForeignKey("cooperative_programs.id", ondelete="CASCADE"), nullable=False, index=True)
    contributor_id: Mapped[int] = mapped_column(ForeignKey("cooperative_contributors.id", ondelete="CASCADE"), nullable=False, index=True)

    entry_date: Mapped[datetime.date] = mapped_column(Date, nullable=False, index=True)
    tx_type: Mapped[str] = mapped_column(String(100), nullable=False)
    direction: Mapped[str] = mapped_column(String(10), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)

    balance_before: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 2), nullable=True)
    balance_after: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 2), nullable=True)

    reference_table: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    reference_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    reference_no: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    narration: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_by_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    program: Mapped["CooperativeProgram"] = relationship(back_populates="member_ledger_entries")
    contributor: Mapped["CooperativeContributor"] = relationship(back_populates="ledger_entries")
    created_by_user: Mapped[Optional["User"]] = relationship(foreign_keys=[created_by_user_id])


# ============================================================================
# WITHDRAWALS
# ============================================================================


class CooperativeWithdrawalRequest(BaseTable):
    __tablename__ = "cooperative_withdrawal_requests"

    program_id: Mapped[int] = mapped_column(ForeignKey("cooperative_programs.id", ondelete="CASCADE"), nullable=False, index=True)
    contributor_id: Mapped[int] = mapped_column(ForeignKey("cooperative_contributors.id", ondelete="CASCADE"), nullable=False, index=True)

    request_id: Mapped[Optional[int]] = mapped_column(ForeignKey("cooperative_requests.id", ondelete="SET NULL"), nullable=True, unique=True, index=True)

    withdrawal_type: Mapped[CooperativeWithdrawalType] = mapped_column(
        SQLAEnum(CooperativeWithdrawalType, name="cooperative_withdrawal_type"),
        nullable=False,
    )
    status: Mapped[CooperativeWithdrawalStatus] = mapped_column(
        SQLAEnum(CooperativeWithdrawalStatus, name="cooperative_withdrawal_status"),
        nullable=False,
        server_default=text("'DRAFT'"),
        index=True,
    )

    requested_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    approved_amount: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 2), nullable=True)

    available_contribution_balance_snapshot: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 2), nullable=True)
    outstanding_loan_balance_snapshot: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 2), nullable=True)

    requested_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    notice_date: Mapped[Optional[datetime.date]] = mapped_column(Date, nullable=True)

    is_eligible: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    eligibility_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    submitted_by_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    approved_by_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    approved_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    paid_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    payout_reference: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    payout_wallet_tx_id: Mapped[Optional[int]] = mapped_column(ForeignKey("cooperative_wallet_transactions.id", ondelete="SET NULL"), nullable=True)

    program: Mapped["CooperativeProgram"] = relationship(back_populates="withdrawals")
    contributor: Mapped["CooperativeContributor"] = relationship(back_populates="withdrawals")
    request: Mapped[Optional["CooperativeRequest"]] = relationship(back_populates="withdrawal_request", foreign_keys=[request_id], uselist=False)
    submitted_by_user: Mapped[Optional["User"]] = relationship(foreign_keys=[submitted_by_user_id])
    approved_by_user: Mapped[Optional["User"]] = relationship(foreign_keys=[approved_by_user_id])
    payout_wallet_tx: Mapped[Optional["CooperativeWalletTransaction"]] = relationship(foreign_keys=[payout_wallet_tx_id])


# ============================================================================
# FINANCE / INCOME / EXPENSES
# ============================================================================


class CooperativeIncomeTransaction(BaseTable):
    __tablename__ = "cooperative_income_transactions"

    program_id: Mapped[int] = mapped_column(ForeignKey("cooperative_programs.id", ondelete="CASCADE"), nullable=False, index=True)
    source_type: Mapped[CooperativeIncomeSourceType] = mapped_column(
        SQLAEnum(CooperativeIncomeSourceType, name="cooperative_income_source_type"),
        nullable=False,
        index=True,
    )

    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    currency_id: Mapped[Optional[int]] = mapped_column(ForeignKey("currencies.id", ondelete="SET NULL"), nullable=True)

    transaction_date: Mapped[datetime.date] = mapped_column(Date, nullable=False, index=True)
    reference: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    verification_status: Mapped[Optional[CooperativeVerificationStatus]] = mapped_column(
        SQLAEnum(CooperativeVerificationStatus, name="cooperative_income_verification_status"),
        nullable=True,
    )
    verified_by_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    verified_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    created_by_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    contribution_id: Mapped[Optional[int]] = mapped_column(ForeignKey("cooperative_contributions.id", ondelete="SET NULL"), nullable=True)
    loan_id: Mapped[Optional[int]] = mapped_column(ForeignKey("cooperative_loans.id", ondelete="SET NULL"), nullable=True)

    program: Mapped["CooperativeProgram"] = relationship(back_populates="income_transactions")
    currency: Mapped[Optional["Currency"]] = relationship()
    verified_by_user: Mapped[Optional["User"]] = relationship(foreign_keys=[verified_by_user_id])
    created_by_user: Mapped[Optional["User"]] = relationship(foreign_keys=[created_by_user_id])


class CooperativeExpenseCategory(BaseTable):
    __tablename__ = "cooperative_expense_categories"

    program_id: Mapped[int] = mapped_column(ForeignKey("cooperative_programs.id", ondelete="CASCADE"), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(50), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    __table_args__ = (
        UniqueConstraint("program_id", "code", name="uq_coop_expense_category_program_code"),
        UniqueConstraint("program_id", "name", name="uq_coop_expense_category_program_name"),
    )

    program: Mapped["CooperativeProgram"] = relationship(back_populates="expense_categories")
    expenses: Mapped[List["CooperativeExpense"]] = relationship(back_populates="category")


class CooperativeExpense(BaseTable):
    __tablename__ = "cooperative_expenses"

    program_id: Mapped[int] = mapped_column(ForeignKey("cooperative_programs.id", ondelete="CASCADE"), nullable=False, index=True)
    request_id: Mapped[Optional[int]] = mapped_column(ForeignKey("cooperative_requests.id", ondelete="SET NULL"), nullable=True, unique=True, index=True)

    expense_source: Mapped[CooperativeExpenseSource] = mapped_column(
        SQLAEnum(CooperativeExpenseSource, name="cooperative_expense_source"),
        nullable=False,
        server_default=text("'DIRECT'"),
        index=True,
    )

    category_id: Mapped[Optional[int]] = mapped_column(ForeignKey("cooperative_expense_categories.id", ondelete="SET NULL"), nullable=True, index=True)

    status: Mapped[CooperativeExpenseStatus] = mapped_column(
        SQLAEnum(CooperativeExpenseStatus, name="cooperative_expense_status"),
        nullable=False,
        server_default=text("'DRAFT'"),
        index=True,
    )

    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    currency_id: Mapped[Optional[int]] = mapped_column(ForeignKey("currencies.id", ondelete="SET NULL"), nullable=True, index=True)

    expense_date: Mapped[datetime.date] = mapped_column(Date, nullable=False, index=True)
    vendor_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    receipt_document_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    posted_wallet_tx_id: Mapped[Optional[int]] = mapped_column(ForeignKey("cooperative_wallet_transactions.id", ondelete="SET NULL"), nullable=True, unique=True, index=True)

    created_by_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    posted_by_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    posted_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_coop_expense_amount_positive"),
    )

    program: Mapped["CooperativeProgram"] = relationship(back_populates="expenses")
    category: Mapped[Optional["CooperativeExpenseCategory"]] = relationship(back_populates="expenses")
    request: Mapped[Optional["CooperativeRequest"]] = relationship(back_populates="expense", uselist=False, foreign_keys=[request_id])
    currency: Mapped[Optional["Currency"]] = relationship()
    posted_wallet_tx: Mapped[Optional["CooperativeWalletTransaction"]] = relationship(foreign_keys=[posted_wallet_tx_id])
    created_by_user: Mapped[Optional["User"]] = relationship(foreign_keys=[created_by_user_id])
    posted_by_user: Mapped[Optional["User"]] = relationship(foreign_keys=[posted_by_user_id])


# ============================================================================
# LOANS
# ============================================================================


class CooperativeLoan(BaseTable):
    __tablename__ = "cooperative_loans"

    program_id: Mapped[int] = mapped_column(ForeignKey("cooperative_programs.id", ondelete="CASCADE"), nullable=False, index=True)
    request_id: Mapped[Optional[int]] = mapped_column(ForeignKey("cooperative_requests.id", ondelete="SET NULL"), nullable=True, unique=True, index=True)

    loan_type_id: Mapped[Optional[int]] = mapped_column(ForeignKey("cooperative_loan_types.id", ondelete="SET NULL"), nullable=True, index=True)

    borrower_type: Mapped[CooperativeLoanBorrowerType] = mapped_column(
        SQLAEnum(CooperativeLoanBorrowerType, name="cooperative_loan_borrower_type"),
        nullable=False,
    )

    borrower_contributor_id: Mapped[Optional[int]] = mapped_column(ForeignKey("cooperative_contributors.id", ondelete="SET NULL"), nullable=True)

    borrower_full_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    borrower_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    borrower_phone: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    borrower_member_type_snapshot: Mapped[Optional[CooperativeMemberType]] = mapped_column(
        SQLAEnum(CooperativeMemberType, name="cooperative_loan_member_type_snapshot"),
        nullable=True,
    )
    borrower_membership_class_snapshot: Mapped[Optional[CooperativeMembershipClass]] = mapped_column(
        SQLAEnum(CooperativeMembershipClass, name="cooperative_loan_membership_class_snapshot"),
        nullable=True,
    )

    currency_id: Mapped[Optional[int]] = mapped_column(ForeignKey("currencies.id", ondelete="SET NULL"), nullable=True)

    amount_requested: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    approved_amount: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 2), nullable=True)
    purpose: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    tenure_months: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    status: Mapped[CooperativeLoanStatus] = mapped_column(
        SQLAEnum(CooperativeLoanStatus, name="cooperative_loan_status"),
        nullable=False,
        server_default=text("'DRAFT'"),
        index=True,
    )

    interest_rate: Mapped[Optional[Decimal]] = mapped_column(Numeric(10, 6), nullable=True)
    processing_fee_amount: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 2), nullable=True)
    total_payable: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 2), nullable=True)
    installment_amount: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 2), nullable=True)

    is_material_loan: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    vendor_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    vendor_contact: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    vendor_bank_account_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    vendor_bank_account_number: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    vendor_bank_id: Mapped[Optional[int]] = mapped_column(ForeignKey("banks.id", ondelete="SET NULL"), nullable=True)
    vendor_invoice_document_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    vendor_quote_document_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    borrower_total_contributions_snapshot: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 2), nullable=True)

    guarantors_required: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    required_guarantors_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    guarantor_requirement_reason: Mapped[CooperativeLoanGuarantorRequirementReason] = mapped_column(
        SQLAEnum(CooperativeLoanGuarantorRequirementReason, name="cooperative_loan_guarantor_requirement_reason"),
        nullable=False,
        server_default=text("'NOT_REQUIRED'"),
    )
    guarantor_requirement_evaluated_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    requires_employee_non_member_verification: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    employee_non_member_verified_by_user_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    employee_non_member_verified_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    submitted_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    submitted_by_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    disbursed_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    disbursed_by_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    disbursement_reference: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "(tenure_months IS NULL) OR (tenure_months BETWEEN 1 AND 12)",
            name="ck_coop_loan_tenure_months_range",
        ),
        CheckConstraint("required_guarantors_count IN (0, 2)", name="ck_coop_loan_required_guarantors_count_allowed"),
        CheckConstraint(
            "(guarantors_required = false AND required_guarantors_count = 0) OR "
            "(guarantors_required = true AND required_guarantors_count = 2)",
            name="ck_coop_loan_guarantor_flag_count_consistency",
        ),
    )

    program: Mapped["CooperativeProgram"] = relationship(back_populates="loans")
    request: Mapped[Optional["CooperativeRequest"]] = relationship(back_populates="loan", uselist=False, foreign_keys=[request_id])
    loan_type: Mapped[Optional["CooperativeLoanType"]] = relationship(back_populates="loans")
    currency: Mapped[Optional["Currency"]] = relationship()
    vendor_bank: Mapped[Optional["Bank"]] = relationship(foreign_keys=[vendor_bank_id])

    borrower_contributor: Mapped[Optional["CooperativeContributor"]] = relationship(
        back_populates="loans_as_borrower",
        foreign_keys=[borrower_contributor_id],
    )
    submitted_by_user: Mapped[Optional["User"]] = relationship(foreign_keys=[submitted_by_user_id])
    disbursed_by_user: Mapped[Optional["User"]] = relationship(foreign_keys=[disbursed_by_user_id])
    employee_non_member_verified_by_user: Mapped[Optional["User"]] = relationship(
        foreign_keys=[employee_non_member_verified_by_user_id]
    )

    guarantors: Mapped[List["CooperativeLoanGuarantor"]] = relationship(
        back_populates="loan",
        cascade="all, delete-orphan",
        order_by="CooperativeLoanGuarantor.guarantor_no",
    )
    computation: Mapped[Optional["CooperativeLoanComputation"]] = relationship(
        back_populates="loan",
        uselist=False,
        cascade="all, delete-orphan",
    )
    repayment_schedule: Mapped[List["CooperativeLoanRepaymentSchedule"]] = relationship(
        back_populates="loan",
        cascade="all, delete-orphan",
    )
    repayments: Mapped[List["CooperativeLoanRepayment"]] = relationship(
        back_populates="loan",
        cascade="all, delete-orphan",
    )
    events: Mapped[List["CooperativeLoanEvent"]] = relationship(
        back_populates="loan",
        cascade="all, delete-orphan",
    )
    committee_decisions: Mapped[List["CooperativeLoanCommitteeDecision"]] = relationship(
        back_populates="loan",
        cascade="all, delete-orphan",
    )


class CooperativeLoanGuarantor(BaseTable):
    __tablename__ = "cooperative_loan_guarantors"

    loan_id: Mapped[int] = mapped_column(ForeignKey("cooperative_loans.id", ondelete="CASCADE"), nullable=False, index=True)
    guarantor_no: Mapped[int] = mapped_column(Integer, nullable=False)
    guarantor_contributor_id: Mapped[int] = mapped_column(
        ForeignKey("cooperative_contributors.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    status: Mapped[CooperativeLoanGuarantorStatus] = mapped_column(
        SQLAEnum(CooperativeLoanGuarantorStatus, name="cooperative_loan_guarantor_status"),
        nullable=False,
        server_default=text("'PENDING'"),
        index=True,
    )

    guarantor_membership_class_snapshot: Mapped[Optional[CooperativeMembershipClass]] = mapped_column(
        SQLAEnum(CooperativeMembershipClass, name="cooperative_guarantor_membership_class_snapshot"),
        nullable=True,
    )
    guarantor_wallet_balance_snapshot: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 2), nullable=True)

    assigned_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    assigned_by_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    responded_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    response_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    approved_by_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    replaced_by_guarantor_id: Mapped[Optional[int]] = mapped_column(ForeignKey("cooperative_contributors.id", ondelete="SET NULL"), nullable=True)

    __table_args__ = (
        CheckConstraint("guarantor_no IN (1, 2)", name="ck_coop_loan_guarantor_no_range"),
        UniqueConstraint("loan_id", "guarantor_no", name="uq_coop_loan_guarantor_slot"),
        UniqueConstraint("loan_id", "guarantor_contributor_id", name="uq_coop_loan_guarantor_unique_contributor"),
    )

    loan: Mapped["CooperativeLoan"] = relationship(back_populates="guarantors")
    guarantor_contributor: Mapped["CooperativeContributor"] = relationship(
        back_populates="guarantor_records",
        foreign_keys=[guarantor_contributor_id],
    )
    assigned_by_user: Mapped[Optional["User"]] = relationship(foreign_keys=[assigned_by_user_id])
    approved_by_user: Mapped[Optional["User"]] = relationship(foreign_keys=[approved_by_user_id])
    replaced_by_guarantor: Mapped[Optional["CooperativeContributor"]] = relationship(foreign_keys=[replaced_by_guarantor_id])


class CooperativeLoanCommitteeDecision(BaseTable):
    __tablename__ = "cooperative_loan_committee_decisions"

    loan_id: Mapped[int] = mapped_column(ForeignKey("cooperative_loans.id", ondelete="CASCADE"), nullable=False, index=True)
    decided_by_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    decision: Mapped[CooperativeLoanDecision] = mapped_column(
        SQLAEnum(CooperativeLoanDecision, name="cooperative_loan_decision"),
        nullable=False,
    )
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    decided_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    loan: Mapped["CooperativeLoan"] = relationship(back_populates="committee_decisions")
    decided_by_user: Mapped[Optional["User"]] = relationship(foreign_keys=[decided_by_user_id])


class CooperativeLoanComputation(BaseTable):
    __tablename__ = "cooperative_loan_computations"

    loan_id: Mapped[int] = mapped_column(ForeignKey("cooperative_loans.id", ondelete="CASCADE"), nullable=False, unique=True)
    computed_by_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    computed_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    principal: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    interest_rate: Mapped[Decimal] = mapped_column(Numeric(10, 6), nullable=False)
    interest_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    total_payable: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)

    tenure_months: Mapped[int] = mapped_column(Integer, nullable=False)
    installment_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)

    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    __table_args__ = (
        CheckConstraint("tenure_months BETWEEN 1 AND 12", name="ck_coop_loan_computation_tenure_months_range"),
    )

    loan: Mapped["CooperativeLoan"] = relationship(back_populates="computation")
    computed_by_user: Mapped[Optional["User"]] = relationship(foreign_keys=[computed_by_user_id])


class CooperativeLoanRepaymentSchedule(BaseTable):
    __tablename__ = "cooperative_loan_repayment_schedules"

    loan_id: Mapped[int] = mapped_column(ForeignKey("cooperative_loans.id", ondelete="CASCADE"), nullable=False, index=True)

    installment_no: Mapped[int] = mapped_column(Integer, nullable=False)
    due_date: Mapped[datetime.date] = mapped_column(Date, nullable=False)
    amount_due: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)

    amount_paid: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, server_default=text("0"))
    status: Mapped[CooperativeRepaymentStatus] = mapped_column(
        SQLAEnum(CooperativeRepaymentStatus, name="cooperative_repayment_status"),
        nullable=False,
        server_default=text("'PENDING'"),
    )

    paid_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    __table_args__ = (
        UniqueConstraint("loan_id", "installment_no", name="uq_coop_loan_schedule_installment"),
    )

    loan: Mapped["CooperativeLoan"] = relationship(back_populates="repayment_schedule")


class CooperativeLoanRepayment(BaseTable):
    __tablename__ = "cooperative_loan_repayments"

    loan_id: Mapped[int] = mapped_column(ForeignKey("cooperative_loans.id", ondelete="CASCADE"), nullable=False, index=True)
    schedule_id: Mapped[Optional[int]] = mapped_column(ForeignKey("cooperative_loan_repayment_schedules.id", ondelete="SET NULL"), nullable=True)

    amount_paid: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    paid_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now(), index=True)

    payment_reference: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    evidence_s3_key: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    repayment_source: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    batch_reference: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, index=True)
    bulk_upload_reference: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, index=True)

    recorded_by_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    verified_by_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    verified_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    loan: Mapped["CooperativeLoan"] = relationship(back_populates="repayments")
    schedule: Mapped[Optional["CooperativeLoanRepaymentSchedule"]] = relationship()
    recorded_by_user: Mapped[Optional["User"]] = relationship(foreign_keys=[recorded_by_user_id])
    verified_by_user: Mapped[Optional["User"]] = relationship(foreign_keys=[verified_by_user_id])


class CooperativeLoanEvent(BaseTable):
    __tablename__ = "cooperative_loan_events"

    loan_id: Mapped[int] = mapped_column(ForeignKey("cooperative_loans.id", ondelete="CASCADE"), nullable=False, index=True)

    from_status: Mapped[Optional[CooperativeLoanStatus]] = mapped_column(
        SQLAEnum(CooperativeLoanStatus, name="cooperative_loan_status_from"),
        nullable=True,
    )
    to_status: Mapped[CooperativeLoanStatus] = mapped_column(
        SQLAEnum(CooperativeLoanStatus, name="cooperative_loan_status_to"),
        nullable=False,
    )

    action: Mapped[str] = mapped_column(String(100), nullable=False)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    acted_by_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    acted_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    loan: Mapped["CooperativeLoan"] = relationship(back_populates="events")
    acted_by_user: Mapped[Optional["User"]] = relationship(foreign_keys=[acted_by_user_id])


# ============================================================================
# REVENUE / DIVIDENDS / PROFIT SHARING
# ============================================================================


class CooperativeRevenueEvent(BaseTable):
    __tablename__ = "cooperative_revenue_events"

    program_id: Mapped[int] = mapped_column(ForeignKey("cooperative_programs.id", ondelete="CASCADE"), nullable=False, index=True)

    revenue_type: Mapped[CooperativeRevenueType] = mapped_column(
        SQLAEnum(CooperativeRevenueType, name="cooperative_revenue_type"),
        nullable=False,
    )
    currency_id: Mapped[Optional[int]] = mapped_column(ForeignKey("currencies.id", ondelete="SET NULL"), nullable=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)

    event_date: Mapped[datetime.date] = mapped_column(Date, nullable=False, index=True)
    reference: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    program: Mapped["CooperativeProgram"] = relationship(back_populates="revenue_events")
    currency: Mapped[Optional["Currency"]] = relationship()


class CooperativeDividendRun(BaseTable):
    __tablename__ = "cooperative_dividend_runs"

    program_id: Mapped[int] = mapped_column(ForeignKey("cooperative_programs.id", ondelete="CASCADE"), nullable=False, index=True)

    period_start: Mapped[datetime.date] = mapped_column(Date, nullable=False)
    period_end: Mapped[datetime.date] = mapped_column(Date, nullable=False)

    status: Mapped[CooperativeDividendRunStatus] = mapped_column(
        SQLAEnum(CooperativeDividendRunStatus, name="cooperative_dividend_run_status"),
        nullable=False,
        server_default=text("'DRAFT'"),
        index=True,
    )

    currency_id: Mapped[Optional[int]] = mapped_column(ForeignKey("currencies.id", ondelete="SET NULL"), nullable=True)

    total_contributions_basis: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 2), nullable=True)
    total_income: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 2), nullable=True)
    total_expenses: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 2), nullable=True)
    net_surplus: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 2), nullable=True)
    distributable_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)

    prepared_by_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    posted_by_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    posted_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    program: Mapped["CooperativeProgram"] = relationship(back_populates="dividend_runs")
    allocations: Mapped[List["CooperativeDividendAllocation"]] = relationship(back_populates="run", cascade="all, delete-orphan")
    prepared_by_user: Mapped[Optional["User"]] = relationship(foreign_keys=[prepared_by_user_id])
    posted_by_user: Mapped[Optional["User"]] = relationship(foreign_keys=[posted_by_user_id])


class CooperativeDividendAllocation(BaseTable):
    __tablename__ = "cooperative_dividend_allocations"

    run_id: Mapped[int] = mapped_column(ForeignKey("cooperative_dividend_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    contributor_id: Mapped[int] = mapped_column(ForeignKey("cooperative_contributors.id", ondelete="CASCADE"), nullable=False, index=True)

    contribution_weight: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False, server_default=text("0"))
    contribution_amount_basis: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, server_default=text("0"))
    dividend_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, server_default=text("0"))

    payout_option: Mapped[CooperativeDividendPayoutOption] = mapped_column(
        SQLAEnum(CooperativeDividendPayoutOption, name="cooperative_dividend_payout_option"),
        nullable=False,
    )
    posted_wallet_tx_id: Mapped[Optional[int]] = mapped_column(ForeignKey("cooperative_wallet_transactions.id", ondelete="SET NULL"), nullable=True)

    __table_args__ = (
        UniqueConstraint("run_id", "contributor_id", name="uq_coop_dividend_allocation_run_contributor"),
    )

    run: Mapped["CooperativeDividendRun"] = relationship(back_populates="allocations")
    contributor: Mapped["CooperativeContributor"] = relationship()
    posted_wallet_tx: Mapped[Optional["CooperativeWalletTransaction"]] = relationship()


class CooperativeProfitDistributionRun(BaseTable):
    __tablename__ = "cooperative_profit_distribution_runs"

    program_id: Mapped[int] = mapped_column(ForeignKey("cooperative_programs.id", ondelete="CASCADE"), nullable=False, index=True)

    period_start: Mapped[datetime.date] = mapped_column(Date, nullable=False)
    period_end: Mapped[datetime.date] = mapped_column(Date, nullable=False)

    currency_id: Mapped[Optional[int]] = mapped_column(ForeignKey("currencies.id", ondelete="SET NULL"), nullable=True)

    total_contributions: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 2), nullable=True)
    total_revenue: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 2), nullable=True)
    total_profit: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 2), nullable=True)
    distributable_profit: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)

    status: Mapped[CooperativeDistributionStatus] = mapped_column(
        SQLAEnum(CooperativeDistributionStatus, name="cooperative_distribution_status"),
        nullable=False,
        server_default=text("'DRAFT'"),
    )

    prepared_by_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    posted_by_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    posted_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    program: Mapped["CooperativeProgram"] = relationship(back_populates="profit_distribution_runs")
    currency: Mapped[Optional["Currency"]] = relationship()
    prepared_by_user: Mapped[Optional["User"]] = relationship(foreign_keys=[prepared_by_user_id])
    posted_by_user: Mapped[Optional["User"]] = relationship(foreign_keys=[posted_by_user_id])

    lines: Mapped[List["CooperativeProfitDistributionLine"]] = relationship(back_populates="run", cascade="all, delete-orphan")


class CooperativeProfitDistributionLine(BaseTable):
    __tablename__ = "cooperative_profit_distribution_lines"

    run_id: Mapped[int] = mapped_column(ForeignKey("cooperative_profit_distribution_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    contributor_id: Mapped[int] = mapped_column(ForeignKey("cooperative_contributors.id", ondelete="CASCADE"), nullable=False, index=True)

    contribution_weight: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False, server_default=text("0"))
    contributed_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, server_default=text("0"))
    profit_share_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, server_default=text("0"))

    posted_wallet_tx_id: Mapped[Optional[int]] = mapped_column(ForeignKey("cooperative_wallet_transactions.id", ondelete="SET NULL"), nullable=True)

    __table_args__ = (
        UniqueConstraint("run_id", "contributor_id", name="uq_coop_profit_distribution_run_contributor"),
    )

    run: Mapped["CooperativeProfitDistributionRun"] = relationship(back_populates="lines")
    contributor: Mapped["CooperativeContributor"] = relationship()
    posted_wallet_tx: Mapped[Optional["CooperativeWalletTransaction"]] = relationship()


# ============================================================================
# NOTIFICATIONS
# ============================================================================


class CooperativeNotification(BaseTable):
    __tablename__ = "cooperative_notifications"

    program_id: Mapped[int] = mapped_column(
        ForeignKey("cooperative_programs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    contributor_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("cooperative_contributors.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    user_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    channel: Mapped[CooperativeNotificationChannel] = mapped_column(
        SQLAEnum(CooperativeNotificationChannel, name="cooperative_notification_channel"),
        nullable=False,
    )
    status: Mapped[CooperativeNotificationStatus] = mapped_column(
        SQLAEnum(CooperativeNotificationStatus, name="cooperative_notification_status"),
        nullable=False,
        server_default=text("'PENDING'"),
    )

    subject: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    message: Mapped[str] = mapped_column(Text, nullable=False)

    reference_table: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    reference_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    scheduled_at: Mapped[Optional[datetime.datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    sent_at: Mapped[Optional[datetime.datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    read_at: Mapped[Optional[datetime.datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    program: Mapped["CooperativeProgram"] = relationship(back_populates="notifications")
    contributor: Mapped[Optional["CooperativeContributor"]] = relationship(
        back_populates="notifications"
    )
    user: Mapped[Optional["User"]] = relationship()


# ============================================================================
# CONTRIBUTION PAYMENT INTENT / GATEWAY
# ============================================================================


class CooperativeContributionPayment(BaseTable):
    __tablename__ = "cooperative_contribution_payments"

    program_id: Mapped[int] = mapped_column(
        ForeignKey("cooperative_programs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    contributor_id: Mapped[int] = mapped_column(
        ForeignKey("cooperative_contributors.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    contribution_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("cooperative_contributions.id", ondelete="SET NULL"),
        nullable=True,
        unique=True,
        index=True,
    )

    gateway: Mapped[CooperativePaymentGateway] = mapped_column(
        SQLAEnum(CooperativePaymentGateway, name="cooperative_payment_gateway"),
        nullable=False,
        server_default=text("'PAYSTACK'"),
        index=True,
    )

    reference: Mapped[str] = mapped_column(String(120), nullable=False, unique=True, index=True)
    access_code: Mapped[Optional[str]] = mapped_column(String(120), nullable=True, index=True)
    authorization_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    gateway_customer_code: Mapped[Optional[str]] = mapped_column(
        String(120), nullable=True, index=True
    )

    source: Mapped[CooperativeContributionSource] = mapped_column(
        SQLAEnum(CooperativeContributionSource, name="cooperative_contribution_payment_source"),
        nullable=False,
        server_default=text("'PAYMENT_GATEWAY'"),
        index=True,
    )

    status: Mapped[CooperativeContributionPaymentStatus] = mapped_column(
        SQLAEnum(
            CooperativeContributionPaymentStatus,
            name="cooperative_contribution_payment_status",
        ),
        nullable=False,
        server_default=text("'INITIALIZED'"),
        index=True,
    )

    currency_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("currencies.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    amount_paid: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 2), nullable=True)
    gateway_amount_paid_subunit: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)

    period_start: Mapped[datetime.date] = mapped_column(Date, nullable=False, index=True)
    period_end: Mapped[Optional[datetime.date]] = mapped_column(Date, nullable=True)
    payment_date: Mapped[Optional[datetime.date]] = mapped_column(Date, nullable=True)

    evidence_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    payer_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, index=True)
    payer_phone: Mapped[Optional[str]] = mapped_column(String(50), nullable=True, index=True)

    gateway_status: Mapped[Optional[str]] = mapped_column(String(80), nullable=True, index=True)

    paid_at: Mapped[Optional[datetime.datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    initialized_at: Mapped[Optional[datetime.datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    verification_attempted_at: Mapped[Optional[datetime.datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    verified_at: Mapped[Optional[datetime.datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    webhook_received_at: Mapped[Optional[datetime.datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    callback_received_at: Mapped[Optional[datetime.datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    gateway_response_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    initialization_payload_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    metadata_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)

    failure_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_by_user_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    fulfilled_by_user_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_coop_contribution_payment_amount_positive"),
        CheckConstraint(
            "(amount_paid IS NULL) OR (amount_paid > 0)",
            name="ck_coop_contribution_payment_amount_paid_positive",
        ),
    )

    program: Mapped["CooperativeProgram"] = relationship()
    contributor: Mapped["CooperativeContributor"] = relationship()
    contribution: Mapped[Optional["CooperativeContribution"]] = relationship(
        back_populates="payment_record",
        foreign_keys=[contribution_id],
    )
    currency: Mapped[Optional["Currency"]] = relationship()
    created_by_user: Mapped[Optional["User"]] = relationship(foreign_keys=[created_by_user_id])
    fulfilled_by_user: Mapped[Optional["User"]] = relationship(
        foreign_keys=[fulfilled_by_user_id]
    )


__all__ = [
    "Base",
    "BaseTable",
    "AuditLog",
    "User",
    "Role",
    "UserRoleAssociation",
    "Bank",
    "Currency",
    "CooperativeProgram",
    "CooperativeContributor",
    "CooperativeContributorBankAccount",
    "CooperativeContributorNextOfKin",
    "CooperativeLoanType",
    "CooperativeContributorAccessToken",
    "CooperativeRequest",
    "CooperativeRequestApprovalFlow",
    "CooperativeRequestApprovalStep",
    "CooperativeRequestApprovalStepAssignee",
    "CooperativeRequestWorkflow",
    "CooperativeRequestActionLog",
    "CooperativeRequestDocument",
    "CooperativeWalletTransaction",
    "CooperativeContribution",
    "CooperativePaymentVerification",
    "CooperativeMemberLedgerEntry",
    "CooperativeWithdrawalRequest",
    "CooperativeIncomeTransaction",
    "CooperativeExpenseCategory",
    "CooperativeExpense",
    "CooperativeLoan",
    "CooperativeLoanGuarantor",
    "CooperativeLoanCommitteeDecision",
    "CooperativeLoanComputation",
    "CooperativeLoanRepaymentSchedule",
    "CooperativeLoanRepayment",
    "CooperativeLoanEvent",
    "CooperativeRevenueEvent",
    "CooperativeDividendRun",
    "CooperativeDividendAllocation",
    "CooperativeProfitDistributionRun",
    "CooperativeProfitDistributionLine",
    "CooperativeNotification",
    "CooperativeContributionPayment",
]