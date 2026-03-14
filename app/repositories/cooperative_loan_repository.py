from __future__ import annotations

"""
repositories/cooperative_loan_repository.py

Repository layer for the Cooperative Loan Management module.

Purpose
-------
This repository is the primary domain orchestrator for cooperative loans. It
coordinates:
- loan draft creation and editing
- borrower validation
- guarantor determination and assignment
- committee decision recording
- loan computation
- repayment schedule generation
- repayment posting
- employee non-member verification
- loan lifecycle events
- synchronization with the generic cooperative request approval workflow

Relationship with the generic workflow engine
---------------------------------------------
This repository does NOT implement a separate loan-only approval engine.
Instead, it delegates approval routing and workflow progression to the shared
utility in `utils/cooperative_workflow_utils.py`.

That shared utility is responsible for:
- resolving applicable approval flow
- submitting a request into workflow
- approving / rejecting / returning current step
- logging generic workflow actions
- building approval details

This repository remains responsible for:
- preparing the loan data before submission
- translating generic workflow outcomes into loan-specific statuses
- maintaining loan-domain tables such as guarantors, committee decisions,
  computations, schedules, repayments, and events

Support for requester-proposed repayment plan
---------------------------------------------
The requester is expected to propose a repayment arrangement that is convenient
for them, but that proposed arrangement is still subject to review and approval.

Because the current `CooperativeLoan` ORM model does not yet contain a dedicated
JSON column or separate repayment-plan table for the structured requester plan,
this repository currently persists the proposed repayment plan by embedding it
inside the linked `CooperativeRequest.description` in a tagged text format.

This gives approvers visibility into the requester's preferred repayment
arrangement without forcing an immediate schema change.

If you later add a dedicated database field such as:
- requested_repayment_plan_json JSONB
or a normalized child table,
the helper methods `_serialize_requested_repayment_plan_for_request_description`
and `_apply_request_metadata_to_response` can be refactored cleanly.
"""

import calendar
import json
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy.orm import Session, joinedload, selectinload

from app.models.all_models import (
    Bank,
    CooperativeApprovalStepRole,
    CooperativeApprovalWorkflowStatus,
    CooperativeContributor,
    CooperativeLoan,
    CooperativeLoanBorrowerType,
    CooperativeLoanCommitteeDecision,
    CooperativeLoanComputation,
    CooperativeLoanDecision,
    CooperativeLoanEvent,
    CooperativeLoanGuarantor,
    CooperativeLoanGuarantorRequirementReason,
    CooperativeLoanGuarantorStatus,
    CooperativeLoanRepayment,
    CooperativeLoanRepaymentSchedule,
    CooperativeLoanStatus,
    CooperativeLoanType,
    CooperativeMemberStatus,
    CooperativeMembershipClass,
    CooperativeProgram,
    CooperativeRepaymentStatus,
    CooperativeRequest,
    CooperativeRequestStatus,
    CooperativeRequestType,
    Currency,
    User,
)
from app.utils.cooperative_workflow_utils import (
    WorkflowActor,
    add_workflow_comment,
    approve_current_step,
    assert_request_is_actionable,
    build_cooperative_approval_details,
    reject_current_step,
    return_current_step_for_correction,
    submit_request_to_workflow,
)

# -----------------------------------------------------------------------------
# Decimal precision helpers
# -----------------------------------------------------------------------------
# Money values are normalized to 2 decimal places while rates are normalized to
# 6 decimal places for consistency.
TWOPLACES = Decimal("0.01")
SIXPLACES = Decimal("0.000001")

# -----------------------------------------------------------------------------
# Tagged block markers used to embed request-level metadata inside the linked
# CooperativeRequest.description until a dedicated JSON column/table exists.
# -----------------------------------------------------------------------------
REQUESTED_REPAYMENT_PLAN_TAG = "[REQUESTED_REPAYMENT_PLAN_JSON]"


def _now() -> datetime:
    """
    Return the current UTC timestamp.

    This is kept as a helper so time behavior can be centralized later if you
    standardize on a dedicated timezone utility.
    """
    return datetime.utcnow()


def _quantize_money(value: Decimal) -> Decimal:
    """
    Normalize a money-like value to 2 decimal places.
    """
    return Decimal(value).quantize(TWOPLACES, rounding=ROUND_HALF_UP)


def _quantize_rate(value: Decimal) -> Decimal:
    """
    Normalize a rate-like value to 6 decimal places.
    """
    return Decimal(value).quantize(SIXPLACES, rounding=ROUND_HALF_UP)


def _add_months(start: date, months: int) -> date:
    """
    Add calendar months to a date while preserving a valid day of month.

    Example:
    - January 31 + 1 month -> February 28/29
    """
    month = start.month - 1 + months
    year = start.year + month // 12
    month = month % 12 + 1
    day = min(start.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


@dataclass
class LoanComputationResult:
    """
    Structured result object for loan computation.

    This keeps the computation stage explicit and avoids passing around loosely
    typed dictionaries.
    """

    principal: Decimal
    interest_rate: Decimal
    interest_amount: Decimal
    processing_fee_amount: Decimal
    total_payable: Decimal
    tenure_months: int
    installment_amount: Decimal


class CooperativeLoanRepository:
    """
    Repository for loan-domain orchestration.

    Responsibilities
    ----------------
    1. Manage the `CooperativeLoan` record itself.
    2. Create and maintain the linked generic `CooperativeRequest`.
    3. Delegate workflow routing/actions to the generic workflow utility.
    4. Synchronize generic workflow outcomes back into loan-specific statuses.
    5. Manage guarantors, committee decisions, computations, schedules,
       repayments, and events.
    """

    def __init__(self, db: Session):
        """
        Initialize the repository with a request-scoped SQLAlchemy session.
        """
        self.db = db

    # =========================================================================
    # Query / loader helpers
    # =========================================================================

    def _base_query(self):
        """
        Build the common eager-loading query for loan reads.

        Why eager loading is used
        -------------------------
        Loan detail endpoints usually need related records such as:
        - linked request
        - borrower contributor
        - guarantors
        - committee decisions
        - computation
        - repayment schedule
        - repayments
        - event history

        Centralizing this loading strategy keeps query behavior consistent.
        """
        return (
            self.db.query(CooperativeLoan)
            .options(
                joinedload(CooperativeLoan.request),
                joinedload(CooperativeLoan.loan_type),
                joinedload(CooperativeLoan.program),
                joinedload(CooperativeLoan.borrower_contributor).joinedload(
                    CooperativeContributor.user
                ),
                selectinload(CooperativeLoan.guarantors)
                .joinedload(CooperativeLoanGuarantor.guarantor_contributor)
                .joinedload(CooperativeContributor.user),
                selectinload(CooperativeLoan.committee_decisions),
                joinedload(CooperativeLoan.computation),
                selectinload(CooperativeLoan.repayment_schedule),
                selectinload(CooperativeLoan.repayments),
                selectinload(CooperativeLoan.events),
            )
        )

    def get_by_id(self, loan_id: int) -> CooperativeLoan:
        """
        Fetch a single loan by id.

        Raises
        ------
        HTTP 404 if the loan does not exist.
        """
        loan = self._base_query().filter(CooperativeLoan.id == loan_id).first()
        if not loan:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Cooperative loan not found.",
            )

        # Enrich the ORM object with request-level metadata such as the
        # requester's proposed repayment plan. This is attached dynamically so
        # response schemas can serialize it even though the ORM model does not
        # expose a dedicated column yet.
        self._apply_request_metadata_to_response(loan)

        return loan

    def list(
        self,
        *,
        program_id: Optional[int] = None,
        borrower_contributor_id: Optional[int] = None,
        status_value: Optional[CooperativeLoanStatus] = None,
        skip: int = 0,
        limit: int = 100,
    ) -> List[CooperativeLoan]:
        """
        List loans with optional filters.

        Supported filters
        -----------------
        - program_id
        - borrower_contributor_id
        - status_value
        """
        query = self._base_query()

        if program_id is not None:
            query = query.filter(CooperativeLoan.program_id == program_id)

        if borrower_contributor_id is not None:
            query = query.filter(
                CooperativeLoan.borrower_contributor_id == borrower_contributor_id
            )

        if status_value is not None:
            query = query.filter(CooperativeLoan.status == status_value)

        rows = (
            query.order_by(CooperativeLoan.id.desc())
            .offset(skip)
            .limit(limit)
            .all()
        )

        for loan in rows:
            self._apply_request_metadata_to_response(loan)

        return rows

    # =========================================================================
    # Request metadata / requester repayment plan helpers
    # =========================================================================

    def _serialize_requested_repayment_plan_for_request_description(
        self,
        *,
        original_description: Optional[str],
        requested_repayment_plan: Optional[Any],
    ) -> Optional[str]:
        """
        Embed the requester's proposed repayment plan inside the linked
        `CooperativeRequest.description`.

        Why this helper exists
        ----------------------
        The API now supports a structured requested repayment plan, but the
        current `CooperativeLoan` database model does not yet provide a native
        place to store it. This helper serializes the repayment-plan object into
        a tagged JSON block appended to the request description.

        Format
        ------
        Existing description text is preserved, followed by:

        [REQUESTED_REPAYMENT_PLAN_JSON]
        { ...json... }

        If no repayment plan is supplied, the helper returns the original
        description unchanged.
        """
        if requested_repayment_plan is None:
            return original_description

        # Convert the pydantic model to a plain dictionary when available.
        if hasattr(requested_repayment_plan, "model_dump"):
            repayment_dict = requested_repayment_plan.model_dump(exclude_none=True)
        elif isinstance(requested_repayment_plan, dict):
            repayment_dict = requested_repayment_plan
        else:
            repayment_dict = None

        if not repayment_dict:
            return original_description

        # Remove any older embedded tagged block first so updates replace
        # previous values cleanly.
        cleaned_base = self._strip_requested_repayment_plan_block(original_description)

        json_block = json.dumps(repayment_dict, default=str)

        if cleaned_base:
            return f"{cleaned_base}\n\n{REQUESTED_REPAYMENT_PLAN_TAG}\n{json_block}"

        return f"{REQUESTED_REPAYMENT_PLAN_TAG}\n{json_block}"

    def _strip_requested_repayment_plan_block(
        self,
        description: Optional[str],
    ) -> Optional[str]:
        """
        Remove the tagged repayment-plan JSON block from a request description.

        This is useful when updating the request description so the old block
        does not accumulate alongside the new block.
        """
        if not description:
            return description

        marker_index = description.find(REQUESTED_REPAYMENT_PLAN_TAG)
        if marker_index == -1:
            return description.strip() or None

        # Preserve only the human-readable free-text portion before the tagged block.
        base = description[:marker_index].rstrip()
        return base or None

    def _extract_requested_repayment_plan_from_request_description(
        self,
        description: Optional[str],
    ) -> Optional[Dict[str, Any]]:
        """
        Extract the embedded repayment-plan JSON from a request description.

        Returns
        -------
        Parsed dictionary when the tagged block exists and contains valid JSON.
        Returns None when the block is absent or invalid.
        """
        if not description:
            return None

        marker_index = description.find(REQUESTED_REPAYMENT_PLAN_TAG)
        if marker_index == -1:
            return None

        after_marker = description[marker_index + len(REQUESTED_REPAYMENT_PLAN_TAG):].strip()
        if not after_marker:
            return None

        try:
            parsed = json.loads(after_marker)
        except Exception:
            return None

        if isinstance(parsed, dict):
            return parsed

        return None

    def _apply_request_metadata_to_response(self, loan: CooperativeLoan) -> None:
        """
        Attach derived request-level metadata to the loan ORM object.

        Currently this attaches:
        - `requested_repayment_plan`

        This allows response schemas to serialize the value even though the
        current ORM model does not have a dedicated column for it.
        """
        request_obj = getattr(loan, "request", None)
        if not request_obj:
            setattr(loan, "requested_repayment_plan", None)
            return

        requested_plan = self._extract_requested_repayment_plan_from_request_description(
            request_obj.description
        )
        setattr(loan, "requested_repayment_plan", requested_plan)

    # =========================================================================
    # Lookup / validation helpers
    # =========================================================================

    def _get_program(self, program_id: int) -> CooperativeProgram:
        """
        Resolve an active cooperative program.
        """
        program = (
            self.db.query(CooperativeProgram)
            .filter(
                CooperativeProgram.id == program_id,
                CooperativeProgram.is_active.is_(True),
            )
            .first()
        )
        if not program:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Cooperative program not found.",
            )
        return program

    def _get_currency(self, currency_id: Optional[int]) -> Optional[Currency]:
        """
        Resolve a currency if one was supplied.
        """
        if currency_id is None:
            return None

        currency = self.db.query(Currency).filter(Currency.id == currency_id).first()
        if not currency:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Currency not found.",
            )
        return currency

    def _get_bank(self, bank_id: Optional[int]) -> Optional[Bank]:
        """
        Resolve a bank if one was supplied.
        """
        if bank_id is None:
            return None

        bank = self.db.query(Bank).filter(Bank.id == bank_id).first()
        if not bank:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Bank not found.",
            )
        return bank

    def _get_loan_type(
        self,
        *,
        program_id: int,
        loan_type_id: Optional[int],
    ) -> Optional[CooperativeLoanType]:
        """
        Resolve a loan type inside the specified program.

        Returns None when no loan_type_id is supplied.
        """
        if loan_type_id is None:
            return None

        loan_type = (
            self.db.query(CooperativeLoanType)
            .filter(
                CooperativeLoanType.id == loan_type_id,
                CooperativeLoanType.program_id == program_id,
                CooperativeLoanType.is_active.is_(True),
            )
            .first()
        )
        if not loan_type:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Loan type not found for the specified program.",
            )
        return loan_type

    def _get_contributor(
        self,
        *,
        contributor_id: int,
        program_id: Optional[int] = None,
    ) -> CooperativeContributor:
        """
        Resolve an active contributor, optionally scoped to a specific program.
        """
        query = (
            self.db.query(CooperativeContributor)
            .options(joinedload(CooperativeContributor.user))
            .filter(
                CooperativeContributor.id == contributor_id,
                CooperativeContributor.is_active.is_(True),
            )
        )

        if program_id is not None:
            query = query.filter(CooperativeContributor.program_id == program_id)

        contributor = query.first()
        if not contributor:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Cooperative contributor not found.",
            )
        return contributor

    def _validate_borrower(
        self,
        *,
        program: CooperativeProgram,
        borrower_type: CooperativeLoanBorrowerType,
        borrower_contributor_id: Optional[int],
        borrower_full_name: Optional[str],
        borrower_email: Optional[str],
        borrower_phone: Optional[str],
    ) -> Tuple[Optional[CooperativeContributor], Dict[str, Any]]:
        """
        Validate borrower input and derive borrower snapshot values.

        Borrower modes
        --------------
        1. CONTRIBUTOR
           Requires an active contributor in the same program.

        2. NON_MEMBER_BORROWER
           Still expects a contributor record, but business rules may differ
           depending on the contributor's membership class and program settings.

        3. EXTERNAL_NON_MEMBER
           No contributor row is required, but the program must allow it.

        Returns
        -------
        Tuple of:
        - borrower contributor object or None
        - snapshot dictionary to persist on the loan record
        """
        borrower_contributor: Optional[CooperativeContributor] = None
        snapshot: Dict[str, Any] = {
            "borrower_member_type_snapshot": None,
            "borrower_membership_class_snapshot": None,
            "borrower_total_contributions_snapshot": None,
        }

        if borrower_type == CooperativeLoanBorrowerType.CONTRIBUTOR:
            if borrower_contributor_id is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="borrower_contributor_id is required for contributor loans.",
                )

            borrower_contributor = self._get_contributor(
                contributor_id=borrower_contributor_id,
                program_id=program.id,
            )

            # Normal contributor loans require an active member.
            if borrower_contributor.member_status != CooperativeMemberStatus.ACTIVE:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Only active contributors can apply for contributor loans.",
                )

            snapshot["borrower_member_type_snapshot"] = borrower_contributor.member_type
            snapshot["borrower_membership_class_snapshot"] = borrower_contributor.membership_class
            snapshot["borrower_total_contributions_snapshot"] = _quantize_money(
                borrower_contributor.contribution_balance_cached or Decimal("0")
            )

        elif borrower_type == CooperativeLoanBorrowerType.NON_MEMBER_BORROWER:
            if borrower_contributor_id is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="borrower_contributor_id is required for non-member borrower loans.",
                )

            borrower_contributor = self._get_contributor(
                contributor_id=borrower_contributor_id,
                program_id=program.id,
            )

            # This rule can be refined later to reflect your final interpretation
            # of `allow_non_member_employees`.
            if (
                borrower_contributor.member_type.value == "NON_EMPLOYEE"
                and not program.allow_non_member_employees
            ):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="This cooperative program does not allow non-member employee borrowing.",
                )

            snapshot["borrower_member_type_snapshot"] = borrower_contributor.member_type
            snapshot["borrower_membership_class_snapshot"] = borrower_contributor.membership_class
            snapshot["borrower_total_contributions_snapshot"] = _quantize_money(
                borrower_contributor.contribution_balance_cached or Decimal("0")
            )

        elif borrower_type == CooperativeLoanBorrowerType.EXTERNAL_NON_MEMBER:
            if not program.allow_external_non_members:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="This cooperative program does not allow external non-member borrowing.",
                )

            if not borrower_full_name:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="borrower_full_name is required for external non-member borrowers.",
                )

            # No contributor snapshot exists for external borrowers.
            _ = borrower_email, borrower_phone

        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Unsupported borrower type.",
            )

        return borrower_contributor, snapshot

    def _determine_guarantor_requirement(
        self,
        *,
        borrower_type: CooperativeLoanBorrowerType,
        borrower_contributor: Optional[CooperativeContributor],
        amount_requested: Decimal,
        guarantors_required_override: Optional[bool] = None,
        required_guarantors_count_override: Optional[int] = None,
        guarantor_requirement_reason_override: Optional[
            CooperativeLoanGuarantorRequirementReason
        ] = None,
    ) -> Dict[str, Any]:
        """
        Determine whether guarantors are required.

        Current default rule set
        ------------------------
        - external non-member borrower -> 2 guarantors
        - non-member borrower -> 2 guarantors
        - contributing borrower whose requested amount exceeds contribution
          balance -> 2 guarantors
        - otherwise no guarantor required

        Manual overrides are supported and take precedence.
        """
        if guarantors_required_override is not None:
            required_count = (
                required_guarantors_count_override
                if required_guarantors_count_override is not None
                else (2 if guarantors_required_override else 0)
            )

            return {
                "guarantors_required": guarantors_required_override,
                "required_guarantors_count": required_count,
                "guarantor_requirement_reason": (
                    guarantor_requirement_reason_override
                    or CooperativeLoanGuarantorRequirementReason.MANUAL_OVERRIDE
                ),
                "guarantor_requirement_evaluated_at": _now(),
            }

        if borrower_type == CooperativeLoanBorrowerType.EXTERNAL_NON_MEMBER:
            return {
                "guarantors_required": True,
                "required_guarantors_count": 2,
                "guarantor_requirement_reason": CooperativeLoanGuarantorRequirementReason.NON_MEMBER_BORROWER,
                "guarantor_requirement_evaluated_at": _now(),
            }

        if borrower_type == CooperativeLoanBorrowerType.NON_MEMBER_BORROWER:
            return {
                "guarantors_required": True,
                "required_guarantors_count": 2,
                "guarantor_requirement_reason": CooperativeLoanGuarantorRequirementReason.NON_MEMBER_BORROWER,
                "guarantor_requirement_evaluated_at": _now(),
            }

        if borrower_contributor is not None:
            if borrower_contributor.membership_class == CooperativeMembershipClass.NON_MEMBER_BORROWER:
                return {
                    "guarantors_required": True,
                    "required_guarantors_count": 2,
                    "guarantor_requirement_reason": CooperativeLoanGuarantorRequirementReason.NON_CONTRIBUTING_MEMBER_BORROWER,
                    "guarantor_requirement_evaluated_at": _now(),
                }

            total_contrib = Decimal(borrower_contributor.contribution_balance_cached or 0)
            if Decimal(amount_requested) > total_contrib:
                return {
                    "guarantors_required": True,
                    "required_guarantors_count": 2,
                    "guarantor_requirement_reason": CooperativeLoanGuarantorRequirementReason.AMOUNT_EXCEEDS_CONTRIBUTIONS,
                    "guarantor_requirement_evaluated_at": _now(),
                }

        return {
            "guarantors_required": False,
            "required_guarantors_count": 0,
            "guarantor_requirement_reason": CooperativeLoanGuarantorRequirementReason.NOT_REQUIRED,
            "guarantor_requirement_evaluated_at": _now(),
        }

    def _determine_employee_non_member_verification_required(
        self,
        *,
        borrower_type: CooperativeLoanBorrowerType,
        borrower_contributor: Optional[CooperativeContributor],
        override: Optional[bool],
    ) -> bool:
        """
        Determine whether explicit employee non-member verification is required.

        Default rule
        ------------
        For non-member borrower scenarios tied to contributor records, require
        explicit verification when membership class is NON_MEMBER_BORROWER.

        Override takes precedence.
        """
        if override is not None:
            return override

        if borrower_type != CooperativeLoanBorrowerType.NON_MEMBER_BORROWER:
            return False

        if borrower_contributor is None:
            return False

        return borrower_contributor.membership_class == CooperativeMembershipClass.NON_MEMBER_BORROWER

    def _validate_vendor_details(
        self,
        *,
        is_material_loan: bool,
        loan_type: Optional[CooperativeLoanType],
        vendor_name: Optional[str],
        vendor_contact: Optional[str],
        vendor_bank_account_name: Optional[str],
        vendor_bank_account_number: Optional[str],
        vendor_bank_id: Optional[int],
        vendor_invoice_document_url: Optional[str],
        vendor_quote_document_url: Optional[str],
    ) -> None:
        """
        Validate vendor details for material loans.

        Vendor details are required when:
        - the loan is explicitly marked as material, or
        - the selected loan type requires vendor details
        """
        requires_vendor = bool(
            is_material_loan or (loan_type and loan_type.requires_vendor_details)
        )
        if not requires_vendor:
            return

        missing = []
        if not vendor_name:
            missing.append("vendor_name")
        if not vendor_contact:
            missing.append("vendor_contact")
        if not vendor_bank_account_name:
            missing.append("vendor_bank_account_name")
        if not vendor_bank_account_number:
            missing.append("vendor_bank_account_number")
        if not vendor_bank_id:
            missing.append("vendor_bank_id")
        if not vendor_invoice_document_url:
            missing.append("vendor_invoice_document_url")
        if not vendor_quote_document_url:
            missing.append("vendor_quote_document_url")

        if missing:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "Vendor details are required for this material loan: "
                    + ", ".join(missing)
                    + "."
                ),
            )

    def _validate_pre_submission_rules(self, loan: CooperativeLoan) -> None:
        """
        Validate loan readiness before submission into generic workflow.

        Checks
        ------
        - required borrower linkage
        - tenure existence
        - guarantor count where applicable
        - employee non-member verification where required
        - vendor details for material loans
        """
        if loan.borrower_type in {
            CooperativeLoanBorrowerType.CONTRIBUTOR,
            CooperativeLoanBorrowerType.NON_MEMBER_BORROWER,
        } and loan.borrower_contributor_id is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="A contributor-linked borrower is required for this loan.",
            )

        if loan.tenure_months is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="tenure_months is required before loan submission.",
            )

        if loan.guarantors_required:
            active_guarantors = [
                g
                for g in loan.guarantors
                if g.status in {
                    CooperativeLoanGuarantorStatus.PENDING,
                    CooperativeLoanGuarantorStatus.APPROVED,
                }
            ]
            if len(active_guarantors) < loan.required_guarantors_count:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        f"This loan requires {loan.required_guarantors_count} guarantors before submission."
                    ),
                )

        if loan.requires_employee_non_member_verification and not loan.employee_non_member_verified_at:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Employee non-member verification is required before submission.",
            )

        self._validate_vendor_details(
            is_material_loan=loan.is_material_loan,
            loan_type=loan.loan_type,
            vendor_name=loan.vendor_name,
            vendor_contact=loan.vendor_contact,
            vendor_bank_account_name=loan.vendor_bank_account_name,
            vendor_bank_account_number=loan.vendor_bank_account_number,
            vendor_bank_id=loan.vendor_bank_id,
            vendor_invoice_document_url=loan.vendor_invoice_document_url,
            vendor_quote_document_url=loan.vendor_quote_document_url,
        )

    # =========================================================================
    # Generic request helpers
    # =========================================================================

    def _generate_request_no(self, program_id: int) -> str:
        """
        Generate a simple request number for loan requests.

        This is count-based per program. If you later need stronger concurrency
        guarantees, you can replace this with a sequence-based generator.
        """
        count = (
            self.db.query(CooperativeRequest)
            .filter(CooperativeRequest.program_id == program_id)
            .count()
        )
        next_no = count + 1
        return f"COOP-LOAN-{program_id}-{next_no:06d}"

    def _create_linked_request(
        self,
        *,
        loan: CooperativeLoan,
        owner_user_id: Optional[int],
        contributor_id: Optional[int],
        title: Optional[str],
        description: Optional[str],
        requested_repayment_plan: Optional[Any] = None,
    ) -> CooperativeRequest:
        """
        Create the generic CooperativeRequest linked to the loan.

        The request description is also used to temporarily persist the
        requester's proposed repayment plan until a dedicated database field is
        introduced.
        """
        request_description = self._serialize_requested_repayment_plan_for_request_description(
            original_description=description or loan.purpose,
            requested_repayment_plan=requested_repayment_plan,
        )

        request_obj = CooperativeRequest(
            program_id=loan.program_id,
            request_no=self._generate_request_no(loan.program_id),
            request_type=CooperativeRequestType.LOAN,
            status=CooperativeRequestStatus.DRAFT,
            title=title or f"Loan Request #{loan.id}",
            description=request_description,
            contributor_id=contributor_id,
            owner_user_id=owner_user_id,
        )
        self.db.add(request_obj)
        self.db.flush()

        # Link the generic request back to the loan.
        loan.request_id = request_obj.id
        self.db.flush()

        return request_obj

    # =========================================================================
    # Loan event helpers
    # =========================================================================

    def _add_event(
        self,
        *,
        loan: CooperativeLoan,
        action: str,
        to_status: CooperativeLoanStatus,
        acted_by_user_id: Optional[int],
        note: Optional[str] = None,
        from_status: Optional[CooperativeLoanStatus] = None,
    ) -> CooperativeLoanEvent:
        """
        Record a loan-domain lifecycle event.

        These records are complementary to generic workflow action logs.
        """
        event = CooperativeLoanEvent(
            loan_id=loan.id,
            from_status=from_status,
            to_status=to_status,
            action=action,
            note=note,
            acted_by_user_id=acted_by_user_id,
            acted_at=_now(),
        )
        self.db.add(event)
        self.db.flush()
        return event

    # =========================================================================
    # Loan status sync callbacks used after generic workflow actions
    # =========================================================================

    def _sync_loan_after_submit(
        self,
        loan: CooperativeLoan,
        acted_by_user_id: Optional[int],
        note: Optional[str],
    ):
        """
        Synchronize loan status after successful generic workflow submission.
        """
        previous = loan.status
        loan.status = CooperativeLoanStatus.PENDING_APPROVAL
        loan.submitted_at = _now()
        loan.submitted_by_user_id = acted_by_user_id

        self._add_event(
            loan=loan,
            action="WORKFLOW_SUBMITTED",
            from_status=previous,
            to_status=loan.status,
            acted_by_user_id=acted_by_user_id,
            note=note or "Loan submitted into approval workflow.",
        )

    def _sync_loan_after_intermediate_approval(
        self,
        loan: CooperativeLoan,
        acted_by_user_id: Optional[int],
        note: Optional[str],
    ):
        """
        Synchronize the loan after a non-final workflow step approval.
        """
        previous = loan.status
        loan.status = CooperativeLoanStatus.PENDING_APPROVAL

        self._add_event(
            loan=loan,
            action="WORKFLOW_STEP_APPROVED",
            from_status=previous,
            to_status=loan.status,
            acted_by_user_id=acted_by_user_id,
            note=note or "Loan workflow step approved.",
        )

    def _sync_loan_after_final_approval(
        self,
        loan: CooperativeLoan,
        acted_by_user_id: Optional[int],
        note: Optional[str],
        approved_amount: Optional[Decimal] = None,
    ):
        """
        Synchronize the loan after final generic workflow approval.
        """
        previous = loan.status

        if approved_amount is not None:
            loan.approved_amount = _quantize_money(approved_amount)
        elif loan.approved_amount is None:
            # If no explicit approved amount exists, default to the requested amount.
            loan.approved_amount = _quantize_money(loan.amount_requested)

        loan.status = CooperativeLoanStatus.APPROVED

        self._add_event(
            loan=loan,
            action="WORKFLOW_APPROVED",
            from_status=previous,
            to_status=loan.status,
            acted_by_user_id=acted_by_user_id,
            note=note or "Loan workflow fully approved.",
        )

    def _sync_loan_after_rejection(
        self,
        loan: CooperativeLoan,
        acted_by_user_id: Optional[int],
        note: Optional[str],
    ):
        """
        Synchronize the loan after generic workflow rejection.
        """
        previous = loan.status
        loan.status = CooperativeLoanStatus.REJECTED

        self._add_event(
            loan=loan,
            action="WORKFLOW_REJECTED",
            from_status=previous,
            to_status=loan.status,
            acted_by_user_id=acted_by_user_id,
            note=note or "Loan workflow rejected.",
        )

    def _sync_loan_after_return(
        self,
        loan: CooperativeLoan,
        acted_by_user_id: Optional[int],
        note: Optional[str],
    ):
        """
        Synchronize the loan after generic workflow return-for-correction.
        """
        previous = loan.status
        loan.status = CooperativeLoanStatus.RETURNED

        self._add_event(
            loan=loan,
            action="WORKFLOW_RETURNED",
            from_status=previous,
            to_status=loan.status,
            acted_by_user_id=acted_by_user_id,
            note=note or "Loan returned for correction.",
        )

    # =========================================================================
    # Core create / update operations
    # =========================================================================

    def create_loan(
        self,
        *,
        payload,
        current_user: User,
    ) -> CooperativeLoan:
        """
        Create a loan draft and its linked generic request.

        Flow
        ----
        1. validate references and borrower
        2. determine guarantor requirement
        3. determine employee non-member verification requirement
        4. validate vendor details where needed
        5. create loan in DRAFT
        6. create linked request in DRAFT
        7. optionally assign guarantors
        8. record draft-created event

        Requester repayment plan
        ------------------------
        The requester's preferred repayment plan is serialized into the linked
        `CooperativeRequest.description` for approver visibility.
        """
        program = self._get_program(payload.program_id)
        loan_type = self._get_loan_type(
            program_id=program.id,
            loan_type_id=payload.loan_type_id,
        )
        self._get_currency(payload.currency_id)
        self._get_bank(payload.vendor_bank_id)

        borrower_contributor, borrower_snapshot = self._validate_borrower(
            program=program,
            borrower_type=payload.borrower_type,
            borrower_contributor_id=payload.borrower_contributor_id,
            borrower_full_name=payload.borrower_full_name,
            borrower_email=payload.borrower_email,
            borrower_phone=payload.borrower_phone,
        )

        guarantor_meta = self._determine_guarantor_requirement(
            borrower_type=payload.borrower_type,
            borrower_contributor=borrower_contributor,
            amount_requested=payload.amount_requested,
            guarantors_required_override=payload.guarantors_required_override,
            required_guarantors_count_override=payload.required_guarantors_count_override,
            guarantor_requirement_reason_override=payload.guarantor_requirement_reason_override,
        )

        requires_employee_non_member_verification = (
            self._determine_employee_non_member_verification_required(
                borrower_type=payload.borrower_type,
                borrower_contributor=borrower_contributor,
                override=payload.requires_employee_non_member_verification_override,
            )
        )

        self._validate_vendor_details(
            is_material_loan=payload.is_material_loan,
            loan_type=loan_type,
            vendor_name=payload.vendor_name,
            vendor_contact=payload.vendor_contact,
            vendor_bank_account_name=payload.vendor_bank_account_name,
            vendor_bank_account_number=payload.vendor_bank_account_number,
            vendor_bank_id=payload.vendor_bank_id,
            vendor_invoice_document_url=payload.vendor_invoice_document_url,
            vendor_quote_document_url=payload.vendor_quote_document_url,
        )

        loan = CooperativeLoan(
            program_id=payload.program_id,
            loan_type_id=payload.loan_type_id,
            borrower_type=payload.borrower_type,
            borrower_contributor_id=payload.borrower_contributor_id,
            borrower_full_name=payload.borrower_full_name,
            borrower_email=payload.borrower_email,
            borrower_phone=payload.borrower_phone,
            borrower_member_type_snapshot=borrower_snapshot["borrower_member_type_snapshot"],
            borrower_membership_class_snapshot=borrower_snapshot["borrower_membership_class_snapshot"],
            borrower_total_contributions_snapshot=borrower_snapshot["borrower_total_contributions_snapshot"],
            currency_id=payload.currency_id or program.base_currency_id,
            amount_requested=_quantize_money(payload.amount_requested),
            purpose=payload.purpose,
            tenure_months=payload.tenure_months,
            status=CooperativeLoanStatus.DRAFT,
            is_material_loan=payload.is_material_loan,
            vendor_name=payload.vendor_name,
            vendor_contact=payload.vendor_contact,
            vendor_bank_account_name=payload.vendor_bank_account_name,
            vendor_bank_account_number=payload.vendor_bank_account_number,
            vendor_bank_id=payload.vendor_bank_id,
            vendor_invoice_document_url=payload.vendor_invoice_document_url,
            vendor_quote_document_url=payload.vendor_quote_document_url,
            guarantors_required=guarantor_meta["guarantors_required"],
            required_guarantors_count=guarantor_meta["required_guarantors_count"],
            guarantor_requirement_reason=guarantor_meta["guarantor_requirement_reason"],
            guarantor_requirement_evaluated_at=guarantor_meta["guarantor_requirement_evaluated_at"],
            requires_employee_non_member_verification=requires_employee_non_member_verification,
        )
        self.db.add(loan)
        self.db.flush()

        request_owner_user_id = current_user.id
        request_contributor_id = borrower_contributor.id if borrower_contributor else None

        self._create_linked_request(
            loan=loan,
            owner_user_id=request_owner_user_id,
            contributor_id=request_contributor_id,
            title=payload.request_title,
            description=payload.request_description,
            requested_repayment_plan=getattr(payload, "requested_repayment_plan", None),
        )

        # Optional guarantor assignment during draft creation.
        if payload.guarantors:
            self.replace_guarantors(
                loan_id=loan.id,
                guarantors=payload.guarantors,
                current_user=current_user,
            )

        self._add_event(
            loan=loan,
            action="DRAFT_CREATED",
            from_status=None,
            to_status=loan.status,
            acted_by_user_id=current_user.id,
            note="Loan draft created.",
        )

        self.db.flush()
        return self.get_by_id(loan.id)

    def update_loan(
        self,
        *,
        loan_id: int,
        payload,
        current_user: User,
    ) -> CooperativeLoan:
        """
        Update a loan while it is still editable.

        Editable states
        ---------------
        - DRAFT
        - RETURNED

        This method intentionally avoids reshaping foundational borrower-type
        identity rules after creation.
        """
        _ = current_user  # authentication already enforced upstream; reserved for future audit needs

        loan = self.get_by_id(loan_id)

        if loan.status not in {CooperativeLoanStatus.DRAFT, CooperativeLoanStatus.RETURNED}:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Only draft or returned loans can be edited.",
            )

        loan_type_id = payload.loan_type_id if payload.loan_type_id is not None else loan.loan_type_id
        loan_type = self._get_loan_type(
            program_id=loan.program_id,
            loan_type_id=loan_type_id,
        )
        self._get_currency(
            payload.currency_id if payload.currency_id is not None else loan.currency_id
        )
        self._get_bank(
            payload.vendor_bank_id if payload.vendor_bank_id is not None else loan.vendor_bank_id
        )

        # Patch editable fields one by one for clarity and explicitness.
        if payload.loan_type_id is not None:
            loan.loan_type_id = payload.loan_type_id
        if payload.currency_id is not None:
            loan.currency_id = payload.currency_id
        if payload.amount_requested is not None:
            loan.amount_requested = _quantize_money(payload.amount_requested)
        if payload.purpose is not None:
            loan.purpose = payload.purpose
        if payload.tenure_months is not None:
            loan.tenure_months = payload.tenure_months

        if payload.borrower_full_name is not None:
            loan.borrower_full_name = payload.borrower_full_name
        if payload.borrower_email is not None:
            loan.borrower_email = payload.borrower_email
        if payload.borrower_phone is not None:
            loan.borrower_phone = payload.borrower_phone

        if payload.is_material_loan is not None:
            loan.is_material_loan = payload.is_material_loan
        if payload.vendor_name is not None:
            loan.vendor_name = payload.vendor_name
        if payload.vendor_contact is not None:
            loan.vendor_contact = payload.vendor_contact
        if payload.vendor_bank_account_name is not None:
            loan.vendor_bank_account_name = payload.vendor_bank_account_name
        if payload.vendor_bank_account_number is not None:
            loan.vendor_bank_account_number = payload.vendor_bank_account_number
        if payload.vendor_bank_id is not None:
            loan.vendor_bank_id = payload.vendor_bank_id
        if payload.vendor_invoice_document_url is not None:
            loan.vendor_invoice_document_url = payload.vendor_invoice_document_url
        if payload.vendor_quote_document_url is not None:
            loan.vendor_quote_document_url = payload.vendor_quote_document_url

        if loan.request:
            if payload.request_title is not None:
                loan.request.title = payload.request_title

            # Preserve the human-readable portion of request description while
            # replacing any embedded repayment-plan block if the caller supplied
            # a revised requested repayment plan.
            base_description = (
                payload.request_description
                if payload.request_description is not None
                else self._strip_requested_repayment_plan_block(loan.request.description)
            )

            loan.request.description = self._serialize_requested_repayment_plan_for_request_description(
                original_description=base_description,
                requested_repayment_plan=getattr(payload, "requested_repayment_plan", None),
            )

        self._validate_vendor_details(
            is_material_loan=loan.is_material_loan,
            loan_type=loan_type,
            vendor_name=loan.vendor_name,
            vendor_contact=loan.vendor_contact,
            vendor_bank_account_name=loan.vendor_bank_account_name,
            vendor_bank_account_number=loan.vendor_bank_account_number,
            vendor_bank_id=loan.vendor_bank_id,
            vendor_invoice_document_url=loan.vendor_invoice_document_url,
            vendor_quote_document_url=loan.vendor_quote_document_url,
        )

        self.db.flush()
        return self.get_by_id(loan.id)

    # =========================================================================
    # Guarantor operations
    # =========================================================================

    def replace_guarantors(
        self,
        *,
        loan_id: int,
        guarantors,
        current_user: User,
    ) -> CooperativeLoan:
        """
        Replace the full guarantor set for a loan.

        This is useful for:
        - initial guarantor assignment
        - resetting guarantors before submission
        """
        loan = self.get_by_id(loan_id)

        if loan.status not in {
            CooperativeLoanStatus.DRAFT,
            CooperativeLoanStatus.RETURNED,
            CooperativeLoanStatus.PENDING_APPROVAL,
        }:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "Guarantors can only be managed while the loan is editable "
                    "or under approval handling."
                ),
            )

        # Remove existing guarantor rows before recreating the set.
        self.db.query(CooperativeLoanGuarantor).filter(
            CooperativeLoanGuarantor.loan_id == loan.id
        ).delete(synchronize_session=False)
        self.db.flush()

        for item in guarantors:
            contributor = self._get_contributor(
                contributor_id=item.guarantor_contributor_id,
                program_id=loan.program_id,
            )

            if loan.borrower_contributor_id and contributor.id == loan.borrower_contributor_id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Borrower cannot be assigned as a guarantor.",
                )

            guarantor = CooperativeLoanGuarantor(
                loan_id=loan.id,
                guarantor_no=item.guarantor_no,
                guarantor_contributor_id=item.guarantor_contributor_id,
                status=CooperativeLoanGuarantorStatus.PENDING,
                guarantor_membership_class_snapshot=contributor.membership_class,
                guarantor_wallet_balance_snapshot=_quantize_money(
                    contributor.wallet_balance_cached or Decimal("0")
                ),
                assigned_at=_now(),
                assigned_by_user_id=current_user.id,
            )
            self.db.add(guarantor)

        self.db.flush()

        self._add_event(
            loan=loan,
            action="GUARANTORS_ASSIGNED",
            from_status=loan.status,
            to_status=loan.status,
            acted_by_user_id=current_user.id,
            note="Loan guarantors assigned or replaced.",
        )

        return self.get_by_id(loan.id)

    def guarantor_respond(
        self,
        *,
        loan_id: int,
        guarantor_contributor_id: int,
        approve: bool,
        note: Optional[str],
        current_user: Optional[User] = None,
    ) -> CooperativeLoan:
        """
        Record a guarantor's approval or rejection.

        Current behavior
        ----------------
        - approval updates guarantor status and logs an event
        - rejection updates guarantor status, logs an event, and may terminate
          the loan's active approval path
        """
        loan = self.get_by_id(loan_id)

        guarantor = (
            self.db.query(CooperativeLoanGuarantor)
            .filter(
                CooperativeLoanGuarantor.loan_id == loan.id,
                CooperativeLoanGuarantor.guarantor_contributor_id == guarantor_contributor_id,
            )
            .first()
        )
        if not guarantor:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Loan guarantor record not found.",
            )

        guarantor.status = (
            CooperativeLoanGuarantorStatus.APPROVED
            if approve
            else CooperativeLoanGuarantorStatus.REJECTED
        )
        guarantor.responded_at = _now()
        guarantor.response_note = note
        guarantor.approved_by_user_id = current_user.id if (approve and current_user) else None

        self._add_event(
            loan=loan,
            action="GUARANTOR_APPROVED" if approve else "GUARANTOR_REJECTED",
            from_status=loan.status,
            to_status=loan.status,
            acted_by_user_id=current_user.id if current_user else None,
            note=note,
        )

        # Business rule:
        # a guarantor rejection may block the approval lifecycle.
        if not approve and loan.status in {
            CooperativeLoanStatus.PENDING_APPROVAL,
            CooperativeLoanStatus.SUBMITTED,
        }:
            previous = loan.status
            loan.status = CooperativeLoanStatus.REJECTED

            if loan.request and loan.request.workflow:
                loan.request.status = CooperativeRequestStatus.REJECTED
                loan.request.workflow.status = CooperativeApprovalWorkflowStatus.REJECTED
                loan.request.workflow.current_step_id = None
                loan.request.completed_at = _now()
                loan.request.workflow.completed_at = _now()

            self._add_event(
                loan=loan,
                action="GUARANTOR_REJECTION_BLOCKED_LOAN",
                from_status=previous,
                to_status=loan.status,
                acted_by_user_id=current_user.id if current_user else None,
                note="A guarantor rejected the loan request.",
            )

        self.db.flush()
        return self.get_by_id(loan.id)

    def replace_single_guarantor(
        self,
        *,
        loan_id: int,
        guarantor_no: int,
        replacement_guarantor_contributor_id: int,
        note: Optional[str],
        current_user: User,
    ) -> CooperativeLoan:
        """
        Replace one guarantor slot while preserving history.

        Strategy
        --------
        - mark the current row as REPLACED
        - create a fresh PENDING row for the same slot
        """
        loan = self.get_by_id(loan_id)

        existing = (
            self.db.query(CooperativeLoanGuarantor)
            .filter(
                CooperativeLoanGuarantor.loan_id == loan.id,
                CooperativeLoanGuarantor.guarantor_no == guarantor_no,
            )
            .first()
        )
        if not existing:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Loan guarantor slot not found.",
            )

        replacement = self._get_contributor(
            contributor_id=replacement_guarantor_contributor_id,
            program_id=loan.program_id,
        )

        existing.status = CooperativeLoanGuarantorStatus.REPLACED
        existing.replaced_by_guarantor_id = replacement.id
        existing.response_note = note
        existing.responded_at = _now()

        new_row = CooperativeLoanGuarantor(
            loan_id=loan.id,
            guarantor_no=guarantor_no,
            guarantor_contributor_id=replacement.id,
            status=CooperativeLoanGuarantorStatus.PENDING,
            guarantor_membership_class_snapshot=replacement.membership_class,
            guarantor_wallet_balance_snapshot=_quantize_money(
                replacement.wallet_balance_cached or Decimal("0")
            ),
            assigned_at=_now(),
            assigned_by_user_id=current_user.id,
        )
        self.db.add(new_row)
        self.db.flush()

        self._add_event(
            loan=loan,
            action="GUARANTOR_REPLACED",
            from_status=loan.status,
            to_status=loan.status,
            acted_by_user_id=current_user.id,
            note=note or f"Guarantor slot {guarantor_no} replaced.",
        )

        return self.get_by_id(loan.id)

    # =========================================================================
    # Committee decisions
    # =========================================================================

    def record_committee_decision(
        self,
        *,
        loan_id: int,
        decision: CooperativeLoanDecision,
        note: Optional[str],
        current_user: User,
    ) -> CooperativeLoan:
        """
        Record a committee decision in the loan-domain table.

        This does not replace generic workflow approval. It provides a committee-
        specific trace for reporting and review.
        """
        loan = self.get_by_id(loan_id)

        row = CooperativeLoanCommitteeDecision(
            loan_id=loan.id,
            decided_by_user_id=current_user.id,
            decision=decision,
            note=note,
            decided_at=_now(),
        )
        self.db.add(row)
        self.db.flush()

        self._add_event(
            loan=loan,
            action=(
                "COMMITTEE_DECISION_APPROVE"
                if decision == CooperativeLoanDecision.APPROVE
                else "COMMITTEE_DECISION_REJECT"
            ),
            from_status=loan.status,
            to_status=loan.status,
            acted_by_user_id=current_user.id,
            note=note,
        )

        return self.get_by_id(loan.id)

    # =========================================================================
    # Computation / schedule / repayment helpers
    # =========================================================================

    def _compute_terms(
        self,
        *,
        loan: CooperativeLoan,
        principal_override: Optional[Decimal] = None,
        approved_amount_override: Optional[Decimal] = None,
    ) -> LoanComputationResult:
        """
        Compute final loan terms.

        Principal resolution order
        --------------------------
        1. approved_amount_override
        2. principal_override
        3. loan.approved_amount
        4. loan.amount_requested

        Interest source
        ---------------
        - loan type member/non-member rate when loan type exists
        - otherwise program-level member/non-member fallback

        Processing fee source
        ---------------------
        - fixed amount from loan type
        - plus percentage from loan type when configured
        """
        principal = (
            approved_amount_override
            or principal_override
            or loan.approved_amount
            or loan.amount_requested
        )
        principal = _quantize_money(principal)

        if not loan.tenure_months:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="tenure_months is required to compute loan terms.",
            )

        if loan.loan_type:
            if loan.borrower_type == CooperativeLoanBorrowerType.CONTRIBUTOR:
                interest_rate = Decimal(loan.loan_type.interest_rate_member or 0)
            else:
                interest_rate = Decimal(loan.loan_type.interest_rate_non_member or 0)

            processing_fee_amount = Decimal(loan.loan_type.processing_fee_amount or 0)

            if loan.loan_type.processing_fee_percent:
                processing_fee_amount += (
                    principal * Decimal(loan.loan_type.processing_fee_percent) / Decimal("100")
                )
        else:
            if loan.program and loan.borrower_type == CooperativeLoanBorrowerType.CONTRIBUTOR:
                interest_rate = Decimal(loan.program.member_interest_rate or 0)
            else:
                interest_rate = Decimal(loan.program.non_member_interest_rate or 0)

            processing_fee_amount = Decimal("0")

        interest_rate = _quantize_rate(interest_rate)
        interest_amount = _quantize_money(principal * interest_rate)
        processing_fee_amount = _quantize_money(processing_fee_amount)
        total_payable = _quantize_money(principal + interest_amount + processing_fee_amount)
        installment_amount = _quantize_money(total_payable / Decimal(loan.tenure_months))

        return LoanComputationResult(
            principal=principal,
            interest_rate=interest_rate,
            interest_amount=interest_amount,
            processing_fee_amount=processing_fee_amount,
            total_payable=total_payable,
            tenure_months=loan.tenure_months,
            installment_amount=installment_amount,
        )

    def compute_loan_terms(
        self,
        *,
        loan_id: int,
        principal_override: Optional[Decimal],
        approved_amount_override: Optional[Decimal],
        note: Optional[str],
        current_user: User,
    ) -> CooperativeLoan:
        """
        Compute or recompute loan terms and persist them.

        Persists results to:
        - `CooperativeLoanComputation`
        - summary fields on `CooperativeLoan`
        """
        loan = self.get_by_id(loan_id)

        result = self._compute_terms(
            loan=loan,
            principal_override=principal_override,
            approved_amount_override=approved_amount_override,
        )

        if loan.computation:
            comp = loan.computation
            comp.computed_by_user_id = current_user.id
            comp.computed_at = _now()
            comp.principal = result.principal
            comp.interest_rate = result.interest_rate
            comp.interest_amount = result.interest_amount
            comp.total_payable = result.total_payable
            comp.tenure_months = result.tenure_months
            comp.installment_amount = result.installment_amount
            comp.note = note
        else:
            comp = CooperativeLoanComputation(
                loan_id=loan.id,
                computed_by_user_id=current_user.id,
                computed_at=_now(),
                principal=result.principal,
                interest_rate=result.interest_rate,
                interest_amount=result.interest_amount,
                total_payable=result.total_payable,
                tenure_months=result.tenure_months,
                installment_amount=result.installment_amount,
                note=note,
            )
            self.db.add(comp)

        # Mirror computed summary fields onto the loan itself to simplify
        # filtering/reporting without having to join computation every time.
        loan.interest_rate = result.interest_rate
        loan.processing_fee_amount = result.processing_fee_amount
        loan.total_payable = result.total_payable
        loan.installment_amount = result.installment_amount

        if approved_amount_override is not None:
            loan.approved_amount = _quantize_money(approved_amount_override)

        self._add_event(
            loan=loan,
            action="LOAN_COMPUTED",
            from_status=loan.status,
            to_status=loan.status,
            acted_by_user_id=current_user.id,
            note=note or "Loan terms computed/recomputed.",
        )

        self.db.flush()
        return self.get_by_id(loan.id)

    def generate_repayment_schedule(
        self,
        *,
        loan_id: int,
        start_date: Optional[date],
        replace_existing: bool,
        current_user: User,
    ) -> CooperativeLoan:
        """
        Generate a repayment schedule for an approved/disbursed/active loan.

        Safeguards
        ----------
        - prevents duplicate schedules unless replace_existing=True
        - auto-computes terms first when necessary
        """
        loan = self.get_by_id(loan_id)

        if loan.status not in {
            CooperativeLoanStatus.APPROVED,
            CooperativeLoanStatus.DISBURSED,
            CooperativeLoanStatus.ACTIVE,
        }:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Repayment schedule can only be generated for approved/disbursed/active loans.",
            )

        if not loan.tenure_months:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Loan tenure is required before generating schedule.",
            )

        if not loan.total_payable:
            # Auto-compute if terms are not already present.
            self.compute_loan_terms(
                loan_id=loan.id,
                principal_override=None,
                approved_amount_override=None,
                note="Auto-computed before schedule generation.",
                current_user=current_user,
            )
            loan = self.get_by_id(loan.id)

        existing_rows = list(loan.repayment_schedule)

        if existing_rows and not replace_existing:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "Repayment schedule already exists. "
                    "Set replace_existing=true to regenerate it."
                ),
            )

        if existing_rows and replace_existing:
            self.db.query(CooperativeLoanRepaymentSchedule).filter(
                CooperativeLoanRepaymentSchedule.loan_id == loan.id
            ).delete(synchronize_session=False)
            self.db.flush()

        schedule_start = start_date or date.today()
        amount_due = _quantize_money(loan.total_payable / Decimal(loan.tenure_months))

        for installment_no in range(1, loan.tenure_months + 1):
            due_date = _add_months(schedule_start, installment_no - 1)

            row = CooperativeLoanRepaymentSchedule(
                loan_id=loan.id,
                installment_no=installment_no,
                due_date=due_date,
                amount_due=amount_due,
                amount_paid=Decimal("0.00"),
                status=CooperativeRepaymentStatus.PENDING,
            )
            self.db.add(row)

        self._add_event(
            loan=loan,
            action="REPAYMENT_SCHEDULE_GENERATED",
            from_status=loan.status,
            to_status=loan.status,
            acted_by_user_id=current_user.id,
            note="Repayment schedule generated.",
        )

        self.db.flush()
        return self.get_by_id(loan.id)

    def post_repayment(
        self,
        *,
        loan_id: int,
        payload,
        current_user: User,
    ) -> CooperativeLoan:
        """
        Post a repayment against a loan.

        Behavior
        --------
        - creates a repayment row
        - optionally updates a targeted schedule row
        - logs a repayment event
        - moves the loan to ACTIVE or COMPLETED where applicable
        """
        loan = self.get_by_id(loan_id)

        if loan.status not in {
            CooperativeLoanStatus.DISBURSED,
            CooperativeLoanStatus.ACTIVE,
            CooperativeLoanStatus.DEFAULTED,
        }:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Repayments can only be posted for disbursed, active, or defaulted loans.",
            )

        target_schedule: Optional[CooperativeLoanRepaymentSchedule] = None
        if payload.schedule_id is not None:
            target_schedule = (
                self.db.query(CooperativeLoanRepaymentSchedule)
                .filter(
                    CooperativeLoanRepaymentSchedule.id == payload.schedule_id,
                    CooperativeLoanRepaymentSchedule.loan_id == loan.id,
                )
                .first()
            )
            if not target_schedule:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Repayment schedule row not found for this loan.",
                )

        repayment = CooperativeLoanRepayment(
            loan_id=loan.id,
            schedule_id=payload.schedule_id,
            amount_paid=_quantize_money(payload.amount_paid),
            paid_at=_now(),
            payment_reference=payload.payment_reference,
            evidence_s3_key=payload.evidence_s3_key,
            repayment_source=payload.repayment_source,
            batch_reference=payload.batch_reference,
            bulk_upload_reference=payload.bulk_upload_reference,
            recorded_by_user_id=current_user.id,
            verified_by_user_id=current_user.id if payload.verify_now else None,
            verified_at=_now() if payload.verify_now else None,
            note=payload.note,
        )
        self.db.add(repayment)
        self.db.flush()

        amount_to_apply = repayment.amount_paid

        if target_schedule:
            target_schedule.amount_paid = _quantize_money(
                Decimal(target_schedule.amount_paid or 0) + amount_to_apply
            )

            if target_schedule.amount_paid >= target_schedule.amount_due:
                target_schedule.status = CooperativeRepaymentStatus.PAID
                target_schedule.paid_at = _now()
            elif target_schedule.amount_paid > 0:
                target_schedule.status = CooperativeRepaymentStatus.PARTIAL

        self._add_event(
            loan=loan,
            action="REPAYMENT_POSTED",
            from_status=loan.status,
            to_status=loan.status,
            acted_by_user_id=current_user.id,
            note=payload.note or "Loan repayment posted.",
        )

        total_paid = sum(
            (Decimal(r.amount_paid or 0) for r in loan.repayments),
            Decimal("0"),
        ) + repayment.amount_paid
        total_payable = Decimal(loan.total_payable or 0)

        if total_payable > 0 and total_paid >= total_payable:
            previous = loan.status
            loan.status = CooperativeLoanStatus.COMPLETED

            self._add_event(
                loan=loan,
                action="LOAN_COMPLETED",
                from_status=previous,
                to_status=loan.status,
                acted_by_user_id=current_user.id,
                note="Loan fully repaid and completed.",
            )
        elif loan.status == CooperativeLoanStatus.DISBURSED:
            previous = loan.status
            loan.status = CooperativeLoanStatus.ACTIVE

            self._add_event(
                loan=loan,
                action="LOAN_ACTIVATED",
                from_status=previous,
                to_status=loan.status,
                acted_by_user_id=current_user.id,
                note="Loan moved to active after repayment activity.",
            )

        self.db.flush()
        return self.get_by_id(loan.id)

    # =========================================================================
    # Verification operations
    # =========================================================================

    def verify_employee_non_member(
        self,
        *,
        loan_id: int,
        current_user: User,
        note: Optional[str],
    ) -> CooperativeLoan:
        """
        Explicitly mark employee non-member verification as completed.
        """
        loan = self.get_by_id(loan_id)

        loan.requires_employee_non_member_verification = True
        loan.employee_non_member_verified_by_user_id = current_user.id
        loan.employee_non_member_verified_at = _now()

        self._add_event(
            loan=loan,
            action="EMPLOYEE_NON_MEMBER_VERIFIED",
            from_status=loan.status,
            to_status=loan.status,
            acted_by_user_id=current_user.id,
            note=note or "Employee non-member verification completed.",
        )

        self.db.flush()
        return self.get_by_id(loan.id)

    # =========================================================================
    # Generic workflow delegation
    # =========================================================================

    def submit_loan(
        self,
        *,
        loan_id: int,
        flow_id: Optional[int],
        note: Optional[str],
        current_user: User,
    ) -> CooperativeLoan:
        """
        Submit the linked generic request into the cooperative workflow engine.
        """
        loan = self.get_by_id(loan_id)

        if loan.request is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Loan is not linked to a generic cooperative request.",
            )

        if loan.status not in {CooperativeLoanStatus.DRAFT, CooperativeLoanStatus.RETURNED}:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Only draft or returned loans can be submitted.",
            )

        self._validate_pre_submission_rules(loan)

        actor = WorkflowActor(user_id=current_user.id)

        submit_request_to_workflow(
            self.db,
            request_obj=loan.request,
            actor=actor,
            flow_id=flow_id,
            domain_obj=loan,
            extra_context=self._build_workflow_context(loan),
            note=note,
            after_submit_sync=lambda db, request_obj, workflow: self._sync_loan_after_submit(
                loan=loan,
                acted_by_user_id=current_user.id,
                note=note,
            ),
        )

        self.db.flush()
        return self.get_by_id(loan.id)

    def approve_loan_workflow_step(
        self,
        *,
        loan_id: int,
        note: Optional[str],
        approved_amount: Optional[Decimal],
        current_user: User,
    ) -> CooperativeLoan:
        """
        Approve the current generic workflow step linked to the loan.
        """
        loan = self.get_by_id(loan_id)
        assert_request_is_actionable(loan.request)

        if approved_amount is not None:
            loan.approved_amount = _quantize_money(approved_amount)

        actor = WorkflowActor(user_id=current_user.id)

        approve_current_step(
            self.db,
            request_obj=loan.request,
            actor=actor,
            domain_obj=loan,
            extra_context=self._build_workflow_context(loan),
            note=note,
            on_step_approved=lambda db, request_obj, workflow, meta: self._sync_committee_side_effects(
                loan=loan,
                current_step_role=getattr(workflow.current_step, "role", None),
                acted_by_user_id=current_user.id,
                note=note,
            ),
            on_final_approved=lambda db, request_obj, workflow: self._sync_loan_after_final_approval(
                loan=loan,
                acted_by_user_id=current_user.id,
                note=note,
                approved_amount=approved_amount,
            ),
            on_intermediate_advanced=lambda db, request_obj, workflow: self._sync_loan_after_intermediate_approval(
                loan=loan,
                acted_by_user_id=current_user.id,
                note=note,
            ),
        )

        self.db.flush()
        return self.get_by_id(loan.id)

    def reject_loan_workflow_step(
        self,
        *,
        loan_id: int,
        note: str,
        current_user: User,
    ) -> CooperativeLoan:
        """
        Reject the current generic workflow step and synchronize loan status.
        """
        loan = self.get_by_id(loan_id)
        assert_request_is_actionable(loan.request)

        actor = WorkflowActor(user_id=current_user.id)

        reject_current_step(
            self.db,
            request_obj=loan.request,
            actor=actor,
            note=note,
            on_rejected=lambda db, request_obj, workflow: self._sync_loan_after_rejection(
                loan=loan,
                acted_by_user_id=current_user.id,
                note=note,
            ),
        )

        self.db.flush()
        return self.get_by_id(loan.id)

    def return_loan_for_correction(
        self,
        *,
        loan_id: int,
        note: str,
        current_user: User,
    ) -> CooperativeLoan:
        """
        Return the loan request for correction and synchronize loan status.
        """
        loan = self.get_by_id(loan_id)
        assert_request_is_actionable(loan.request)

        actor = WorkflowActor(user_id=current_user.id)

        return_current_step_for_correction(
            self.db,
            request_obj=loan.request,
            actor=actor,
            note=note,
            on_returned=lambda db, request_obj, workflow: self._sync_loan_after_return(
                loan=loan,
                acted_by_user_id=current_user.id,
                note=note,
            ),
        )

        self.db.flush()
        return self.get_by_id(loan.id)

    def comment_on_loan_workflow(
        self,
        *,
        loan_id: int,
        note: str,
        current_user: User,
    ) -> CooperativeLoan:
        """
        Add a non-terminal comment to the generic workflow linked to the loan.
        """
        loan = self.get_by_id(loan_id)
        actor = WorkflowActor(user_id=current_user.id)

        add_workflow_comment(
            self.db,
            request_obj=loan.request,
            actor=actor,
            note=note,
        )

        self._add_event(
            loan=loan,
            action="WORKFLOW_COMMENT",
            from_status=loan.status,
            to_status=loan.status,
            acted_by_user_id=current_user.id,
            note=note,
        )

        self.db.flush()
        return self.get_by_id(loan.id)

    def _sync_committee_side_effects(
        self,
        *,
        loan: CooperativeLoan,
        current_step_role,
        acted_by_user_id: int,
        note: Optional[str],
    ) -> None:
        """
        Mirror committee-related workflow approvals into loan committee records.

        Why this exists
        ---------------
        When a configured generic workflow step represents a committee actor,
        the generic workflow approval should also leave a committee-decision
        trace in the loan-domain table.
        """
        if current_step_role not in {
            CooperativeApprovalStepRole.LOAN_COMMITTEE_MEMBER,
            CooperativeApprovalStepRole.LOAN_COMMITTEE_CHAIR,
        }:
            return

        row = CooperativeLoanCommitteeDecision(
            loan_id=loan.id,
            decided_by_user_id=acted_by_user_id,
            decision=CooperativeLoanDecision.APPROVE,
            note=note,
            decided_at=_now(),
        )
        self.db.add(row)
        self.db.flush()

        self._add_event(
            loan=loan,
            action="COMMITTEE_WORKFLOW_STEP_APPROVED",
            from_status=loan.status,
            to_status=loan.status,
            acted_by_user_id=acted_by_user_id,
            note=note,
        )

    def _build_workflow_context(self, loan: CooperativeLoan) -> Dict[str, Any]:
        """
        Build a context dictionary for generic workflow condition evaluation.

        The workflow utility may use these values to decide whether certain
        conditional steps apply.
        """
        return {
            "amount_requested": float(loan.amount_requested or 0),
            "approved_amount": (
                float(loan.approved_amount or 0)
                if loan.approved_amount is not None
                else None
            ),
            "tenure_months": loan.tenure_months,
            "borrower_type": loan.borrower_type.value if loan.borrower_type else None,
            "guarantors_required": bool(loan.guarantors_required),
            "required_guarantors_count": loan.required_guarantors_count,
            "is_material_loan": bool(loan.is_material_loan),
            "requires_employee_non_member_verification": bool(
                loan.requires_employee_non_member_verification
            ),
            "status": loan.status.value if loan.status else None,
        }

    # =========================================================================
    # Post-approval loan lifecycle operations
    # =========================================================================

    def disburse_loan(
        self,
        *,
        loan_id: int,
        disbursement_reference: Optional[str],
        note: Optional[str],
        generate_schedule_if_missing: bool,
        schedule_start_date: Optional[date],
        current_user: User,
    ) -> CooperativeLoan:
        """
        Disburse an approved loan.

        This is a post-approval business operation and intentionally sits
        outside the generic approval engine.
        """
        loan = self.get_by_id(loan_id)

        if loan.status != CooperativeLoanStatus.APPROVED:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Only approved loans can be disbursed.",
            )

        if loan.approved_amount is None:
            loan.approved_amount = _quantize_money(loan.amount_requested)

        if loan.total_payable is None or loan.installment_amount is None:
            # Ensure computed financial terms exist before disbursement finalization.
            self.compute_loan_terms(
                loan_id=loan.id,
                principal_override=None,
                approved_amount_override=loan.approved_amount,
                note="Auto-computed at disbursement.",
                current_user=current_user,
            )
            loan = self.get_by_id(loan.id)

        previous = loan.status
        loan.status = CooperativeLoanStatus.DISBURSED
        loan.disbursed_at = _now()
        loan.disbursed_by_user_id = current_user.id
        loan.disbursement_reference = disbursement_reference

        self._add_event(
            loan=loan,
            action="LOAN_DISBURSED",
            from_status=previous,
            to_status=loan.status,
            acted_by_user_id=current_user.id,
            note=note or "Loan disbursed.",
        )

        if generate_schedule_if_missing and not loan.repayment_schedule:
            self.generate_repayment_schedule(
                loan_id=loan.id,
                start_date=schedule_start_date,
                replace_existing=False,
                current_user=current_user,
            )

        self.db.flush()
        return self.get_by_id(loan.id)

    def cancel_loan(
        self,
        *,
        loan_id: int,
        note: Optional[str],
        current_user: User,
    ) -> CooperativeLoan:
        """
        Cancel a loan where cancellation is still allowed.
        """
        loan = self.get_by_id(loan_id)

        if loan.status in {
            CooperativeLoanStatus.COMPLETED,
            CooperativeLoanStatus.DISBURSED,
            CooperativeLoanStatus.ACTIVE,
            CooperativeLoanStatus.DEFAULTED,
        }:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="This loan cannot be cancelled in its current state.",
            )

        previous = loan.status
        loan.status = CooperativeLoanStatus.CANCELLED

        if loan.request:
            loan.request.status = CooperativeRequestStatus.CANCELLED
            if loan.request.workflow:
                loan.request.workflow.status = CooperativeApprovalWorkflowStatus.CANCELLED
                loan.request.workflow.current_step_id = None
                loan.request.workflow.completed_at = _now()

        self._add_event(
            loan=loan,
            action="LOAN_CANCELLED",
            from_status=previous,
            to_status=loan.status,
            acted_by_user_id=current_user.id,
            note=note or "Loan cancelled.",
        )

        self.db.flush()
        return self.get_by_id(loan.id)

    def mark_defaulted(
        self,
        *,
        loan_id: int,
        note: Optional[str],
        current_user: User,
    ) -> CooperativeLoan:
        """
        Mark a disbursed/active loan as defaulted.
        """
        loan = self.get_by_id(loan_id)

        if loan.status not in {
            CooperativeLoanStatus.DISBURSED,
            CooperativeLoanStatus.ACTIVE,
        }:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Only disbursed or active loans can be marked defaulted.",
            )

        previous = loan.status
        loan.status = CooperativeLoanStatus.DEFAULTED

        self._add_event(
            loan=loan,
            action="LOAN_DEFAULTED",
            from_status=previous,
            to_status=loan.status,
            acted_by_user_id=current_user.id,
            note=note or "Loan marked as defaulted.",
        )

        self.db.flush()
        return self.get_by_id(loan.id)

    # =========================================================================
    # Approval details
    # =========================================================================

    def get_approval_details(self, loan_id: int) -> Dict[str, Any]:
        """
        Build generic workflow approval details for a loan.
        """
        loan = self.get_by_id(loan_id)

        if not loan.request:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Loan is not linked to a cooperative request.",
            )

        return build_cooperative_approval_details(
            self.db,
            request_obj=loan.request,
            domain_obj=loan,
            extra_context=self._build_workflow_context(loan),
        )