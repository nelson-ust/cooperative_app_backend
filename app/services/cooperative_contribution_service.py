#services/cooperative_contribution_service.py
from __future__ import annotations

"""
services/cooperative_contribution_service.py

Service layer for Cooperative Contribution Management.

Purpose
-------
This service orchestrates the complete contribution lifecycle and sits between
the route layer and the repository layer.

It implements the business logic required for:

1. payroll batch import
2. bulk contribution creation for selected employee contributors
3. direct contribution submission
4. multipart proof upload
5. contribution verification and rejection
6. idempotent posting into wallet and member ledger
7. cached balance recomputation
8. payment intent initialization
9. manual payment verification / reconciliation
10. webhook / callback reconciliation
11. download template generation for employee contributors yet to contribute
12. automatic email notification when a contribution is created or status changes
13. notification record persistence in CooperativeNotification

Architectural rules
-------------------
- Repository handles persistence only.
- Service handles:
  - orchestration
  - business rules
  - validation
  - S3 upload integration
  - SMTP email integration
  - transaction boundaries
  - audit logging coordination

Important business rules implemented here
-----------------------------------------
- Payroll/bulk imports create PENDING contribution rows.
- Direct contribution submission is intended primarily for NON_EMPLOYEE contributors.
- Only FINANCIAL_SECRETARY or superuser can verify or reject contributions.
- Verification may create:
    - CooperativeWalletTransaction
    - CooperativeMemberLedgerEntry
    - updated cached balances on CooperativeContributor
- Rejection must not affect balances.
- Payment attempt lifecycle is separate from the real contribution lifecycle.
- One payment should fulfill at most one real contribution.
- Posting is idempotent.
- Notification delivery failure should not undo a successful core financial action.
"""

import json
import os
import uuid
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
from typing import Any, Dict, List, Optional, Sequence, Tuple
from uuid import uuid4

from fastapi import HTTPException, UploadFile, status
from openpyxl import Workbook
from openpyxl.styles import Font

from app.configurations.logging_config import logger
from app.mail_utils.smtp_util import send_email
from app.models.all_models import (
    ActionEnum,
    CooperativeContribution,
    CooperativeContributionPaymentStatus,
    CooperativeContributionSource,
    CooperativeContributor,
    CooperativeMemberStatus,
    CooperativeMemberType,
    CooperativeNotificationChannel,
    CooperativeNotificationStatus,
    CooperativePaymentGateway,
    CooperativePaymentPurpose,
    CooperativeVerificationStatus,
)
from app.repositories.cooperative_contribution_repository import (
    CooperativeContributionRepository,
)
from app.schemas.cooperative_contribution_schemas import (
    BulkSelectedEmployeeContributionIn,
    BulkSelectedEmployeeContributionResult,
    CachedBalanceRecomputeResponse,
    ContributionActionResponse,
    ContributionListResponse,
    ContributionPaymentActionResponse,
    ContributionPaymentIntentIn,
    ContributionPaymentIntentOut,
    ContributionPaymentManualVerifyIn,
    ContributionPaymentRead,
    ContributionPaymentWebhookIn,
    ContributionPostResult,
    ContributionRead,
    ContributionRejectIn,
    ContributionReviewerNotifyIn,
    ContributionVerifyIn,
    DirectContributionCreateIn,
    EmployeeYetToContributeTemplateRequest,
    EmployeeYetToContributeTemplateResponse,
    EmployeeYetToContributeTemplateRow,
    PayrollContributionBatchIn,
    PayrollContributionBatchResult,
)
from app.utils.s3_utils import upload_file_to_s3


class CooperativeContributionService:
    """
    Application service for cooperative contribution workflows.

    This class owns all business rules for contribution processing and ensures
    that related records are created and updated consistently.
    """

    def __init__(self, repository: CooperativeContributionRepository) -> None:
        """
        Initialize the service.

        Args:
            repository: Contribution repository bound to the active DB session.
        """
        self.repository = repository

    # =========================================================================
    # INTERNAL HELPERS
    # =========================================================================

    @staticmethod
    def _normalize_decimal(value: Decimal | int | float | str) -> Decimal:
        """
        Normalize a numeric value to a two-decimal Decimal.

        Args:
            value: Numeric-like value.

        Returns:
            Quantized Decimal.
        """
        return Decimal(str(value)).quantize(Decimal("0.01"))

    @staticmethod
    def _safe_strip(value: Optional[str]) -> Optional[str]:
        """
        Strip an optional string safely.

        Args:
            value: Optional input string.

        Returns:
            Trimmed string or None.
        """
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @staticmethod
    def _build_contribution_reference_no(contribution_id: int) -> str:
        """
        Build a human-readable contribution reference.

        Args:
            contribution_id: Contribution primary key.

        Returns:
            Internal contribution reference string.
        """
        return f"COOP-CONTR-{contribution_id}"

    @staticmethod
    def _build_payment_reference(program_id: int, contributor_id: int) -> str:
        """
        Build a unique payment reference for a contribution payment attempt.

        Args:
            program_id: Cooperative program ID.
            contributor_id: Contributor ID.

        Returns:
            Payment reference string.
        """
        return f"COOP-PAY-{program_id}-{contributor_id}-{uuid4().hex[:12].upper()}"

    @staticmethod
    def _serialize_for_audit(payload: Dict[str, Any]) -> str:
        """
        Safely serialize a payload for audit logging.

        Args:
            payload: Dictionary to serialize.

        Returns:
            JSON string.
        """
        return json.dumps(payload, default=str)

    def _validate_program_exists(self, program_id: int):
        """
        Ensure the program exists.

        Args:
            program_id: Cooperative program ID.

        Returns:
            Program ORM row.

        Raises:
            HTTPException: If program is not found.
        """
        program = self.repository.get_program(program_id)
        if program is None:
            raise HTTPException(status_code=404, detail="Program not found.")
        return program

    def _validate_currency_if_provided(self, currency_id: Optional[int]) -> None:
        """
        Ensure the currency exists if supplied.

        Args:
            currency_id: Optional currency ID.

        Raises:
            HTTPException: If currency does not exist.
        """
        if currency_id is None:
            return

        currency = self.repository.get_currency(currency_id)
        if currency is None:
            raise HTTPException(status_code=404, detail="Currency not found.")

    def _ensure_financial_secretary(self, acting_user_id: int) -> None:
        """
        Ensure the acting user is authorized as FINANCIAL_SECRETARY or superuser.

        Args:
            acting_user_id: User performing the action.

        Raises:
            HTTPException: If user is not permitted.
        """
        user = self.repository.get_user_by_id(acting_user_id)
        if user is None:
            raise HTTPException(status_code=404, detail="Acting user not found.")

        if user.is_superuser:
            return

        if not self.repository.user_has_role(acting_user_id, "FINANCIAL_SECRETARY"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only FINANCIAL_SECRETARY can perform this action.",
            )

    def _validate_contributor_for_contribution(
        self,
        *,
        program_id: int,
        contributor_id: int,
        require_employee: Optional[bool] = None,
    ) -> CooperativeContributor:
        """
        Validate contributor eligibility for contribution operations.

        Checks:
        - contributor exists
        - contributor belongs to the supplied program
        - contributor is ACTIVE
        - optional employee / non-employee restriction

        Args:
            program_id: Cooperative program ID.
            contributor_id: Contributor ID.
            require_employee: If True, enforce EMPLOYEE.
                If False, enforce NON_EMPLOYEE.
                If None, do not enforce member type.

        Returns:
            Contributor ORM row.

        Raises:
            HTTPException: If validation fails.
        """
        contributor = self.repository.get_contributor_by_id(
            contributor_id,
            with_user=True,
            with_program=True,
            with_bank_account=True,
        )
        if contributor is None:
            raise HTTPException(status_code=404, detail="Contributor not found.")

        if contributor.program_id != program_id:
            raise HTTPException(
                status_code=400,
                detail="Contributor does not belong to the specified program.",
            )

        if contributor.member_status != CooperativeMemberStatus.ACTIVE:
            raise HTTPException(
                status_code=400,
                detail="Contributor is not active and cannot perform this operation.",
            )

        if require_employee is True and contributor.member_type != CooperativeMemberType.EMPLOYEE:
            raise HTTPException(
                status_code=400,
                detail="Only employee contributors are allowed for this operation.",
            )

        if require_employee is False and contributor.member_type != CooperativeMemberType.NON_EMPLOYEE:
            raise HTTPException(
                status_code=400,
                detail="This operation is restricted to non-employee contributors.",
            )

        return contributor

    def _upload_contribution_evidence(
        self,
        *,
        file: UploadFile,
        program_id: int,
        contributor_id: int,
    ) -> str:
        """
        Upload contribution proof/evidence to S3.

        Expected S3 helper signature
        ----------------------------
        This implementation assumes `upload_file_to_s3(file_obj, bucket_name, object_name)`
        based on the existing utility pattern.

        Args:
            file: Uploaded proof file.
            program_id: Cooperative program ID.
            contributor_id: Contributor ID.

        Returns:
            Stored S3 key or URL reference returned by the S3 helper.

        Raises:
            HTTPException: If upload fails or S3 bucket config is missing.
        """
        if file is None:
            raise HTTPException(status_code=400, detail="Evidence file is required.")

        filename = (file.filename or "evidence.bin").strip().replace(" ", "_")
        object_name = (
            f"cooperative/contributions/program_{program_id}/"
            f"contributor_{contributor_id}/{uuid.uuid4().hex}_{filename}"
        )

        bucket_name = os.getenv("S3_BUCKET_NAME") or os.getenv("AWS_S3_BUCKET_NAME")
        if not bucket_name:
            raise HTTPException(
                status_code=500,
                detail="S3 bucket is not configured.",
            )

        try:
            uploaded_ref = upload_file_to_s3(file.file, bucket_name, object_name)
            return uploaded_ref
        except HTTPException:
            raise
        except Exception as exc:
            logger.exception("Failed to upload contribution evidence: %s", exc)
            raise HTTPException(
                status_code=500,
                detail=f"Failed to upload contribution evidence: {exc}",
            ) from exc

    def recompute_contributor_cached_balances(
        self,
        contributor_id: int,
    ) -> CachedBalanceRecomputeResponse:
        """
        Recompute and return cached balances for a contributor.

        Args:
            contributor_id: Contributor ID.

        Returns:
            Cached balance recomputation response.

        Raises:
            HTTPException: If contributor does not exist.
        """
        try:
            contributor = self.repository.recompute_and_update_contributor_cached_balances(
                contributor_id
            )
            return CachedBalanceRecomputeResponse(
                contributor_id=contributor.id,
                contribution_balance_cached=self._normalize_decimal(
                    contributor.contribution_balance_cached or 0
                ),
                wallet_balance_cached=self._normalize_decimal(
                    contributor.wallet_balance_cached or 0
                ),
                outstanding_loan_balance_cached=self._normalize_decimal(
                    contributor.outstanding_loan_balance_cached or 0
                )
                if contributor.outstanding_loan_balance_cached is not None
                else None,
            )
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    # =========================================================================
    # EMAIL / NOTIFICATION HELPERS
    # =========================================================================

    def _compose_contribution_email(
        self,
        *,
        context: Dict[str, Any],
        event_label: str,
    ) -> Tuple[str, str, str]:
        """
        Compose subject, plain text body, and HTML body for a contribution email.

        Args:
            context: Notification context from repository.
            event_label: Label such as "created", "verified", or "rejected".

        Returns:
            Tuple of (subject, plain_body, html_body).
        """
        recipient_name = context.get("recipient_full_name") or "Contributor"
        program_name = context.get("program_name") or "Cooperative Program"
        amount = context.get("amount")
        currency_symbol = context.get("currency_symbol") or ""
        status_value = context.get("status") or "UNKNOWN"
        period_start = context.get("period_start")
        period_end = context.get("period_end")
        contribution_id = context.get("contribution_id")

        period_text = (
            f"{period_start} to {period_end}"
            if period_start and period_end
            else f"{period_start}" if period_start else "N/A"
        )

        subject = f"{program_name} Contribution Update"

        plain_body = (
            f"Hello {recipient_name},\n\n"
            f"Your contribution record has been {event_label}.\n"
            f"Amount: {currency_symbol}{amount}\n"
            f"Status: {status_value}\n"
            f"Period: {period_text}\n"
            f"Contribution ID: {contribution_id}\n\n"
            f"Regards,\n"
            f"{program_name}"
        )

        html_body = f"""
        <html>
          <body style="font-family: Arial, sans-serif; color: #333; line-height: 1.6;">
            <p>Hello <strong>{recipient_name}</strong>,</p>
            <p>Your contribution record has been <strong>{event_label}</strong>.</p>
            <ul>
              <li><strong>Amount:</strong> {currency_symbol}{amount}</li>
              <li><strong>Status:</strong> {status_value}</li>
              <li><strong>Period:</strong> {period_text}</li>
              <li><strong>Contribution ID:</strong> {contribution_id}</li>
            </ul>
            <p>Regards,<br>{program_name}</p>
          </body>
        </html>
        """

        return subject, plain_body, html_body

    def _send_contribution_email_and_record_notification(
        self,
        *,
        contribution_id: int,
        event_label: str,
    ) -> None:
        """
        Send contribution email and persist its notification record.

        Important behavior
        ------------------
        - Notification send failure must not undo the main contribution workflow.
        - This helper therefore never raises transport errors to callers.
        - It persists SENT or FAILED notification records for traceability.

        Args:
            contribution_id: Contribution ID.
            event_label: Event label like "created", "verified", or "rejected".
        """
        context = self.repository.get_contribution_notification_context(contribution_id)
        if context is None:
            return

        recipient_email = context.get("recipient_email")
        if not recipient_email:
            return

        subject, plain_body, html_body = self._compose_contribution_email(
            context=context,
            event_label=event_label,
        )

        try:
            sent_ok = send_email(
                recipient=recipient_email,
                subject=subject,
                html_body=html_body,
                plain_body=plain_body,
            )

            if sent_ok:
                self.repository.create_contribution_status_notification(
                    contribution_id=contribution_id,
                    channel=CooperativeNotificationChannel.EMAIL,
                    subject=subject,
                    message=plain_body,
                    status=CooperativeNotificationStatus.SENT,
                    sent_at=datetime.utcnow(),
                )
            else:
                self.repository.create_contribution_status_notification(
                    contribution_id=contribution_id,
                    channel=CooperativeNotificationChannel.EMAIL,
                    subject=subject,
                    message=plain_body,
                    status=CooperativeNotificationStatus.FAILED,
                    error_message="SMTP email delivery failed.",
                )
        except Exception as exc:
            logger.exception(
                "Failed to send contribution email notification for contribution_id=%s: %s",
                contribution_id,
                exc,
            )
            try:
                self.repository.create_contribution_status_notification(
                    contribution_id=contribution_id,
                    channel=CooperativeNotificationChannel.EMAIL,
                    subject=subject,
                    message=plain_body,
                    status=CooperativeNotificationStatus.FAILED,
                    error_message=str(exc),
                )
            except Exception:
                # We intentionally suppress any nested notification error because
                # contribution workflows must remain resilient.
                logger.exception(
                    "Failed to persist failed notification record for contribution_id=%s",
                    contribution_id,
                )

    # =========================================================================
    # IDEMPOTENT POSTING HELPERS
    # =========================================================================

    def _post_verified_contribution_if_needed(
        self,
        *,
        contribution_id: int,
        acting_user_id: int,
    ) -> ContributionPostResult:
        """
        Idempotently post a VERIFIED contribution into wallet and member ledger.

        Missing side(s) are created if only one side exists from an earlier
        partial failure.

        Args:
            contribution_id: Contribution ID to post.
            acting_user_id: User performing the action.

        Returns:
            Posting result including wallet/ledger IDs and updated cached balances.

        Raises:
            HTTPException: If contribution is not found or is not VERIFIED.
        """
        contribution = self.repository.get_contribution_by_id(
            contribution_id,
            with_related=True,
        )
        if contribution is None:
            raise HTTPException(status_code=404, detail="Contribution not found.")

        if contribution.status != CooperativeVerificationStatus.VERIFIED:
            raise HTTPException(
                status_code=400,
                detail="Only VERIFIED contributions can be posted.",
            )

        contributor = contribution.contributor
        if contributor is None:
            raise HTTPException(
                status_code=404,
                detail="Contribution contributor not found.",
            )

        existing_wallet = self.repository.find_existing_wallet_post_for_contribution(
            contribution.id
        )
        existing_ledger = self.repository.find_existing_ledger_post_for_contribution(
            contribution.id
        )

        current_wallet_before = self._normalize_decimal(
            contributor.wallet_balance_cached or 0
        )
        current_contrib_before = self._normalize_decimal(
            contributor.contribution_balance_cached or 0
        )

        wallet_tx = existing_wallet
        if wallet_tx is None:
            wallet_tx = self.repository.create_wallet_transaction_for_contribution(
                program_id=contribution.program_id,
                contributor_id=contribution.contributor_id,
                currency_id=contribution.currency_id,
                amount=self._normalize_decimal(contribution.amount),
                balance_before=current_wallet_before,
                balance_after=current_wallet_before
                + self._normalize_decimal(contribution.amount),
                created_by_user_id=acting_user_id,
                reference_id=contribution.id,
                narration=(
                    f"Verified contribution posted for period "
                    f"{contribution.period_start.isoformat()}"
                ),
            )

        ledger_entry = existing_ledger
        if ledger_entry is None:
            ledger_entry = self.repository.create_member_ledger_entry_for_contribution(
                program_id=contribution.program_id,
                contributor_id=contribution.contributor_id,
                amount=self._normalize_decimal(contribution.amount),
                entry_date=contribution.payment_date or contribution.period_start,
                balance_before=current_contrib_before,
                balance_after=current_contrib_before
                + self._normalize_decimal(contribution.amount),
                created_by_user_id=acting_user_id,
                reference_id=contribution.id,
                reference_no=self._build_contribution_reference_no(contribution.id),
                narration=(
                    f"Contribution posted for period "
                    f"{contribution.period_start.isoformat()}"
                ),
            )

        updated_balances = self.recompute_contributor_cached_balances(
            contribution.contributor_id
        )

        return ContributionPostResult(
            contribution_id=contribution.id,
            wallet_transaction_id=wallet_tx.id,
            ledger_entry_id=ledger_entry.id,
            contribution_balance_cached=updated_balances.contribution_balance_cached,
            wallet_balance_cached=updated_balances.wallet_balance_cached,
        )

    # =========================================================================
    # PAYROLL BATCH IMPORT
    # =========================================================================

    def import_payroll_batch(
        self,
        payload: PayrollContributionBatchIn,
        *,
        acting_user_id: int,
    ) -> PayrollContributionBatchResult:
        """
        Import payroll contributions as pending rows.

        Partial success
        ---------------
        Invalid or duplicate lines are skipped and returned in the response.

        Args:
            payload: Payroll batch payload.
            acting_user_id: User importing the batch.

        Returns:
            Batch import result summary.
        """
        self._validate_program_exists(payload.program_id)

        created_ids: List[int] = []
        skipped_reasons: List[str] = []

        try:
            for idx, line in enumerate(payload.lines, start=1):
                try:
                    self._validate_contributor_for_contribution(
                        program_id=payload.program_id,
                        contributor_id=line.contributor_id,
                        require_employee=True,
                    )

                    if line.currency_id is not None:
                        self._validate_currency_if_provided(line.currency_id)

                    existing = self.repository.find_contribution_for_period(
                        contributor_id=line.contributor_id,
                        period_start=line.period_start,
                    )
                    if existing:
                        skipped_reasons.append(
                            f"Line {idx}: contribution already exists for contributor "
                            f"{line.contributor_id} and period_start {line.period_start}."
                        )
                        continue

                    created = self.repository.create_contribution(
                        program_id=payload.program_id,
                        contributor_id=line.contributor_id,
                        source=CooperativeContributionSource.PAYROLL_DEDUCTION,
                        amount=self._normalize_decimal(line.amount),
                        period_start=line.period_start,
                        period_end=line.period_end,
                        payment_date=line.payment_date,
                        currency_id=line.currency_id,
                        evidence_s3_key=None,
                        evidence_note=self._safe_strip(line.evidence_note),
                        batch_reference=payload.batch_reference,
                        bulk_upload_reference=payload.bulk_upload_reference,
                        created_by_user_id=acting_user_id,
                        status=CooperativeVerificationStatus.PENDING,
                    )
                    created_ids.append(created.id)

                except HTTPException as exc:
                    skipped_reasons.append(f"Line {idx}: {exc.detail}")
                except Exception as exc:
                    skipped_reasons.append(f"Line {idx}: {exc}")

            self.repository.create_audit_log(
                user_id=acting_user_id,
                action=ActionEnum.CREATE,
                model="CooperativeContributionPayrollBatch",
                model_id=0,
                changes=self._serialize_for_audit(
                    {
                        "program_id": payload.program_id,
                        "batch_reference": payload.batch_reference,
                        "bulk_upload_reference": payload.bulk_upload_reference,
                        "created_count": len(created_ids),
                        "skipped_count": len(skipped_reasons),
                    }
                ),
            )

            for contribution_id in created_ids:
                self._send_contribution_email_and_record_notification(
                    contribution_id=contribution_id,
                    event_label="created",
                )

            self.repository.commit()

            return PayrollContributionBatchResult(
                created_count=len(created_ids),
                skipped_count=len(skipped_reasons),
                batch_reference=payload.batch_reference,
                bulk_upload_reference=payload.bulk_upload_reference,
                created_contribution_ids=created_ids,
                skipped_reasons=skipped_reasons,
            )

        except Exception as exc:
            self.repository.rollback()
            logger.exception("Failed to import payroll contribution batch: %s", exc)
            raise HTTPException(
                status_code=500,
                detail=f"Failed to import payroll contribution batch: {exc}",
            ) from exc

    # =========================================================================
    # BULK CREATION FOR SELECTED EMPLOYEE CONTRIBUTORS
    # =========================================================================

    def create_bulk_contributions_for_selected_employees(
        self,
        payload: BulkSelectedEmployeeContributionIn,
        *,
        acting_user_id: int,
    ) -> BulkSelectedEmployeeContributionResult:
        """
        Create pending contribution rows for selected employee contributors.

        Args:
            payload: Bulk selected employee contribution payload.
            acting_user_id: User performing the action.

        Returns:
            Bulk creation result summary.
        """
        self._validate_program_exists(payload.program_id)
        self._validate_currency_if_provided(payload.default_currency_id)

        created_rows: List[CooperativeContribution] = []
        skipped_reasons: List[str] = []

        try:
            normalized_lines: List[Dict[str, Any]] = []

            for idx, line in enumerate(payload.selected_lines, start=1):
                try:
                    self._validate_contributor_for_contribution(
                        program_id=payload.program_id,
                        contributor_id=line.contributor_id,
                        require_employee=True,
                    )

                    line_currency_id = line.currency_id or payload.default_currency_id
                    self._validate_currency_if_provided(line_currency_id)

                    existing = self.repository.find_contribution_for_period(
                        contributor_id=line.contributor_id,
                        period_start=line.period_start,
                    )
                    if existing:
                        skipped_reasons.append(
                            f"Line {idx}: contribution already exists for contributor "
                            f"{line.contributor_id} and period_start {line.period_start}."
                        )
                        continue

                    normalized_lines.append(
                        {
                            "contributor_id": line.contributor_id,
                            "amount": self._normalize_decimal(line.amount),
                            "period_start": line.period_start,
                            "period_end": line.period_end,
                            "payment_date": line.payment_date,
                            "currency_id": line_currency_id,
                            "evidence_s3_key": None,
                            "evidence_note": self._safe_strip(line.evidence_note),
                            "batch_reference": line.batch_reference
                            or payload.default_batch_reference,
                            "bulk_upload_reference": line.bulk_upload_reference
                            or payload.default_bulk_upload_reference,
                            "status": line.status or payload.default_status,
                            "source": line.source
                            or CooperativeContributionSource.PAYROLL_DEDUCTION,
                            "created_by_user_id": acting_user_id,
                        }
                    )

                except HTTPException as exc:
                    skipped_reasons.append(f"Line {idx}: {exc.detail}")
                except Exception as exc:
                    skipped_reasons.append(f"Line {idx}: {exc}")

            if normalized_lines:
                created_rows = self.repository.create_bulk_contributions_for_selected_employees(
                    program_id=payload.program_id,
                    selected_lines=normalized_lines,
                    created_by_user_id=acting_user_id,
                    default_currency_id=payload.default_currency_id,
                    default_batch_reference=payload.default_batch_reference,
                    default_bulk_upload_reference=payload.default_bulk_upload_reference,
                    default_status=payload.default_status,
                )

            self.repository.create_audit_log(
                user_id=acting_user_id,
                action=ActionEnum.CREATE,
                model="CooperativeContributionBulkCreateSelectedEmployees",
                model_id=0,
                changes=self._serialize_for_audit(
                    {
                        "program_id": payload.program_id,
                        "created_count": len(created_rows),
                        "skipped_count": len(skipped_reasons),
                        "default_batch_reference": payload.default_batch_reference,
                        "default_bulk_upload_reference": payload.default_bulk_upload_reference,
                    }
                ),
            )

            for row in created_rows:
                self._send_contribution_email_and_record_notification(
                    contribution_id=row.id,
                    event_label="created",
                )

            self.repository.commit()

            return BulkSelectedEmployeeContributionResult(
                created_count=len(created_rows),
                skipped_count=len(skipped_reasons),
                created_contribution_ids=[row.id for row in created_rows],
                skipped_reasons=skipped_reasons,
            )

        except Exception as exc:
            self.repository.rollback()
            logger.exception(
                "Failed to create bulk contributions for selected employee contributors: %s",
                exc,
            )
            raise HTTPException(
                status_code=500,
                detail=(
                    "Failed to create bulk contributions for selected employee "
                    f"contributors: {exc}"
                ),
            ) from exc

    # =========================================================================
    # DIRECT CONTRIBUTION SUBMISSION
    # =========================================================================

    def submit_direct_contribution(
        self,
        payload: DirectContributionCreateIn,
        *,
        acting_user_id: int,
        evidence_file: Optional[UploadFile] = None,
    ) -> ContributionActionResponse:
        """
        Submit a direct contribution.

        Intended behavior
        -----------------
        - Usually used for NON_EMPLOYEE contributors
        - Creates a PENDING contribution row
        - Uploads proof if file is supplied
        - Sends an automatic notification email

        Args:
            payload: Direct contribution payload.
            acting_user_id: User creating the contribution.
            evidence_file: Optional uploaded file.

        Returns:
            Contribution action response.
        """
        self._validate_program_exists(payload.program_id)
        self._validate_currency_if_provided(payload.currency_id)

        self._validate_contributor_for_contribution(
            program_id=payload.program_id,
            contributor_id=payload.contributor_id,
            require_employee=False,
        )

        existing = self.repository.find_contribution_for_period(
            contributor_id=payload.contributor_id,
            period_start=payload.period_start,
        )
        if existing:
            raise HTTPException(
                status_code=409,
                detail=(
                    "A contribution already exists for this contributor and "
                    "contribution period."
                ),
            )

        evidence_s3_key: Optional[str] = None
        if evidence_file is not None:
            evidence_s3_key = self._upload_contribution_evidence(
                file=evidence_file,
                program_id=payload.program_id,
                contributor_id=payload.contributor_id,
            )

        try:
            contribution = self.repository.create_contribution(
                program_id=payload.program_id,
                contributor_id=payload.contributor_id,
                source=payload.source,
                amount=self._normalize_decimal(payload.amount),
                period_start=payload.period_start,
                period_end=payload.period_end,
                payment_date=payload.payment_date,
                currency_id=payload.currency_id,
                evidence_s3_key=evidence_s3_key,
                evidence_note=self._safe_strip(payload.evidence_note),
                batch_reference=None,
                bulk_upload_reference=None,
                created_by_user_id=acting_user_id,
                status=CooperativeVerificationStatus.PENDING,
            )

            self.repository.create_audit_log(
                user_id=acting_user_id,
                action=ActionEnum.CREATE,
                model="CooperativeContribution",
                model_id=contribution.id,
                changes=self._serialize_for_audit(
                    {
                        "program_id": contribution.program_id,
                        "contributor_id": contribution.contributor_id,
                        "source": contribution.source.value,
                        "status": contribution.status.value,
                        "amount": str(contribution.amount),
                        "period_start": contribution.period_start.isoformat(),
                    }
                ),
            )

            self._send_contribution_email_and_record_notification(
                contribution_id=contribution.id,
                event_label="created",
            )

            self.repository.commit()

            fresh = self.repository.get_contribution_by_id(
                contribution.id,
                with_related=True,
            )
            return ContributionActionResponse(
                message="Direct contribution submitted successfully and is pending verification.",
                contribution=ContributionRead.model_validate(fresh),
                post_result=None,
            )

        except Exception as exc:
            self.repository.rollback()
            logger.exception("Failed to submit direct contribution: %s", exc)
            raise HTTPException(
                status_code=500,
                detail=f"Failed to submit direct contribution: {exc}",
            ) from exc

    # =========================================================================
    # VERIFICATION / REJECTION
    # =========================================================================

    def verify_contribution(
        self,
        contribution_id: int,
        payload: ContributionVerifyIn,
        *,
        acting_user_id: int,
    ) -> ContributionActionResponse:
        """
        Verify and post a contribution.

        Effects
        -------
        - status becomes VERIFIED
        - optional payment verification record is created
        - contribution is posted idempotently into wallet and ledger
        - cached balances are recomputed
        - contributor is notified by email

        Args:
            contribution_id: Contribution ID.
            payload: Verification payload.
            acting_user_id: Reviewer user ID.

        Returns:
            Contribution action response including posting result.
        """
        self._ensure_financial_secretary(acting_user_id)

        contribution = self.repository.get_contribution_by_id(
            contribution_id,
            with_related=True,
        )
        if contribution is None:
            raise HTTPException(status_code=404, detail="Contribution not found.")

        if contribution.status == CooperativeVerificationStatus.REJECTED:
            raise HTTPException(
                status_code=400,
                detail="Rejected contribution cannot be verified directly.",
            )

        try:
            if contribution.status == CooperativeVerificationStatus.PENDING:
                self.repository.mark_contribution_verified(
                    contribution,
                    verified_by_user_id=acting_user_id,
                )

            if payload.note:
                self.repository.append_contribution_note(
                    contribution,
                    f"VERIFIER_NOTE: {payload.note.strip()}",
                )

            if payload.create_payment_verification_record:
                self.repository.create_payment_verification(
                    program_id=contribution.program_id,
                    purpose=CooperativePaymentPurpose.CONTRIBUTION,
                    verification_status=CooperativeVerificationStatus.VERIFIED,
                    contributor_id=contribution.contributor_id,
                    amount=self._normalize_decimal(contribution.amount),
                    currency_id=contribution.currency_id,
                    payment_reference=self._safe_strip(payload.payment_reference),
                    payment_channel=self._safe_strip(payload.payment_channel),
                    gateway_name=self._safe_strip(payload.gateway_name),
                    gateway_event_id=self._safe_strip(payload.gateway_event_id),
                    evidence_url=contribution.evidence_s3_key,
                    note=self._safe_strip(payload.note),
                    contribution_id=contribution.id,
                    loan_repayment_id=None,
                    verified_by_user_id=acting_user_id,
                )

            post_result = self._post_verified_contribution_if_needed(
                contribution_id=contribution.id,
                acting_user_id=acting_user_id,
            )

            self.repository.create_audit_log(
                user_id=acting_user_id,
                action=ActionEnum.APPROVE,
                model="CooperativeContribution",
                model_id=contribution.id,
                changes=self._serialize_for_audit(
                    {
                        "status": "VERIFIED",
                        "wallet_transaction_id": post_result.wallet_transaction_id,
                        "ledger_entry_id": post_result.ledger_entry_id,
                    }
                ),
            )

            self._send_contribution_email_and_record_notification(
                contribution_id=contribution.id,
                event_label="verified",
            )

            self.repository.commit()

            fresh = self.repository.get_contribution_by_id(
                contribution.id,
                with_related=True,
            )
            return ContributionActionResponse(
                message="Contribution verified and posted successfully.",
                contribution=ContributionRead.model_validate(fresh),
                post_result=post_result,
            )

        except Exception as exc:
            self.repository.rollback()
            logger.exception("Failed to verify contribution: %s", exc)
            raise HTTPException(
                status_code=500,
                detail=f"Failed to verify contribution: {exc}",
            ) from exc

    def reject_contribution(
        self,
        contribution_id: int,
        payload: ContributionRejectIn,
        *,
        acting_user_id: int,
    ) -> ContributionActionResponse:
        """
        Reject a contribution without affecting balances.

        Effects
        -------
        - status becomes REJECTED
        - rejection reason is captured
        - payment verification row may be created as rejected
        - contributor is notified by email
        - no wallet or ledger posting occurs

        Args:
            contribution_id: Contribution ID.
            payload: Rejection payload.
            acting_user_id: Reviewer user ID.

        Returns:
            Contribution action response.
        """
        self._ensure_financial_secretary(acting_user_id)

        contribution = self.repository.get_contribution_by_id(
            contribution_id,
            with_related=True,
        )
        if contribution is None:
            raise HTTPException(status_code=404, detail="Contribution not found.")

        if contribution.status == CooperativeVerificationStatus.VERIFIED:
            raise HTTPException(
                status_code=400,
                detail="Verified contribution cannot be rejected.",
            )

        try:
            self.repository.mark_contribution_rejected(
                contribution,
                verified_by_user_id=acting_user_id,
                rejection_reason=payload.rejection_reason,
            )

            self.repository.create_payment_verification(
                program_id=contribution.program_id,
                purpose=CooperativePaymentPurpose.CONTRIBUTION,
                verification_status=CooperativeVerificationStatus.REJECTED,
                contributor_id=contribution.contributor_id,
                amount=self._normalize_decimal(contribution.amount),
                currency_id=contribution.currency_id,
                payment_reference=None,
                payment_channel=None,
                gateway_name=None,
                gateway_event_id=None,
                evidence_url=contribution.evidence_s3_key,
                note=None,
                contribution_id=contribution.id,
                loan_repayment_id=None,
                verified_by_user_id=acting_user_id,
                rejection_reason=payload.rejection_reason,
            )

            self.repository.create_audit_log(
                user_id=acting_user_id,
                action=ActionEnum.REJECT,
                model="CooperativeContribution",
                model_id=contribution.id,
                changes=self._serialize_for_audit(
                    {
                        "status": "REJECTED",
                        "rejection_reason": payload.rejection_reason,
                    }
                ),
            )

            self._send_contribution_email_and_record_notification(
                contribution_id=contribution.id,
                event_label="rejected",
            )

            self.repository.commit()

            fresh = self.repository.get_contribution_by_id(
                contribution.id,
                with_related=True,
            )
            return ContributionActionResponse(
                message="Contribution rejected successfully.",
                contribution=ContributionRead.model_validate(fresh),
                post_result=None,
            )

        except Exception as exc:
            self.repository.rollback()
            logger.exception("Failed to reject contribution: %s", exc)
            raise HTTPException(
                status_code=500,
                detail=f"Failed to reject contribution: {exc}",
            ) from exc

    # =========================================================================
    # PAYMENT INTENT INITIALIZATION
    # =========================================================================

    def initialize_payment_intent(
        self,
        payload: ContributionPaymentIntentIn,
        *,
        acting_user_id: int,
    ) -> ContributionPaymentIntentOut:
        """
        Initialize a contribution payment attempt.

        Important
        ---------
        This creates a payment record but not a verified contribution yet.

        Args:
            payload: Payment intent payload.
            acting_user_id: User performing the action.

        Returns:
            Payment intent response.
        """
        self._validate_program_exists(payload.program_id)
        self._validate_currency_if_provided(payload.currency_id)

        self._validate_contributor_for_contribution(
            program_id=payload.program_id,
            contributor_id=payload.contributor_id,
            require_employee=False,
        )

        reference = self._build_payment_reference(
            payload.program_id,
            payload.contributor_id,
        )
        authorization_url = f"https://paystack.com/pay/{reference.lower()}"
        access_code = uuid4().hex[:16]

        try:
            payment = self.repository.create_contribution_payment(
                program_id=payload.program_id,
                contributor_id=payload.contributor_id,
                gateway=payload.gateway,
                reference=reference,
                access_code=access_code,
                authorization_url=authorization_url,
                gateway_customer_code=None,
                source=payload.source,
                status=CooperativeContributionPaymentStatus.INITIALIZED,
                currency_id=payload.currency_id,
                amount=self._normalize_decimal(payload.amount),
                period_start=payload.period_start,
                period_end=payload.period_end,
                payment_date=payload.payment_date,
                evidence_note=self._safe_strip(payload.evidence_note),
                payer_email=self._safe_strip(payload.payer_email),
                payer_phone=self._safe_strip(payload.payer_phone),
                created_by_user_id=acting_user_id,
                initialization_payload_json={
                    "program_id": payload.program_id,
                    "contributor_id": payload.contributor_id,
                    "amount": str(self._normalize_decimal(payload.amount)),
                    "period_start": payload.period_start.isoformat(),
                    "period_end": payload.period_end.isoformat()
                    if payload.period_end
                    else None,
                },
            )

            self.repository.create_audit_log(
                user_id=acting_user_id,
                action=ActionEnum.CREATE,
                model="CooperativeContributionPayment",
                model_id=payment.id,
                changes=self._serialize_for_audit(
                    {
                        "reference": payment.reference,
                        "gateway": payment.gateway.value,
                        "status": payment.status.value,
                        "amount": str(payment.amount),
                    }
                ),
            )

            self.repository.commit()

            return ContributionPaymentIntentOut(
                id=payment.id,
                reference=payment.reference,
                gateway=payment.gateway,
                status=payment.status,
                amount=self._normalize_decimal(payment.amount),
                authorization_url=payment.authorization_url,
                access_code=payment.access_code,
            )

        except Exception as exc:
            self.repository.rollback()
            logger.exception(
                "Failed to initialize contribution payment intent: %s",
                exc,
            )
            raise HTTPException(
                status_code=500,
                detail=f"Failed to initialize contribution payment intent: {exc}",
            ) from exc

    # =========================================================================
    # PAYMENT FULFILLMENT HELPER
    # =========================================================================

    def _fulfill_payment_into_contribution_if_needed(
        self,
        *,
        payment_reference: str,
        acting_user_id: Optional[int],
        create_real_contribution: bool,
    ) -> Tuple[Optional[CooperativeContribution], Optional[ContributionPostResult]]:
        """
        Fulfill a successful payment attempt into a real contribution if needed.

        Rules
        -----
        - A payment should fulfill at most one real contribution.
        - If already linked, reuse the linked contribution.
        - If a contribution already exists for the contributor/period, link to it.
        - Otherwise create a VERIFIED contribution and post it idempotently.

        Args:
            payment_reference: Payment reference.
            acting_user_id: Actor user ID.
            create_real_contribution: Whether fulfillment should happen.

        Returns:
            Tuple of (fulfilled contribution or None, post result or None).
        """
        payment = self.repository.get_payment_by_reference(payment_reference)
        if payment is None:
            raise HTTPException(status_code=404, detail="Payment record not found.")

        if payment.status != CooperativeContributionPaymentStatus.SUCCESS:
            raise HTTPException(
                status_code=400,
                detail="Only SUCCESS payment attempts can fulfill a real contribution.",
            )

        if not create_real_contribution:
            return None, None

        # If already linked to a contribution, ensure posting is completed idempotently.
        if payment.contribution_id:
            contribution = self.repository.get_contribution_by_id(
                payment.contribution_id,
                with_related=True,
            )
            if contribution is None:
                raise HTTPException(
                    status_code=404,
                    detail="Linked contribution not found for successful payment.",
                )

            post_result = self._post_verified_contribution_if_needed(
                contribution_id=payment.contribution_id,
                acting_user_id=acting_user_id or 0,
            )
            return contribution, post_result

        # Try to reuse an existing contribution for this contributor/period.
        existing = self.repository.find_contribution_for_period(
            contributor_id=payment.contributor_id,
            period_start=payment.period_start,
        )
        if existing:
            self.repository.update_payment_reconciliation(
                payment,
                status=payment.status,
                gateway_status=payment.gateway_status,
                amount_paid=payment.amount_paid,
                gateway_amount_paid_subunit=payment.gateway_amount_paid_subunit,
                payment_date=payment.payment_date,
                contribution_id=existing.id,
                fulfilled_by_user_id=acting_user_id,
            )

            if existing.status == CooperativeVerificationStatus.PENDING:
                self.repository.mark_contribution_verified(
                    existing,
                    verified_by_user_id=acting_user_id
                    or existing.created_by_user_id
                    or 0,
                )

            contribution = self.repository.get_contribution_by_id(
                existing.id,
                with_related=True,
            )
            post_result = self._post_verified_contribution_if_needed(
                contribution_id=existing.id,
                acting_user_id=acting_user_id or existing.created_by_user_id or 0,
            )
            return contribution, post_result

        # Otherwise create a brand-new VERIFIED contribution from the successful payment.
        contribution = self.repository.create_contribution(
            program_id=payment.program_id,
            contributor_id=payment.contributor_id,
            source=payment.source,
            amount=self._normalize_decimal(payment.amount_paid or payment.amount),
            period_start=payment.period_start,
            period_end=payment.period_end,
            payment_date=payment.payment_date,
            currency_id=payment.currency_id,
            evidence_s3_key=None,
            evidence_note=payment.evidence_note,
            batch_reference=None,
            bulk_upload_reference=None,
            created_by_user_id=acting_user_id,
            status=CooperativeVerificationStatus.VERIFIED,
        )

        self.repository.mark_contribution_verified(
            contribution,
            verified_by_user_id=acting_user_id or contribution.created_by_user_id or 0,
        )

        self.repository.update_payment_reconciliation(
            payment,
            status=payment.status,
            gateway_status=payment.gateway_status,
            amount_paid=payment.amount_paid,
            gateway_amount_paid_subunit=payment.gateway_amount_paid_subunit,
            payment_date=payment.payment_date,
            contribution_id=contribution.id,
            fulfilled_by_user_id=acting_user_id,
        )

        post_result = self._post_verified_contribution_if_needed(
            contribution_id=contribution.id,
            acting_user_id=acting_user_id or contribution.created_by_user_id or 0,
        )

        # Send contribution-created email because a real contribution now exists.
        self._send_contribution_email_and_record_notification(
            contribution_id=contribution.id,
            event_label="created",
        )

        fresh = self.repository.get_contribution_by_id(
            contribution.id,
            with_related=True,
        )
        return fresh, post_result

    # =========================================================================
    # MANUAL PAYMENT VERIFICATION / RECONCILIATION
    # =========================================================================

    def manual_verify_payment(
        self,
        payload: ContributionPaymentManualVerifyIn,
        *,
        acting_user_id: int,
    ) -> ContributionPaymentActionResponse:
        """
        Manually verify or reconcile a payment attempt.

        Args:
            payload: Manual verification payload.
            acting_user_id: Reviewer user ID.

        Returns:
            Payment action response.
        """
        self._ensure_financial_secretary(acting_user_id)

        payment = self.repository.get_payment_by_reference(payload.payment_reference)
        if payment is None:
            raise HTTPException(status_code=404, detail="Payment record not found.")

        normalized_gateway_status = payload.gateway_status.strip().lower()
        new_status = (
            CooperativeContributionPaymentStatus.SUCCESS
            if normalized_gateway_status in {"success", "successful", "paid", "completed"}
            else CooperativeContributionPaymentStatus.FAILED
        )

        try:
            self.repository.update_payment_reconciliation(
                payment,
                status=new_status,
                gateway_status=payload.gateway_status,
                amount_paid=self._normalize_decimal(payload.amount_paid),
                gateway_amount_paid_subunit=payload.gateway_amount_paid_subunit,
                payment_date=payload.payment_date,
                verification_attempted_at=datetime.utcnow(),
                verified_at=datetime.utcnow(),
                paid_at=datetime.utcnow()
                if new_status == CooperativeContributionPaymentStatus.SUCCESS
                else None,
                failure_reason=(
                    None
                    if new_status == CooperativeContributionPaymentStatus.SUCCESS
                    else f"Manual verification marked payment as {payload.gateway_status}"
                ),
            )

            self.repository.create_payment_verification(
                program_id=payment.program_id,
                purpose=CooperativePaymentPurpose.CONTRIBUTION,
                verification_status=(
                    CooperativeVerificationStatus.VERIFIED
                    if new_status == CooperativeContributionPaymentStatus.SUCCESS
                    else CooperativeVerificationStatus.REJECTED
                ),
                contributor_id=payment.contributor_id,
                amount=self._normalize_decimal(payload.amount_paid),
                currency_id=payment.currency_id,
                payment_reference=payment.reference,
                payment_channel="MANUAL_RECONCILIATION",
                gateway_name=payment.gateway.value,
                gateway_event_id=None,
                evidence_url=None,
                note=self._safe_strip(payload.note),
                contribution_id=payment.contribution_id,
                loan_repayment_id=None,
                verified_by_user_id=acting_user_id,
                rejection_reason=(
                    None
                    if new_status == CooperativeContributionPaymentStatus.SUCCESS
                    else f"Payment manual verification marked as {payload.gateway_status}"
                ),
            )

            fulfilled_contribution = None
            if new_status == CooperativeContributionPaymentStatus.SUCCESS:
                fulfilled_contribution, _ = self._fulfill_payment_into_contribution_if_needed(
                    payment_reference=payment.reference,
                    acting_user_id=acting_user_id,
                    create_real_contribution=payload.create_real_contribution,
                )

            self.repository.create_audit_log(
                user_id=acting_user_id,
                action=(
                    ActionEnum.APPROVE
                    if new_status == CooperativeContributionPaymentStatus.SUCCESS
                    else ActionEnum.REJECT
                ),
                model="CooperativeContributionPayment",
                model_id=payment.id,
                changes=self._serialize_for_audit(
                    {
                        "reference": payment.reference,
                        "new_status": new_status.value,
                        "create_real_contribution": payload.create_real_contribution,
                    }
                ),
            )

            self.repository.commit()

            fresh_payment = self.repository.get_payment_by_reference(payment.reference)
            return ContributionPaymentActionResponse(
                message=(
                    "Payment verified successfully."
                    if new_status == CooperativeContributionPaymentStatus.SUCCESS
                    else "Payment marked as failed."
                ),
                payment=ContributionPaymentRead.model_validate(fresh_payment),
                fulfilled_contribution=(
                    ContributionRead.model_validate(fulfilled_contribution)
                    if fulfilled_contribution
                    else None
                ),
            )

        except Exception as exc:
            self.repository.rollback()
            logger.exception("Failed to manually verify contribution payment: %s", exc)
            raise HTTPException(
                status_code=500,
                detail=f"Failed to manually verify contribution payment: {exc}",
            ) from exc

    # =========================================================================
    # WEBHOOK / CALLBACK RECONCILIATION
    # =========================================================================

    def reconcile_payment_webhook(
        self,
        payload: ContributionPaymentWebhookIn,
        *,
        acting_user_id: Optional[int] = None,
    ) -> ContributionPaymentActionResponse:
        """
        Reconcile a contribution payment using webhook/callback payload.

        Notes
        -----
        - This method is transport-neutral.
        - Gateway signature validation should be added in the route or a dedicated
          security utility when integrating a live provider.

        Args:
            payload: Webhook reconciliation payload.
            acting_user_id: Optional actor user ID if the reconciliation is being
                performed by an authenticated internal user.

        Returns:
            Payment action response.
        """
        payment = self.repository.get_payment_by_reference(payload.reference)
        if payment is None:
            raise HTTPException(status_code=404, detail="Payment record not found.")

        normalized_gateway_status = payload.gateway_status.strip().lower()
        new_status = (
            CooperativeContributionPaymentStatus.SUCCESS
            if normalized_gateway_status in {"success", "successful", "paid", "completed"}
            else CooperativeContributionPaymentStatus.FAILED
        )

        try:
            amount_paid = (
                self._normalize_decimal(payload.amount_paid)
                if payload.amount_paid is not None
                else self._normalize_decimal(payment.amount)
            )

            self.repository.update_payment_reconciliation(
                payment,
                status=new_status,
                gateway_status=payload.gateway_status,
                amount_paid=amount_paid,
                gateway_amount_paid_subunit=payload.gateway_amount_paid_subunit,
                payment_date=payload.payment_date,
                webhook_received_at=datetime.utcnow(),
                verified_at=datetime.utcnow(),
                paid_at=datetime.utcnow()
                if new_status == CooperativeContributionPaymentStatus.SUCCESS
                else None,
                gateway_response_json=payload.raw_payload,
                failure_reason=(
                    None
                    if new_status == CooperativeContributionPaymentStatus.SUCCESS
                    else f"Webhook reconciliation marked payment as {payload.gateway_status}"
                ),
            )

            self.repository.create_payment_verification(
                program_id=payment.program_id,
                purpose=CooperativePaymentPurpose.CONTRIBUTION,
                verification_status=(
                    CooperativeVerificationStatus.VERIFIED
                    if new_status == CooperativeContributionPaymentStatus.SUCCESS
                    else CooperativeVerificationStatus.REJECTED
                ),
                contributor_id=payment.contributor_id,
                amount=amount_paid,
                currency_id=payment.currency_id,
                payment_reference=payment.reference,
                payment_channel="WEBHOOK",
                gateway_name=payment.gateway.value,
                gateway_event_id=None,
                evidence_url=None,
                note=json.dumps(payload.raw_payload, default=str)
                if payload.raw_payload
                else None,
                contribution_id=payment.contribution_id,
                loan_repayment_id=None,
                verified_by_user_id=acting_user_id,
                rejection_reason=(
                    None
                    if new_status == CooperativeContributionPaymentStatus.SUCCESS
                    else f"Webhook reconciliation marked payment as {payload.gateway_status}"
                ),
            )

            fulfilled_contribution = None
            if new_status == CooperativeContributionPaymentStatus.SUCCESS:
                fulfilled_contribution, _ = self._fulfill_payment_into_contribution_if_needed(
                    payment_reference=payment.reference,
                    acting_user_id=acting_user_id,
                    create_real_contribution=True,
                )

            self.repository.commit()

            fresh_payment = self.repository.get_payment_by_reference(payment.reference)
            return ContributionPaymentActionResponse(
                message=(
                    "Webhook reconciled successfully."
                    if new_status == CooperativeContributionPaymentStatus.SUCCESS
                    else "Webhook marked payment as failed."
                ),
                payment=ContributionPaymentRead.model_validate(fresh_payment),
                fulfilled_contribution=(
                    ContributionRead.model_validate(fulfilled_contribution)
                    if fulfilled_contribution
                    else None
                ),
            )

        except Exception as exc:
            self.repository.rollback()
            logger.exception("Failed to reconcile contribution payment webhook: %s", exc)
            raise HTTPException(
                status_code=500,
                detail=f"Failed to reconcile contribution payment webhook: {exc}",
            ) from exc

    # =========================================================================
    # TEMPLATE / DOWNLOAD SUPPORT
    # =========================================================================

    def preview_employee_contribution_template(
        self,
        payload: EmployeeYetToContributeTemplateRequest,
    ) -> EmployeeYetToContributeTemplateResponse:
        """
        Preview employee contributors yet to contribute for a target period.

        This is useful for UI preview before Excel download.

        Args:
            payload: Template request payload.

        Returns:
            Template preview response.
        """
        self._validate_program_exists(payload.program_id)

        rows = self.repository.get_employee_contributor_download_rows_for_period(
            program_id=payload.program_id,
            period_start=payload.period_start,
            include_default_amount=payload.include_default_amount,
            contributor_ids=payload.contributor_ids,
            include_inactive_users=payload.include_inactive_users,
        )

        return EmployeeYetToContributeTemplateResponse(
            total=len(rows),
            items=[EmployeeYetToContributeTemplateRow(**row) for row in rows],
        )

    def generate_employee_contribution_template_excel(
        self,
        payload: EmployeeYetToContributeTemplateRequest,
    ) -> Tuple[bytes, str]:
        """
        Generate an Excel template for employee contributors yet to contribute.

        Args:
            payload: Template request payload.

        Returns:
            Tuple of file bytes and suggested filename.
        """
        preview = self.preview_employee_contribution_template(payload)

        headers = [
            "contributor_id",
            "membership_no",
            "member_type",
            "member_status",
            "membership_class",
            "first_name",
            "last_name",
            "other_names",
            "full_name",
            "email",
            "phone_number",
            "organization_staff_code",
            "former_staff_code",
            "former_department",
            "former_designation",
            "joined_on",
            "monthly_contribution_amount",
            "suggested_amount",
            "period_start",
            "period_end",
            "payment_date",
            "batch_reference",
            "bulk_upload_reference",
            "evidence_note",
        ]

        try:
            workbook = Workbook()
            sheet = workbook.active
            sheet.title = "Employee Contribution Template"

            for col_idx, header in enumerate(headers, start=1):
                cell = sheet.cell(row=1, column=col_idx, value=header)
                cell.font = Font(bold=True)

            for row_idx, row_data in enumerate(preview.items, start=2):
                row_dict = row_data.model_dump()
                for col_idx, header in enumerate(headers, start=1):
                    sheet.cell(row=row_idx, column=col_idx, value=row_dict.get(header))

            sheet.freeze_panes = "A2"

            for column_cells in sheet.columns:
                max_length = 0
                column_letter = column_cells[0].column_letter
                for cell in column_cells:
                    value = "" if cell.value is None else str(cell.value)
                    max_length = max(max_length, len(value))
                sheet.column_dimensions[column_letter].width = min(max_length + 2, 40)

            buffer = BytesIO()
            workbook.save(buffer)
            buffer.seek(0)

            filename = (
                f"employee_contributors_yet_to_contribute_"
                f"{payload.period_start.isoformat()}.xlsx"
            )
            return buffer.getvalue(), filename

        except Exception as exc:
            logger.exception(
                "Failed to generate employee contribution template Excel: %s",
                exc,
            )
            raise HTTPException(
                status_code=500,
                detail=f"Failed to generate employee contribution template Excel: {exc}",
            ) from exc

    # =========================================================================
    # READ / LIST HELPERS
    # =========================================================================

    def get_contribution(
        self,
        contribution_id: int,
    ) -> ContributionRead:
        """
        Get a single contribution by ID.

        Args:
            contribution_id: Contribution ID.

        Returns:
            Contribution read schema.
        """
        contribution = self.repository.get_contribution_by_id(
            contribution_id,
            with_related=True,
        )
        if contribution is None:
            raise HTTPException(status_code=404, detail="Contribution not found.")
        return ContributionRead.model_validate(contribution)

    def list_contributions(
        self,
        *,
        program_id: Optional[int] = None,
        contributor_id: Optional[int] = None,
        status: Optional[CooperativeVerificationStatus] = None,
        source: Optional[CooperativeContributionSource] = None,
        batch_reference: Optional[str] = None,
        bulk_upload_reference: Optional[str] = None,
        payment_date_from: Optional[date] = None,
        payment_date_to: Optional[date] = None,
        period_start_from: Optional[date] = None,
        period_start_to: Optional[date] = None,
        search_term: Optional[str] = None,
        skip: int = 0,
        limit: int = 100,
    ) -> ContributionListResponse:
        """
        List contributions using repository filters.

        Args:
            program_id: Optional program filter.
            contributor_id: Optional contributor filter.
            status: Optional contribution status filter.
            source: Optional contribution source filter.
            batch_reference: Optional batch reference.
            bulk_upload_reference: Optional upload reference.
            payment_date_from: Optional payment date lower bound.
            payment_date_to: Optional payment date upper bound.
            period_start_from: Optional period start lower bound.
            period_start_to: Optional period start upper bound.
            search_term: Optional text search.
            skip: Pagination offset.
            limit: Pagination limit.

        Returns:
            Contribution list response.
        """
        total, items = self.repository.list_contributions(
            program_id=program_id,
            contributor_id=contributor_id,
            status=status,
            source=source,
            batch_reference=batch_reference,
            bulk_upload_reference=bulk_upload_reference,
            payment_date_from=payment_date_from,
            payment_date_to=payment_date_to,
            period_start_from=period_start_from,
            period_start_to=period_start_to,
            search_term=search_term,
            skip=skip,
            limit=limit,
        )
        return ContributionListResponse(
            total=total,
            items=[ContributionRead.model_validate(item) for item in items],
        )

    # =========================================================================
    # REVIEWER NOTIFICATION SUPPORT
    # =========================================================================

    def notify_reviewer(
        self,
        payload: ContributionReviewerNotifyIn,
        *,
        acting_user_id: int,
    ):
        """
        Create a reviewer/admin notification record for a contribution.

        This does not send an email directly. It persists a notification row
        that downstream workers or UI logic can act upon.

        Args:
            payload: Reviewer notification payload.
            acting_user_id: User performing the action.

        Returns:
            Created notification ORM instance.
        """
        contribution = self.repository.get_contribution_by_id(
            payload.contribution_id,
            with_related=True,
        )
        if contribution is None:
            raise HTTPException(status_code=404, detail="Contribution not found.")

        if contribution.program_id != payload.program_id:
            raise HTTPException(
                status_code=400,
                detail="Contribution does not belong to the supplied program.",
            )

        try:
            notification = self.repository.create_notification(
                program_id=payload.program_id,
                contributor_id=contribution.contributor_id,
                user_id=payload.reviewer_user_id,
                channel=payload.channel,
                subject=payload.subject or "Contribution awaiting verification",
                message=payload.message,
                reference_table="cooperative_contributions",
                reference_id=contribution.id,
                status=CooperativeNotificationStatus.PENDING,
            )

            self.repository.create_audit_log(
                user_id=acting_user_id,
                action=ActionEnum.CREATE,
                model="CooperativeNotification",
                model_id=notification.id,
                changes=self._serialize_for_audit(
                    {
                        "channel": notification.channel.value,
                        "reference_table": notification.reference_table,
                        "reference_id": notification.reference_id,
                    }
                ),
            )

            self.repository.commit()
            return notification

        except Exception as exc:
            self.repository.rollback()
            logger.exception("Failed to notify contribution reviewer: %s", exc)
            raise HTTPException(
                status_code=500,
                detail=f"Failed to notify reviewer: {exc}",
            ) from exc







# from __future__ import annotations

# """
# services/cooperative_contribution_service.py

# Service layer for Cooperative Contribution Management.

# Purpose
# -------
# This module orchestrates the full contribution lifecycle for the cooperative
# application. It sits between the FastAPI route layer and the repository layer
# and is responsible for:

# 1. Employee payroll / admin-driven bulk contribution creation
# 2. Non-employee direct contribution submission with optional proof upload
# 3. Contribution verification and rejection
# 4. Idempotent posting into wallet and member ledger
# 5. Contribution payment-intent initialization
# 6. Manual payment reconciliation
# 7. Webhook / callback reconciliation
# 8. Download template preparation for employee contributors who have not yet
#    made their contribution for a specified period
# 9. Lightweight reviewer notification creation
# 10. Contribution and payment retrieval/listing

# Architectural intent
# --------------------
# - Repository:
#     Owns database persistence and query composition.

# - Service:
#     Owns validation, business rules, orchestration, integration hooks,
#     transaction boundaries, and exception shaping.

# - Route:
#     Owns transport concerns only (HTTP, multipart parsing, auth dependency
#     injection, response serialization).

# Important domain rules implemented here
# ---------------------------------------
# - Payroll and admin bulk contribution creation produce PENDING rows by default.
# - Direct contributions by non-employee contributors may upload evidence to S3.
# - Only a FINANCIAL_SECRETARY (or superuser) may verify or reject contributions.
# - Verification approval may create:
#     - CooperativeWalletTransaction
#     - CooperativeMemberLedgerEntry
#     - cached balance updates on CooperativeContributor
# - Rejection must not alter wallet, ledger, or cached balances.
# - Payment-attempt lifecycle remains separate from real contribution lifecycle.
# - One payment attempt should fulfill at most one real contribution.
# - Posting is idempotent and safe for retries.
# - Export helpers return Excel-ready data and can also produce an in-memory
#   Excel file for download.

# Notes about external helpers
# ----------------------------
# This service assumes the existence of the following project helpers:

# - app.configurations.logging_helpers.logging_helper
# - app.utils.s3_utils.upload_file_to_s3

# If your helper signatures differ, adjust `_upload_contribution_evidence()` or
# other relevant methods accordingly.
# """

# import json
# import os
# import uuid
# from datetime import date, datetime
# from decimal import Decimal
# from io import BytesIO
# from typing import Any, Dict, List, Optional, Sequence, Tuple
# from uuid import uuid4

# from fastapi import HTTPException, UploadFile, status
# from openpyxl import Workbook
# from openpyxl.styles import Font

# from app.configurations.logging_helpers import logging_helper
# from app.models.all_models import (
#     ActionEnum,
#     CooperativeContributionPaymentStatus,
#     CooperativeContributionSource,
#     CooperativeMemberStatus,
#     CooperativeMemberType,
#     CooperativeNotificationChannel,
#     CooperativeNotificationStatus,
#     CooperativePaymentGateway,
#     CooperativePaymentPurpose,
#     CooperativeVerificationStatus,
# )
# from app.repositories.cooperative_contribution_repository import (
#     CooperativeContributionRepository,
# )
# from app.schemas.cooperative_contribution_schemas import (
#     ContributionActionResponse,
#     ContributionListResponse,
#     ContributionPaymentActionResponse,
#     ContributionPaymentIntentIn,
#     ContributionPaymentIntentOut,
#     ContributionPaymentManualVerifyIn,
#     ContributionPaymentRead,
#     ContributionPaymentWebhookIn,
#     ContributionPostResult,
#     ContributionRead,
#     ContributionRejectIn,
#     ContributionReviewerNotifyIn,
#     ContributionVerifyIn,
#     DirectContributionCreateIn,
#     PayrollContributionBatchIn,
#     PayrollContributionBatchResult,
# )
# from app.utils.s3_utils import upload_file_to_s3


# class CooperativeContributionService:
#     """
#     Application service for cooperative contribution workflows.

#     This service wraps contribution-related repository operations with:
#     - authorization/role checks
#     - cross-entity validation
#     - error shaping for the API layer
#     - business rule enforcement
#     - transaction control
#     - lightweight integration helpers (S3, Excel export preparation)

#     The methods in this service are designed to be called by FastAPI routes,
#     scheduled jobs, admin actions, or other higher-level orchestration layers.
#     """

#     def __init__(self, repository: CooperativeContributionRepository) -> None:
#         """
#         Initialize the contribution service.

#         Args:
#             repository: Contribution repository instance bound to the current DB session.
#         """
#         self.repository = repository

#     # =========================================================================
#     # INTERNAL NUMERIC / DATE / STRING HELPERS
#     # =========================================================================

#     @staticmethod
#     def _normalize_decimal(value: Decimal | int | float | str) -> Decimal:
#         """
#         Normalize a numeric value to 2 decimal places.

#         Args:
#             value: Numeric input.

#         Returns:
#             Decimal normalized to 2 decimal places.
#         """
#         return Decimal(str(value)).quantize(Decimal("0.01"))

#     @staticmethod
#     def _safe_strip(value: Optional[str]) -> Optional[str]:
#         """
#         Strip a string safely.

#         Args:
#             value: Optional string.

#         Returns:
#             Stripped string or None.
#         """
#         if value is None:
#             return None
#         cleaned = value.strip()
#         return cleaned or None

#     @staticmethod
#     def _build_contribution_reference_no(contribution_id: int) -> str:
#         """
#         Build an internal human-readable reference for a contribution posting.

#         Args:
#             contribution_id: Contribution primary key.

#         Returns:
#             Internal contribution reference string.
#         """
#         return f"COOP-CONTR-{contribution_id}"

#     @staticmethod
#     def _build_payment_reference(program_id: int, contributor_id: int) -> str:
#         """
#         Generate a unique contribution payment reference.

#         Args:
#             program_id: Program primary key.
#             contributor_id: Contributor primary key.

#         Returns:
#             Unique payment reference.
#         """
#         return f"COOP-PAY-{program_id}-{contributor_id}-{uuid4().hex[:12].upper()}"

#     # =========================================================================
#     # INTERNAL VALIDATION HELPERS
#     # =========================================================================

#     def _ensure_financial_secretary(self, acting_user_id: int) -> None:
#         """
#         Ensure the acting user is authorized as FINANCIAL_SECRETARY.

#         Superusers are allowed to bypass this check.

#         Args:
#             acting_user_id: Authenticated user ID.

#         Raises:
#             HTTPException: If the user does not exist or lacks permission.
#         """
#         user = self.repository.get_user_by_id(acting_user_id)
#         if user is None:
#             raise HTTPException(status_code=404, detail="Acting user not found.")

#         if user.is_superuser:
#             return

#         if not self.repository.user_has_role(acting_user_id, "FINANCIAL_SECRETARY"):
#             raise HTTPException(
#                 status_code=status.HTTP_403_FORBIDDEN,
#                 detail="Only FINANCIAL_SECRETARY can perform this action.",
#             )

#     def _validate_program_exists(self, program_id: int):
#         """
#         Validate that a cooperative program exists.

#         Args:
#             program_id: Program primary key.

#         Returns:
#             CooperativeProgram ORM row.

#         Raises:
#             HTTPException: If the program does not exist.
#         """
#         program = self.repository.get_program(program_id)
#         if program is None:
#             raise HTTPException(status_code=404, detail="Program not found.")
#         return program

#     def _validate_currency_if_provided(self, currency_id: Optional[int]) -> None:
#         """
#         Validate a currency if one is provided.

#         Args:
#             currency_id: Optional currency ID.

#         Raises:
#             HTTPException: If the currency does not exist.
#         """
#         if currency_id is None:
#             return

#         currency = self.repository.get_currency(currency_id)
#         if currency is None:
#             raise HTTPException(status_code=404, detail="Currency not found.")

#     def _validate_contributor_for_contribution(
#         self,
#         *,
#         program_id: int,
#         contributor_id: int,
#         require_employee: Optional[bool] = None,
#     ):
#         """
#         Validate a contributor for contribution operations.

#         Validation performed
#         --------------------
#         - contributor exists
#         - contributor belongs to the specified program
#         - contributor is ACTIVE
#         - optionally enforce EMPLOYEE or NON_EMPLOYEE contributor type

#         Args:
#             program_id: Cooperative program ID.
#             contributor_id: Contributor ID.
#             require_employee:
#                 - True: contributor must be EMPLOYEE
#                 - False: contributor must be NON_EMPLOYEE
#                 - None: no member_type restriction

#         Returns:
#             CooperativeContributor ORM instance.

#         Raises:
#             HTTPException: On validation failure.
#         """
#         contributor = self.repository.get_contributor_by_id(
#             contributor_id,
#             with_user=True,
#             with_program=True,
#             with_bank_account=True,
#         )
#         if contributor is None:
#             raise HTTPException(status_code=404, detail="Contributor not found.")

#         if contributor.program_id != program_id:
#             raise HTTPException(
#                 status_code=400,
#                 detail="Contributor does not belong to the specified program.",
#             )

#         if contributor.member_status != CooperativeMemberStatus.ACTIVE:
#             raise HTTPException(
#                 status_code=400,
#                 detail="Contributor is not active and cannot perform this operation.",
#             )

#         if require_employee is True and contributor.member_type != CooperativeMemberType.EMPLOYEE:
#             raise HTTPException(
#                 status_code=400,
#                 detail="Only employee contributors are allowed for this operation.",
#             )

#         if require_employee is False and contributor.member_type != CooperativeMemberType.NON_EMPLOYEE:
#             raise HTTPException(
#                 status_code=400,
#                 detail="This operation is restricted to non-employee contributors.",
#             )

#         return contributor

#     # =========================================================================
#     # INTERNAL S3 / FILE HELPERS
#     # =========================================================================

#     def _upload_contribution_evidence(
#         self,
#         *,
#         file: UploadFile,
#         program_id: int,
#         contributor_id: int,
#     ) -> str:
#         """
#         Upload contribution evidence to S3.

#         Notes
#         -----
#         The current project helper is assumed to have the signature:
#             upload_file_to_s3(file_obj, bucket_name, object_name) -> str

#         The model field is named `evidence_s3_key`, but some helpers return a URL.
#         This service stores the returned value as-is, allowing the project to
#         use either a key or URL depending on how `upload_file_to_s3` is implemented.

#         Args:
#             file: Uploaded file.
#             program_id: Program ID.
#             contributor_id: Contributor ID.

#         Returns:
#             Uploaded file key or URL returned by the S3 helper.

#         Raises:
#             HTTPException: If upload fails or S3 is not configured.
#         """
#         if file is None:
#             raise HTTPException(status_code=400, detail="Evidence file is required.")

#         filename = (file.filename or "evidence.bin").strip().replace(" ", "_")
#         object_name = (
#             f"cooperative/contributions/program_{program_id}/"
#             f"contributor_{contributor_id}/{uuid.uuid4().hex}_{filename}"
#         )

#         bucket_name = os.getenv("S3_BUCKET_NAME") or os.getenv("AWS_S3_BUCKET_NAME")
#         if not bucket_name:
#             raise HTTPException(
#                 status_code=500,
#                 detail="S3 bucket is not configured.",
#             )

#         try:
#             uploaded_ref = upload_file_to_s3(file.file, bucket_name, object_name)
#             return uploaded_ref
#         except HTTPException:
#             raise
#         except Exception as exc:
#             logging_helper.log_exception(
#                 "Failed to upload contribution evidence",
#                 exc,
#             )
#             raise HTTPException(
#                 status_code=500,
#                 detail=f"Failed to upload contribution evidence: {exc}",
#             ) from exc

#     # =========================================================================
#     # INTERNAL BALANCE / POSTING HELPERS
#     # =========================================================================

#     def recompute_contributor_cached_balances(self, contributor_id: int):
#         """
#         Recompute and persist contributor cached balances.

#         The repository currently recalculates:
#         - contribution_balance_cached from VERIFIED contributions
#         - wallet_balance_cached from wallet transactions

#         Outstanding loan balance is intentionally not recalculated here because
#         that belongs to the loan module lifecycle.

#         Args:
#             contributor_id: Contributor ID.

#         Returns:
#             Updated contributor ORM row.

#         Raises:
#             HTTPException: If the contributor does not exist.
#         """
#         try:
#             contributor = self.repository.recompute_and_update_contributor_cached_balances(
#                 contributor_id
#             )
#             return contributor
#         except ValueError as exc:
#             raise HTTPException(status_code=404, detail=str(exc)) from exc

#     def _post_verified_contribution_if_needed(
#         self,
#         *,
#         contribution_id: int,
#         acting_user_id: int,
#     ) -> ContributionPostResult:
#         """
#         Idempotently post a VERIFIED contribution into wallet and member ledger.

#         Posting rules
#         -------------
#         - Contribution must already be VERIFIED.
#         - If wallet or ledger rows already exist, they are reused.
#         - Missing side(s) are created if only one side exists due to a past
#           partial failure.
#         - Cached balances are recomputed after posting.

#         Args:
#             contribution_id: Contribution primary key.
#             acting_user_id: User performing the action.

#         Returns:
#             ContributionPostResult containing posting identifiers and refreshed balances.

#         Raises:
#             HTTPException: If the contribution is missing or not VERIFIED.
#         """
#         contribution = self.repository.get_contribution_by_id(
#             contribution_id,
#             with_related=True,
#         )
#         if contribution is None:
#             raise HTTPException(status_code=404, detail="Contribution not found.")

#         if contribution.status != CooperativeVerificationStatus.VERIFIED:
#             raise HTTPException(
#                 status_code=400,
#                 detail="Only VERIFIED contributions can be posted.",
#             )

#         contributor = contribution.contributor
#         if contributor is None:
#             raise HTTPException(
#                 status_code=404,
#                 detail="Contribution contributor not found.",
#             )

#         existing_wallet = self.repository.find_existing_wallet_post_for_contribution(
#             contribution.id
#         )
#         existing_ledger = self.repository.find_existing_ledger_post_for_contribution(
#             contribution.id
#         )

#         current_wallet_before = self._normalize_decimal(
#             contributor.wallet_balance_cached or 0
#         )
#         current_contrib_before = self._normalize_decimal(
#             contributor.contribution_balance_cached or 0
#         )

#         wallet_tx = existing_wallet
#         if wallet_tx is None:
#             wallet_tx = self.repository.create_wallet_transaction_for_contribution(
#                 program_id=contribution.program_id,
#                 contributor_id=contribution.contributor_id,
#                 currency_id=contribution.currency_id,
#                 amount=self._normalize_decimal(contribution.amount),
#                 balance_before=current_wallet_before,
#                 balance_after=current_wallet_before
#                 + self._normalize_decimal(contribution.amount),
#                 created_by_user_id=acting_user_id,
#                 reference_id=contribution.id,
#                 narration=(
#                     f"Verified contribution posted for period "
#                     f"{contribution.period_start.isoformat()}"
#                 ),
#             )

#         ledger_entry = existing_ledger
#         if ledger_entry is None:
#             ledger_entry = self.repository.create_member_ledger_entry_for_contribution(
#                 program_id=contribution.program_id,
#                 contributor_id=contribution.contributor_id,
#                 amount=self._normalize_decimal(contribution.amount),
#                 entry_date=contribution.payment_date or contribution.period_start,
#                 balance_before=current_contrib_before,
#                 balance_after=current_contrib_before
#                 + self._normalize_decimal(contribution.amount),
#                 created_by_user_id=acting_user_id,
#                 reference_id=contribution.id,
#                 reference_no=self._build_contribution_reference_no(contribution.id),
#                 narration=(
#                     f"Contribution posted for period "
#                     f"{contribution.period_start.isoformat()}"
#                 ),
#             )

#         updated_contributor = self.recompute_contributor_cached_balances(
#             contribution.contributor_id
#         )

#         return ContributionPostResult(
#             contribution_id=contribution.id,
#             wallet_transaction_id=wallet_tx.id,
#             ledger_entry_id=ledger_entry.id,
#             contribution_balance_cached=self._normalize_decimal(
#                 updated_contributor.contribution_balance_cached or 0
#             ),
#             wallet_balance_cached=self._normalize_decimal(
#                 updated_contributor.wallet_balance_cached or 0
#             ),
#         )

#     # =========================================================================
#     # PAYROLL BATCH IMPORT
#     # =========================================================================

#     def import_payroll_batch(
#         self,
#         payload: PayrollContributionBatchIn,
#         *,
#         acting_user_id: int,
#     ) -> PayrollContributionBatchResult:
#         """
#         Import a payroll/admin batch contribution payload.

#         Behavior
#         --------
#         - Validates program existence.
#         - Each line is independently validated.
#         - Only employee contributors are allowed.
#         - Each valid line creates a PENDING contribution.
#         - Duplicate (contributor_id, period_start) lines are skipped.
#         - Partial success is allowed; skipped lines are reported.

#         Args:
#             payload: Payroll batch input payload.
#             acting_user_id: Authenticated user ID.

#         Returns:
#             PayrollContributionBatchResult.

#         Raises:
#             HTTPException: On unrecoverable repository or transaction failure.
#         """
#         self._validate_program_exists(payload.program_id)

#         created_ids: List[int] = []
#         skipped_reasons: List[str] = []

#         try:
#             for idx, line in enumerate(payload.lines, start=1):
#                 try:
#                     self._validate_contributor_for_contribution(
#                         program_id=payload.program_id,
#                         contributor_id=line.contributor_id,
#                         require_employee=True,
#                     )

#                     if line.currency_id is not None:
#                         self._validate_currency_if_provided(line.currency_id)

#                     existing = self.repository.find_contribution_for_period(
#                         contributor_id=line.contributor_id,
#                         period_start=line.period_start,
#                     )
#                     if existing:
#                         skipped_reasons.append(
#                             f"Line {idx}: contribution already exists for contributor "
#                             f"{line.contributor_id} and period_start {line.period_start}."
#                         )
#                         continue

#                     created = self.repository.create_contribution(
#                         program_id=payload.program_id,
#                         contributor_id=line.contributor_id,
#                         source=CooperativeContributionSource.PAYROLL_DEDUCTION,
#                         amount=self._normalize_decimal(line.amount),
#                         period_start=line.period_start,
#                         period_end=line.period_end,
#                         payment_date=line.payment_date,
#                         currency_id=line.currency_id,
#                         evidence_s3_key=None,
#                         evidence_note=line.evidence_note,
#                         batch_reference=payload.batch_reference,
#                         bulk_upload_reference=payload.bulk_upload_reference,
#                         created_by_user_id=acting_user_id,
#                         status=CooperativeVerificationStatus.PENDING,
#                     )
#                     created_ids.append(created.id)

#                 except HTTPException as exc:
#                     skipped_reasons.append(f"Line {idx}: {exc.detail}")

#             self.repository.create_audit_log(
#                 user_id=acting_user_id,
#                 action=ActionEnum.CREATE,
#                 model="CooperativeContributionPayrollBatch",
#                 model_id=0,
#                 changes=json.dumps(
#                     {
#                         "program_id": payload.program_id,
#                         "batch_reference": payload.batch_reference,
#                         "bulk_upload_reference": payload.bulk_upload_reference,
#                         "created_count": len(created_ids),
#                         "skipped_count": len(skipped_reasons),
#                     }
#                 ),
#             )

#             self.repository.commit()

#             return PayrollContributionBatchResult(
#                 created_count=len(created_ids),
#                 skipped_count=len(skipped_reasons),
#                 batch_reference=payload.batch_reference,
#                 bulk_upload_reference=payload.bulk_upload_reference,
#                 created_contribution_ids=created_ids,
#                 skipped_reasons=skipped_reasons,
#             )

#         except Exception as exc:
#             self.repository.rollback()
#             logging_helper.log_exception(
#                 "Failed to import payroll contribution batch",
#                 exc,
#             )
#             raise HTTPException(
#                 status_code=500,
#                 detail=f"Failed to import payroll contribution batch: {exc}",
#             ) from exc

#     # =========================================================================
#     # BULK CREATION FOR SELECTED EMPLOYEE CONTRIBUTORS
#     # =========================================================================

#     def create_bulk_contributions_for_selected_employees(
#         self,
#         *,
#         program_id: int,
#         selected_lines: Sequence[Dict[str, Any]],
#         acting_user_id: int,
#         default_currency_id: Optional[int] = None,
#         default_batch_reference: Optional[str] = None,
#         default_bulk_upload_reference: Optional[str] = None,
#         default_status: CooperativeVerificationStatus = CooperativeVerificationStatus.PENDING,
#     ) -> Dict[str, Any]:
#         """
#         Create contribution rows for a selected set of employee contributors.

#         Expected selected_lines format
#         ------------------------------
#         Each line should contain:
#             {
#                 "contributor_id": int,
#                 "amount": Decimal | int | float | str,
#                 "period_start": date,
#             }

#         Optional keys:
#             {
#                 "currency_id": int | None,
#                 "period_end": date | None,
#                 "payment_date": date | None,
#                 "evidence_note": str | None,
#                 "batch_reference": str | None,
#                 "bulk_upload_reference": str | None,
#                 "status": CooperativeVerificationStatus | None,
#                 "source": CooperativeContributionSource | None,
#             }

#         Service rules
#         -------------
#         - Only ACTIVE EMPLOYEE contributors are accepted.
#         - Contributors must belong to the specified program.
#         - Duplicate contributions for the same (contributor_id, period_start) are skipped.
#         - Partial success is allowed.
#         - Returns a structured summary for admin/UI handling.

#         Args:
#             program_id: Cooperative program ID.
#             selected_lines: Selected employee contribution lines.
#             acting_user_id: Authenticated actor user ID.
#             default_currency_id: Optional default currency.
#             default_batch_reference: Optional default batch reference.
#             default_bulk_upload_reference: Optional default upload reference.
#             default_status: Default contribution status.

#         Returns:
#             Dictionary summary:
#                 {
#                     "created_count": int,
#                     "skipped_count": int,
#                     "created_contribution_ids": List[int],
#                     "skipped_reasons": List[str],
#                 }
#         """
#         self._validate_program_exists(program_id)
#         self._validate_currency_if_provided(default_currency_id)

#         if not selected_lines:
#             raise HTTPException(
#                 status_code=400,
#                 detail="At least one selected contribution line is required.",
#             )

#         created_rows = []
#         skipped_reasons: List[str] = []

#         try:
#             # Validate and transform line payloads before calling repository bulk insert.
#             normalized_lines: List[Dict[str, Any]] = []

#             for idx, line in enumerate(selected_lines, start=1):
#                 try:
#                     contributor_id = int(line["contributor_id"])
#                     period_start = line["period_start"]
#                     amount = self._normalize_decimal(line["amount"])

#                     # Validate target contributor as active employee in the program.
#                     self._validate_contributor_for_contribution(
#                         program_id=program_id,
#                         contributor_id=contributor_id,
#                         require_employee=True,
#                     )

#                     line_currency_id = line.get("currency_id", default_currency_id)
#                     self._validate_currency_if_provided(line_currency_id)

#                     # Prevent duplicate period entries before creating rows.
#                     existing = self.repository.find_contribution_for_period(
#                         contributor_id=contributor_id,
#                         period_start=period_start,
#                     )
#                     if existing:
#                         skipped_reasons.append(
#                             f"Line {idx}: contribution already exists for contributor "
#                             f"{contributor_id} and period_start {period_start}."
#                         )
#                         continue

#                     normalized_lines.append(
#                         {
#                             "contributor_id": contributor_id,
#                             "amount": amount,
#                             "period_start": period_start,
#                             "period_end": line.get("period_end"),
#                             "payment_date": line.get("payment_date"),
#                             "currency_id": line_currency_id,
#                             "evidence_s3_key": line.get("evidence_s3_key"),
#                             "evidence_note": self._safe_strip(line.get("evidence_note")),
#                             "batch_reference": line.get(
#                                 "batch_reference",
#                                 default_batch_reference,
#                             ),
#                             "bulk_upload_reference": line.get(
#                                 "bulk_upload_reference",
#                                 default_bulk_upload_reference,
#                             ),
#                             "status": line.get("status", default_status),
#                             "source": line.get(
#                                 "source",
#                                 CooperativeContributionSource.PAYROLL_DEDUCTION,
#                             ),
#                             "created_by_user_id": acting_user_id,
#                         }
#                     )

#                 except HTTPException as exc:
#                     skipped_reasons.append(f"Line {idx}: {exc.detail}")
#                 except KeyError as exc:
#                     skipped_reasons.append(
#                         f"Line {idx}: missing required field {exc.args[0]!r}."
#                     )
#                 except Exception as exc:
#                     skipped_reasons.append(f"Line {idx}: {exc}")

#             if normalized_lines:
#                 created_rows = self.repository.create_bulk_contributions_for_selected_employees(
#                     program_id=program_id,
#                     selected_lines=normalized_lines,
#                     created_by_user_id=acting_user_id,
#                     default_currency_id=default_currency_id,
#                     default_batch_reference=default_batch_reference,
#                     default_bulk_upload_reference=default_bulk_upload_reference,
#                     default_status=default_status,
#                 )

#             self.repository.create_audit_log(
#                 user_id=acting_user_id,
#                 action=ActionEnum.CREATE,
#                 model="CooperativeContributionBulkCreateSelectedEmployees",
#                 model_id=0,
#                 changes=json.dumps(
#                     {
#                         "program_id": program_id,
#                         "created_count": len(created_rows),
#                         "skipped_count": len(skipped_reasons),
#                         "default_batch_reference": default_batch_reference,
#                         "default_bulk_upload_reference": default_bulk_upload_reference,
#                     }
#                 ),
#             )

#             self.repository.commit()

#             return {
#                 "created_count": len(created_rows),
#                 "skipped_count": len(skipped_reasons),
#                 "created_contribution_ids": [row.id for row in created_rows],
#                 "skipped_reasons": skipped_reasons,
#             }

#         except Exception as exc:
#             self.repository.rollback()
#             logging_helper.log_exception(
#                 "Failed to create bulk contributions for selected employee contributors",
#                 exc,
#             )
#             raise HTTPException(
#                 status_code=500,
#                 detail=(
#                     "Failed to create bulk contributions for selected employee "
#                     f"contributors: {exc}"
#                 ),
#             ) from exc

#     # =========================================================================
#     # DOWNLOAD TEMPLATE / EMPLOYEES YET TO CONTRIBUTE
#     # =========================================================================

#     def get_employee_contributors_yet_to_contribute_rows(
#         self,
#         *,
#         program_id: int,
#         period_start: date,
#         include_default_amount: bool = True,
#         contributor_ids: Optional[Sequence[int]] = None,
#         include_inactive_users: bool = False,
#     ) -> List[Dict[str, Any]]:
#         """
#         Return structured rows for employee contributors who have not yet made
#         their contribution for the specified period.

#         This is the data source for Excel template download.

#         Args:
#             program_id: Cooperative program ID.
#             period_start: Target contribution period start.
#             include_default_amount: Whether to include suggested monthly contribution values.
#             contributor_ids: Optional explicit employee subset.
#             include_inactive_users: Whether inactive linked users should be included.

#         Returns:
#             List of export-friendly dictionaries.
#         """
#         self._validate_program_exists(program_id)

#         return self.repository.get_employee_contributor_download_rows_for_period(
#             program_id=program_id,
#             period_start=period_start,
#             include_default_amount=include_default_amount,
#             contributor_ids=contributor_ids,
#             include_inactive_users=include_inactive_users,
#         )

#     def generate_employee_contribution_template_excel(
#         self,
#         *,
#         program_id: int,
#         period_start: date,
#         include_default_amount: bool = True,
#         contributor_ids: Optional[Sequence[int]] = None,
#         include_inactive_users: bool = False,
#     ) -> Tuple[bytes, str]:
#         """
#         Generate an in-memory Excel template for employee contributors who have
#         not yet contributed for the specified period.

#         Output
#         ------
#         Returns a tuple of:
#             (file_bytes, filename)

#         The calling route can use this with a StreamingResponse or FileResponse.

#         Args:
#             program_id: Cooperative program ID.
#             period_start: Contribution period start.
#             include_default_amount: Whether to include suggested default amounts.
#             contributor_ids: Optional explicit employee subset.
#             include_inactive_users: Whether inactive linked users should be included.

#         Returns:
#             Tuple of (xlsx_bytes, generated_filename).

#         Raises:
#             HTTPException: If Excel generation fails.
#         """
#         rows = self.get_employee_contributors_yet_to_contribute_rows(
#             program_id=program_id,
#             period_start=period_start,
#             include_default_amount=include_default_amount,
#             contributor_ids=contributor_ids,
#             include_inactive_users=include_inactive_users,
#         )

#         headers = [
#             "contributor_id",
#             "membership_no",
#             "member_type",
#             "member_status",
#             "membership_class",
#             "first_name",
#             "last_name",
#             "other_names",
#             "full_name",
#             "email",
#             "phone_number",
#             "organization_staff_code",
#             "former_staff_code",
#             "former_department",
#             "former_designation",
#             "joined_on",
#             "monthly_contribution_amount",
#             "suggested_amount",
#             "period_start",
#             "period_end",
#             "payment_date",
#             "batch_reference",
#             "bulk_upload_reference",
#             "evidence_note",
#         ]

#         try:
#             workbook = Workbook()
#             sheet = workbook.active
#             sheet.title = "Employee Contribution Template"

#             # Write header row.
#             for col_idx, header in enumerate(headers, start=1):
#                 cell = sheet.cell(row=1, column=col_idx, value=header)
#                 cell.font = Font(bold=True)

#             # Write data rows.
#             for row_idx, row_data in enumerate(rows, start=2):
#                 for col_idx, header in enumerate(headers, start=1):
#                     sheet.cell(row=row_idx, column=col_idx, value=row_data.get(header))

#             # Add lightweight usability improvements.
#             sheet.freeze_panes = "A2"
#             for column_cells in sheet.columns:
#                 # Estimate width based on max string length in the column.
#                 max_length = 0
#                 column_letter = column_cells[0].column_letter
#                 for cell in column_cells:
#                     value = "" if cell.value is None else str(cell.value)
#                     max_length = max(max_length, len(value))
#                 sheet.column_dimensions[column_letter].width = min(max_length + 2, 40)

#             buffer = BytesIO()
#             workbook.save(buffer)
#             buffer.seek(0)

#             filename = (
#                 f"employee_contributors_yet_to_contribute_"
#                 f"{period_start.isoformat()}.xlsx"
#             )
#             return buffer.getvalue(), filename

#         except Exception as exc:
#             logging_helper.log_exception(
#                 "Failed to generate employee contribution template Excel",
#                 exc,
#             )
#             raise HTTPException(
#                 status_code=500,
#                 detail=f"Failed to generate employee contribution template Excel: {exc}",
#             ) from exc

#     # =========================================================================
#     # DIRECT CONTRIBUTION SUBMISSION
#     # =========================================================================

#     def submit_direct_contribution(
#         self,
#         payload: DirectContributionCreateIn,
#         *,
#         acting_user_id: int,
#         evidence_file: Optional[UploadFile] = None,
#     ) -> ContributionActionResponse:
#         """
#         Submit a non-employee direct contribution.

#         Rules
#         -----
#         - Program must exist.
#         - Contributor must be ACTIVE and NON_EMPLOYEE.
#         - Optional evidence file may be uploaded to S3.
#         - Contribution is created as PENDING.
#         - No wallet/ledger posting happens at submission time.

#         Args:
#             payload: Direct contribution input payload.
#             acting_user_id: Authenticated actor user ID.
#             evidence_file: Optional proof file.

#         Returns:
#             ContributionActionResponse with the newly created contribution.

#         Raises:
#             HTTPException: On validation failure or persistence/upload error.
#         """
#         self._validate_program_exists(payload.program_id)
#         self._validate_currency_if_provided(payload.currency_id)

#         self._validate_contributor_for_contribution(
#             program_id=payload.program_id,
#             contributor_id=payload.contributor_id,
#             require_employee=False,
#         )

#         existing = self.repository.find_contribution_for_period(
#             contributor_id=payload.contributor_id,
#             period_start=payload.period_start,
#         )
#         if existing:
#             raise HTTPException(
#                 status_code=409,
#                 detail=(
#                     "A contribution already exists for this contributor and "
#                     "contribution period."
#                 ),
#             )

#         evidence_s3_key: Optional[str] = None
#         if evidence_file is not None:
#             evidence_s3_key = self._upload_contribution_evidence(
#                 file=evidence_file,
#                 program_id=payload.program_id,
#                 contributor_id=payload.contributor_id,
#             )

#         try:
#             contribution = self.repository.create_contribution(
#                 program_id=payload.program_id,
#                 contributor_id=payload.contributor_id,
#                 source=payload.source,
#                 amount=self._normalize_decimal(payload.amount),
#                 period_start=payload.period_start,
#                 period_end=payload.period_end,
#                 payment_date=payload.payment_date,
#                 currency_id=payload.currency_id,
#                 evidence_s3_key=evidence_s3_key,
#                 evidence_note=self._safe_strip(payload.evidence_note),
#                 batch_reference=None,
#                 bulk_upload_reference=None,
#                 created_by_user_id=acting_user_id,
#                 status=CooperativeVerificationStatus.PENDING,
#             )

#             self.repository.create_audit_log(
#                 user_id=acting_user_id,
#                 action=ActionEnum.CREATE,
#                 model="CooperativeContribution",
#                 model_id=contribution.id,
#                 changes=json.dumps(
#                     {
#                         "program_id": contribution.program_id,
#                         "contributor_id": contribution.contributor_id,
#                         "source": contribution.source.value,
#                         "status": contribution.status.value,
#                         "amount": str(contribution.amount),
#                         "period_start": contribution.period_start.isoformat(),
#                     }
#                 ),
#             )

#             self.repository.commit()

#             fresh = self.repository.get_contribution_by_id(
#                 contribution.id,
#                 with_related=True,
#             )
#             return ContributionActionResponse(
#                 message="Direct contribution submitted successfully and is pending verification.",
#                 contribution=ContributionRead.model_validate(fresh),
#                 post_result=None,
#             )

#         except Exception as exc:
#             self.repository.rollback()
#             logging_helper.log_exception(
#                 "Failed to submit direct contribution",
#                 exc,
#             )
#             raise HTTPException(
#                 status_code=500,
#                 detail=f"Failed to submit direct contribution: {exc}",
#             ) from exc

#     # =========================================================================
#     # VERIFY / REJECT CONTRIBUTION
#     # =========================================================================

#     def verify_contribution(
#         self,
#         contribution_id: int,
#         payload: ContributionVerifyIn,
#         *,
#         acting_user_id: int,
#     ) -> ContributionActionResponse:
#         """
#         Verify and post a contribution.

#         Business flow
#         -------------
#         - Ensure acting user is FINANCIAL_SECRETARY or superuser.
#         - Contribution must exist.
#         - Rejected contributions cannot be verified directly.
#         - Pending contribution is marked VERIFIED.
#         - Optional payment verification record may be created.
#         - Contribution is posted idempotently into wallet and ledger.
#         - Contributor cached balances are recomputed.

#         Args:
#             contribution_id: Contribution primary key.
#             payload: Verification input payload.
#             acting_user_id: Authenticated actor user ID.

#         Returns:
#             ContributionActionResponse including posting result.
#         """
#         self._ensure_financial_secretary(acting_user_id)

#         contribution = self.repository.get_contribution_by_id(
#             contribution_id,
#             with_related=True,
#         )
#         if contribution is None:
#             raise HTTPException(status_code=404, detail="Contribution not found.")

#         if contribution.status == CooperativeVerificationStatus.REJECTED:
#             raise HTTPException(
#                 status_code=400,
#                 detail="Rejected contribution cannot be verified directly.",
#             )

#         try:
#             if contribution.status == CooperativeVerificationStatus.PENDING:
#                 self.repository.mark_contribution_verified(
#                     contribution,
#                     verified_by_user_id=acting_user_id,
#                 )

#             # Persist verifier note into contribution evidence note for traceability.
#             if payload.note:
#                 self.repository.append_contribution_note(
#                     contribution,
#                     f"VERIFIER_NOTE: {payload.note.strip()}",
#                 )

#             if payload.create_payment_verification_record:
#                 self.repository.create_payment_verification(
#                     program_id=contribution.program_id,
#                     purpose=CooperativePaymentPurpose.CONTRIBUTION,
#                     verification_status=CooperativeVerificationStatus.VERIFIED,
#                     contributor_id=contribution.contributor_id,
#                     amount=self._normalize_decimal(contribution.amount),
#                     currency_id=contribution.currency_id,
#                     payment_reference=self._safe_strip(payload.payment_reference),
#                     payment_channel=self._safe_strip(payload.payment_channel),
#                     gateway_name=self._safe_strip(payload.gateway_name),
#                     gateway_event_id=self._safe_strip(payload.gateway_event_id),
#                     evidence_url=contribution.evidence_s3_key,
#                     note=self._safe_strip(payload.note),
#                     contribution_id=contribution.id,
#                     loan_repayment_id=None,
#                     verified_by_user_id=acting_user_id,
#                 )

#             post_result = self._post_verified_contribution_if_needed(
#                 contribution_id=contribution.id,
#                 acting_user_id=acting_user_id,
#             )

#             self.repository.create_audit_log(
#                 user_id=acting_user_id,
#                 action=ActionEnum.APPROVE,
#                 model="CooperativeContribution",
#                 model_id=contribution.id,
#                 changes=json.dumps(
#                     {
#                         "status": "VERIFIED",
#                         "wallet_transaction_id": post_result.wallet_transaction_id,
#                         "ledger_entry_id": post_result.ledger_entry_id,
#                     }
#                 ),
#             )

#             self.repository.commit()

#             fresh = self.repository.get_contribution_by_id(
#                 contribution.id,
#                 with_related=True,
#             )
#             return ContributionActionResponse(
#                 message="Contribution verified and posted successfully.",
#                 contribution=ContributionRead.model_validate(fresh),
#                 post_result=post_result,
#             )

#         except Exception as exc:
#             self.repository.rollback()
#             logging_helper.log_exception(
#                 "Failed to verify contribution",
#                 exc,
#             )
#             raise HTTPException(
#                 status_code=500,
#                 detail=f"Failed to verify contribution: {exc}",
#             ) from exc

#     def reject_contribution(
#         self,
#         contribution_id: int,
#         payload: ContributionRejectIn,
#         *,
#         acting_user_id: int,
#     ) -> ContributionActionResponse:
#         """
#         Reject a contribution.

#         Rules
#         -----
#         - Only FINANCIAL_SECRETARY or superuser may reject.
#         - Verified contributions cannot be rejected.
#         - Rejection does not create wallet or ledger entries.
#         - Rejection does not modify cached balances.

#         Args:
#             contribution_id: Contribution primary key.
#             payload: Rejection payload.
#             acting_user_id: Authenticated actor user ID.

#         Returns:
#             ContributionActionResponse with no post_result.
#         """
#         self._ensure_financial_secretary(acting_user_id)

#         contribution = self.repository.get_contribution_by_id(
#             contribution_id,
#             with_related=True,
#         )
#         if contribution is None:
#             raise HTTPException(status_code=404, detail="Contribution not found.")

#         if contribution.status == CooperativeVerificationStatus.VERIFIED:
#             raise HTTPException(
#                 status_code=400,
#                 detail="Verified contribution cannot be rejected.",
#             )

#         try:
#             self.repository.mark_contribution_rejected(
#                 contribution,
#                 verified_by_user_id=acting_user_id,
#                 rejection_reason=payload.rejection_reason,
#             )

#             self.repository.create_payment_verification(
#                 program_id=contribution.program_id,
#                 purpose=CooperativePaymentPurpose.CONTRIBUTION,
#                 verification_status=CooperativeVerificationStatus.REJECTED,
#                 contributor_id=contribution.contributor_id,
#                 amount=self._normalize_decimal(contribution.amount),
#                 currency_id=contribution.currency_id,
#                 payment_reference=None,
#                 payment_channel=None,
#                 gateway_name=None,
#                 gateway_event_id=None,
#                 evidence_url=contribution.evidence_s3_key,
#                 note=None,
#                 contribution_id=contribution.id,
#                 loan_repayment_id=None,
#                 verified_by_user_id=acting_user_id,
#                 rejection_reason=payload.rejection_reason,
#             )

#             self.repository.create_audit_log(
#                 user_id=acting_user_id,
#                 action=ActionEnum.REJECT,
#                 model="CooperativeContribution",
#                 model_id=contribution.id,
#                 changes=json.dumps(
#                     {
#                         "status": "REJECTED",
#                         "rejection_reason": payload.rejection_reason,
#                     }
#                 ),
#             )

#             self.repository.commit()

#             fresh = self.repository.get_contribution_by_id(
#                 contribution.id,
#                 with_related=True,
#             )
#             return ContributionActionResponse(
#                 message="Contribution rejected successfully.",
#                 contribution=ContributionRead.model_validate(fresh),
#                 post_result=None,
#             )

#         except Exception as exc:
#             self.repository.rollback()
#             logging_helper.log_exception(
#                 "Failed to reject contribution",
#                 exc,
#             )
#             raise HTTPException(
#                 status_code=500,
#                 detail=f"Failed to reject contribution: {exc}",
#             ) from exc

#     # =========================================================================
#     # PAYMENT INTENT INITIALIZATION
#     # =========================================================================

#     def initialize_payment_intent(
#         self,
#         payload: ContributionPaymentIntentIn,
#         *,
#         acting_user_id: int,
#     ) -> ContributionPaymentIntentOut:
#         """
#         Initialize a contribution payment intent / payment-attempt record.

#         Important
#         ---------
#         This does NOT create a verified contribution yet.
#         It only creates a payment-attempt record that can later fulfill into a
#         real contribution after successful reconciliation.

#         Current implementation
#         ----------------------
#         This version creates a placeholder authorization URL and access code.
#         Replace this with real gateway initialization logic when integrating
#         fully with Paystack or another payment provider.

#         Args:
#             payload: Payment intent input payload.
#             acting_user_id: Authenticated actor user ID.

#         Returns:
#             ContributionPaymentIntentOut.
#         """
#         self._validate_program_exists(payload.program_id)
#         self._validate_currency_if_provided(payload.currency_id)

#         self._validate_contributor_for_contribution(
#             program_id=payload.program_id,
#             contributor_id=payload.contributor_id,
#             require_employee=False,
#         )

#         reference = self._build_payment_reference(
#             payload.program_id,
#             payload.contributor_id,
#         )
#         authorization_url = f"https://paystack.com/pay/{reference.lower()}"
#         access_code = uuid4().hex[:16]

#         try:
#             payment = self.repository.create_contribution_payment(
#                 program_id=payload.program_id,
#                 contributor_id=payload.contributor_id,
#                 gateway=payload.gateway,
#                 reference=reference,
#                 access_code=access_code,
#                 authorization_url=authorization_url,
#                 gateway_customer_code=None,
#                 source=payload.source,
#                 status=CooperativeContributionPaymentStatus.INITIALIZED,
#                 currency_id=payload.currency_id,
#                 amount=self._normalize_decimal(payload.amount),
#                 period_start=payload.period_start,
#                 period_end=payload.period_end,
#                 payment_date=payload.payment_date,
#                 evidence_note=self._safe_strip(payload.evidence_note),
#                 payer_email=self._safe_strip(payload.payer_email),
#                 payer_phone=self._safe_strip(payload.payer_phone),
#                 created_by_user_id=acting_user_id,
#                 initialization_payload_json={
#                     "program_id": payload.program_id,
#                     "contributor_id": payload.contributor_id,
#                     "amount": str(self._normalize_decimal(payload.amount)),
#                     "period_start": payload.period_start.isoformat(),
#                     "period_end": payload.period_end.isoformat()
#                     if payload.period_end
#                     else None,
#                 },
#             )

#             self.repository.create_audit_log(
#                 user_id=acting_user_id,
#                 action=ActionEnum.CREATE,
#                 model="CooperativeContributionPayment",
#                 model_id=payment.id,
#                 changes=json.dumps(
#                     {
#                         "reference": payment.reference,
#                         "gateway": payment.gateway.value,
#                         "status": payment.status.value,
#                         "amount": str(payment.amount),
#                     }
#                 ),
#             )

#             self.repository.commit()

#             return ContributionPaymentIntentOut(
#                 id=payment.id,
#                 reference=payment.reference,
#                 gateway=payment.gateway,
#                 status=payment.status,
#                 amount=self._normalize_decimal(payment.amount),
#                 authorization_url=payment.authorization_url,
#                 access_code=payment.access_code,
#             )

#         except Exception as exc:
#             self.repository.rollback()
#             logging_helper.log_exception(
#                 "Failed to initialize contribution payment intent",
#                 exc,
#             )
#             raise HTTPException(
#                 status_code=500,
#                 detail=f"Failed to initialize contribution payment intent: {exc}",
#             ) from exc

#     # =========================================================================
#     # PAYMENT FULFILLMENT HELPER
#     # =========================================================================

#     def _fulfill_payment_into_contribution_if_needed(
#         self,
#         *,
#         payment_reference: str,
#         acting_user_id: Optional[int],
#         create_real_contribution: bool,
#     ) -> Tuple[Optional[Any], Optional[ContributionPostResult]]:
#         """
#         Fulfill a successful payment-attempt into a real contribution.

#         Fulfillment rules
#         -----------------
#         - Payment must be SUCCESS.
#         - If `create_real_contribution` is False, nothing is fulfilled.
#         - If the payment is already linked to a contribution, reuse it.
#         - If a contribution already exists for the same (contributor_id, period_start),
#           link the payment to that contribution rather than creating a duplicate.
#         - Newly fulfilled contributions are marked VERIFIED immediately because
#           payment success has already been established.
#         - Posting into wallet and ledger is then done idempotently.

#         Args:
#             payment_reference: Payment reference.
#             acting_user_id: Optional acting user ID.
#             create_real_contribution: Whether fulfillment should occur.

#         Returns:
#             Tuple of:
#                 (fulfilled_contribution_or_none, post_result_or_none)
#         """
#         payment = self.repository.get_payment_by_reference(payment_reference)
#         if payment is None:
#             raise HTTPException(status_code=404, detail="Payment record not found.")

#         if payment.status != CooperativeContributionPaymentStatus.SUCCESS:
#             raise HTTPException(
#                 status_code=400,
#                 detail="Only SUCCESS payment attempts can fulfill a real contribution.",
#             )

#         if not create_real_contribution:
#             return None, None

#         # If already linked, just ensure it is posted idempotently.
#         if payment.contribution_id:
#             contribution = self.repository.get_contribution_by_id(
#                 payment.contribution_id,
#                 with_related=True,
#             )
#             post_result = self._post_verified_contribution_if_needed(
#                 contribution_id=payment.contribution_id,
#                 acting_user_id=acting_user_id or 0,
#             )
#             return contribution, post_result

#         # Reuse existing contribution for the same contributor + period if present.
#         existing = self.repository.find_contribution_for_period(
#             contributor_id=payment.contributor_id,
#             period_start=payment.period_start,
#         )
#         if existing:
#             self.repository.update_payment_reconciliation(
#                 payment,
#                 status=payment.status,
#                 gateway_status=payment.gateway_status,
#                 amount_paid=payment.amount_paid,
#                 gateway_amount_paid_subunit=payment.gateway_amount_paid_subunit,
#                 payment_date=payment.payment_date,
#                 contribution_id=existing.id,
#                 fulfilled_by_user_id=acting_user_id,
#             )

#             if existing.status == CooperativeVerificationStatus.PENDING:
#                 self.repository.mark_contribution_verified(
#                     existing,
#                     verified_by_user_id=acting_user_id
#                     or existing.created_by_user_id
#                     or 0,
#                 )

#             contribution = self.repository.get_contribution_by_id(
#                 existing.id,
#                 with_related=True,
#             )
#             post_result = self._post_verified_contribution_if_needed(
#                 contribution_id=existing.id,
#                 acting_user_id=acting_user_id or existing.created_by_user_id or 0,
#             )
#             return contribution, post_result

#         # Otherwise create a real contribution from the successful payment.
#         contribution = self.repository.create_contribution(
#             program_id=payment.program_id,
#             contributor_id=payment.contributor_id,
#             source=payment.source,
#             amount=self._normalize_decimal(payment.amount_paid or payment.amount),
#             period_start=payment.period_start,
#             period_end=payment.period_end,
#             payment_date=payment.payment_date,
#             currency_id=payment.currency_id,
#             evidence_s3_key=None,
#             evidence_note=payment.evidence_note,
#             batch_reference=None,
#             bulk_upload_reference=None,
#             created_by_user_id=acting_user_id,
#             status=CooperativeVerificationStatus.VERIFIED,
#         )

#         self.repository.mark_contribution_verified(
#             contribution,
#             verified_by_user_id=acting_user_id or contribution.created_by_user_id or 0,
#         )

#         self.repository.update_payment_reconciliation(
#             payment,
#             status=payment.status,
#             gateway_status=payment.gateway_status,
#             amount_paid=payment.amount_paid,
#             gateway_amount_paid_subunit=payment.gateway_amount_paid_subunit,
#             payment_date=payment.payment_date,
#             contribution_id=contribution.id,
#             fulfilled_by_user_id=acting_user_id,
#         )

#         post_result = self._post_verified_contribution_if_needed(
#             contribution_id=contribution.id,
#             acting_user_id=acting_user_id or contribution.created_by_user_id or 0,
#         )

#         fresh = self.repository.get_contribution_by_id(
#             contribution.id,
#             with_related=True,
#         )
#         return fresh, post_result

#     # =========================================================================
#     # MANUAL PAYMENT VERIFICATION
#     # =========================================================================

#     def manual_verify_payment(
#         self,
#         payload: ContributionPaymentManualVerifyIn,
#         *,
#         acting_user_id: int,
#     ) -> ContributionPaymentActionResponse:
#         """
#         Manually verify or reconcile a payment attempt.

#         Typical use case
#         ----------------
#         Finance or Financial Secretary reviews bank statements or a gateway
#         dashboard, confirms whether payment succeeded, and then optionally
#         fulfills the payment into a real contribution.

#         Args:
#             payload: Manual payment verification payload.
#             acting_user_id: Authenticated actor user ID.

#         Returns:
#             ContributionPaymentActionResponse.
#         """
#         self._ensure_financial_secretary(acting_user_id)

#         payment = self.repository.get_payment_by_reference(payload.payment_reference)
#         if payment is None:
#             raise HTTPException(status_code=404, detail="Payment record not found.")

#         normalized_gateway_status = payload.gateway_status.strip().lower()
#         new_status = (
#             CooperativeContributionPaymentStatus.SUCCESS
#             if normalized_gateway_status in {"success", "successful", "paid", "completed"}
#             else CooperativeContributionPaymentStatus.FAILED
#         )

#         try:
#             self.repository.update_payment_reconciliation(
#                 payment,
#                 status=new_status,
#                 gateway_status=payload.gateway_status,
#                 amount_paid=self._normalize_decimal(payload.amount_paid),
#                 gateway_amount_paid_subunit=payload.gateway_amount_paid_subunit,
#                 payment_date=payload.payment_date,
#                 verification_attempted_at=datetime.utcnow(),
#                 verified_at=datetime.utcnow(),
#                 paid_at=datetime.utcnow()
#                 if new_status == CooperativeContributionPaymentStatus.SUCCESS
#                 else None,
#                 failure_reason=(
#                     None
#                     if new_status == CooperativeContributionPaymentStatus.SUCCESS
#                     else f"Manual verification marked payment as {payload.gateway_status}"
#                 ),
#             )

#             self.repository.create_payment_verification(
#                 program_id=payment.program_id,
#                 purpose=CooperativePaymentPurpose.CONTRIBUTION,
#                 verification_status=(
#                     CooperativeVerificationStatus.VERIFIED
#                     if new_status == CooperativeContributionPaymentStatus.SUCCESS
#                     else CooperativeVerificationStatus.REJECTED
#                 ),
#                 contributor_id=payment.contributor_id,
#                 amount=self._normalize_decimal(payload.amount_paid),
#                 currency_id=payment.currency_id,
#                 payment_reference=payment.reference,
#                 payment_channel="MANUAL_RECONCILIATION",
#                 gateway_name=payment.gateway.value,
#                 gateway_event_id=None,
#                 evidence_url=None,
#                 note=self._safe_strip(payload.note),
#                 contribution_id=payment.contribution_id,
#                 loan_repayment_id=None,
#                 verified_by_user_id=acting_user_id,
#                 rejection_reason=(
#                     None
#                     if new_status == CooperativeContributionPaymentStatus.SUCCESS
#                     else f"Payment manual verification marked as {payload.gateway_status}"
#                 ),
#             )

#             fulfilled_contribution = None
#             if new_status == CooperativeContributionPaymentStatus.SUCCESS:
#                 fulfilled_contribution, _ = self._fulfill_payment_into_contribution_if_needed(
#                     payment_reference=payment.reference,
#                     acting_user_id=acting_user_id,
#                     create_real_contribution=payload.create_real_contribution,
#                 )

#             self.repository.create_audit_log(
#                 user_id=acting_user_id,
#                 action=(
#                     ActionEnum.APPROVE
#                     if new_status == CooperativeContributionPaymentStatus.SUCCESS
#                     else ActionEnum.REJECT
#                 ),
#                 model="CooperativeContributionPayment",
#                 model_id=payment.id,
#                 changes=json.dumps(
#                     {
#                         "reference": payment.reference,
#                         "new_status": new_status.value,
#                         "create_real_contribution": payload.create_real_contribution,
#                     }
#                 ),
#             )

#             self.repository.commit()

#             fresh_payment = self.repository.get_payment_by_reference(payment.reference)
#             return ContributionPaymentActionResponse(
#                 message=(
#                     "Payment verified successfully."
#                     if new_status == CooperativeContributionPaymentStatus.SUCCESS
#                     else "Payment marked as failed."
#                 ),
#                 payment=ContributionPaymentRead.model_validate(fresh_payment),
#                 fulfilled_contribution=(
#                     ContributionRead.model_validate(fulfilled_contribution)
#                     if fulfilled_contribution
#                     else None
#                 ),
#             )

#         except Exception as exc:
#             self.repository.rollback()
#             logging_helper.log_exception(
#                 "Failed to manually verify contribution payment",
#                 exc,
#             )
#             raise HTTPException(
#                 status_code=500,
#                 detail=f"Failed to manually verify contribution payment: {exc}",
#             ) from exc

#     # =========================================================================
#     # WEBHOOK / CALLBACK RECONCILIATION
#     # =========================================================================

#     def reconcile_payment_webhook(
#         self,
#         payload: ContributionPaymentWebhookIn,
#         *,
#         acting_user_id: Optional[int] = None,
#     ) -> ContributionPaymentActionResponse:
#         """
#         Reconcile a contribution payment using a webhook or callback payload.

#         Current scope
#         -------------
#         This method intentionally remains generic. In a real Paystack integration,
#         you would add:
#         - signature verification
#         - event shape validation
#         - event type filtering
#         - replay protection

#         Args:
#             payload: Webhook reconciliation payload.
#             acting_user_id: Optional internal actor ID if invoked by a trusted job/process.

#         Returns:
#             ContributionPaymentActionResponse.
#         """
#         payment = self.repository.get_payment_by_reference(payload.reference)
#         if payment is None:
#             raise HTTPException(status_code=404, detail="Payment record not found.")

#         normalized_gateway_status = payload.gateway_status.strip().lower()
#         new_status = (
#             CooperativeContributionPaymentStatus.SUCCESS
#             if normalized_gateway_status in {"success", "successful", "paid", "completed"}
#             else CooperativeContributionPaymentStatus.FAILED
#         )

#         try:
#             amount_paid = (
#                 self._normalize_decimal(payload.amount_paid)
#                 if payload.amount_paid is not None
#                 else self._normalize_decimal(payment.amount)
#             )

#             self.repository.update_payment_reconciliation(
#                 payment,
#                 status=new_status,
#                 gateway_status=payload.gateway_status,
#                 amount_paid=amount_paid,
#                 gateway_amount_paid_subunit=payload.gateway_amount_paid_subunit,
#                 payment_date=payload.payment_date,
#                 webhook_received_at=datetime.utcnow(),
#                 verified_at=datetime.utcnow(),
#                 paid_at=datetime.utcnow()
#                 if new_status == CooperativeContributionPaymentStatus.SUCCESS
#                 else None,
#                 gateway_response_json=payload.raw_payload,
#                 failure_reason=(
#                     None
#                     if new_status == CooperativeContributionPaymentStatus.SUCCESS
#                     else f"Webhook reconciliation marked payment as {payload.gateway_status}"
#                 ),
#             )

#             self.repository.create_payment_verification(
#                 program_id=payment.program_id,
#                 purpose=CooperativePaymentPurpose.CONTRIBUTION,
#                 verification_status=(
#                     CooperativeVerificationStatus.VERIFIED
#                     if new_status == CooperativeContributionPaymentStatus.SUCCESS
#                     else CooperativeVerificationStatus.REJECTED
#                 ),
#                 contributor_id=payment.contributor_id,
#                 amount=amount_paid,
#                 currency_id=payment.currency_id,
#                 payment_reference=payment.reference,
#                 payment_channel="WEBHOOK",
#                 gateway_name=payment.gateway.value,
#                 gateway_event_id=None,
#                 evidence_url=None,
#                 note=json.dumps(payload.raw_payload) if payload.raw_payload else None,
#                 contribution_id=payment.contribution_id,
#                 loan_repayment_id=None,
#                 verified_by_user_id=acting_user_id,
#                 rejection_reason=(
#                     None
#                     if new_status == CooperativeContributionPaymentStatus.SUCCESS
#                     else f"Webhook reconciliation marked payment as {payload.gateway_status}"
#                 ),
#             )

#             fulfilled_contribution = None
#             if new_status == CooperativeContributionPaymentStatus.SUCCESS:
#                 fulfilled_contribution, _ = self._fulfill_payment_into_contribution_if_needed(
#                     payment_reference=payment.reference,
#                     acting_user_id=acting_user_id,
#                     create_real_contribution=True,
#                 )

#             self.repository.commit()

#             fresh_payment = self.repository.get_payment_by_reference(payment.reference)
#             return ContributionPaymentActionResponse(
#                 message=(
#                     "Webhook reconciled successfully."
#                     if new_status == CooperativeContributionPaymentStatus.SUCCESS
#                     else "Webhook marked payment as failed."
#                 ),
#                 payment=ContributionPaymentRead.model_validate(fresh_payment),
#                 fulfilled_contribution=(
#                     ContributionRead.model_validate(fulfilled_contribution)
#                     if fulfilled_contribution
#                     else None
#                 ),
#             )

#         except Exception as exc:
#             self.repository.rollback()
#             logging_helper.log_exception(
#                 "Failed to reconcile contribution payment webhook",
#                 exc,
#             )
#             raise HTTPException(
#                 status_code=500,
#                 detail=f"Failed to reconcile contribution payment webhook: {exc}",
#             ) from exc

#     # =========================================================================
#     # READ / LIST HELPERS
#     # =========================================================================

#     def get_contribution(self, contribution_id: int) -> ContributionRead:
#         """
#         Fetch a single contribution by ID.

#         Args:
#             contribution_id: Contribution primary key.

#         Returns:
#             ContributionRead schema.

#         Raises:
#             HTTPException: If the contribution is not found.
#         """
#         contribution = self.repository.get_contribution_by_id(
#             contribution_id,
#             with_related=True,
#         )
#         if contribution is None:
#             raise HTTPException(status_code=404, detail="Contribution not found.")
#         return ContributionRead.model_validate(contribution)

#     def list_contributions(
#         self,
#         *,
#         program_id: Optional[int] = None,
#         contributor_id: Optional[int] = None,
#         status: Optional[CooperativeVerificationStatus] = None,
#         source: Optional[CooperativeContributionSource] = None,
#         batch_reference: Optional[str] = None,
#         bulk_upload_reference: Optional[str] = None,
#         payment_date_from: Optional[date] = None,
#         payment_date_to: Optional[date] = None,
#         period_start_from: Optional[date] = None,
#         period_start_to: Optional[date] = None,
#         search_term: Optional[str] = None,
#         skip: int = 0,
#         limit: int = 100,
#     ) -> ContributionListResponse:
#         """
#         List contributions with filters.

#         Args:
#             program_id: Optional program filter.
#             contributor_id: Optional contributor filter.
#             status: Optional verification status filter.
#             source: Optional source filter.
#             batch_reference: Optional batch reference filter.
#             bulk_upload_reference: Optional import reference filter.
#             payment_date_from: Optional payment date lower bound.
#             payment_date_to: Optional payment date upper bound.
#             period_start_from: Optional period start lower bound.
#             period_start_to: Optional period start upper bound.
#             search_term: Optional note/reference search term.
#             skip: Offset.
#             limit: Page size.

#         Returns:
#             ContributionListResponse.
#         """
#         total, items = self.repository.list_contributions(
#             program_id=program_id,
#             contributor_id=contributor_id,
#             status=status,
#             source=source,
#             batch_reference=batch_reference,
#             bulk_upload_reference=bulk_upload_reference,
#             payment_date_from=payment_date_from,
#             payment_date_to=payment_date_to,
#             period_start_from=period_start_from,
#             period_start_to=period_start_to,
#             search_term=search_term,
#             skip=skip,
#             limit=limit,
#         )
#         return ContributionListResponse(
#             total=total,
#             items=[ContributionRead.model_validate(item) for item in items],
#         )

#     # =========================================================================
#     # REVIEWER NOTIFICATION
#     # =========================================================================

#     def notify_reviewer(
#         self,
#         payload: ContributionReviewerNotifyIn,
#         *,
#         acting_user_id: int,
#     ):
#         """
#         Create a contribution reviewer notification.

#         This is a lightweight DB notification record creator. It does not
#         directly send email/SMS/WhatsApp; that should happen in a downstream
#         dispatcher or job.

#         Args:
#             payload: Reviewer notification payload.
#             acting_user_id: Authenticated actor user ID.

#         Returns:
#             CooperativeNotification ORM instance.
#         """
#         contribution = self.repository.get_contribution_by_id(
#             payload.contribution_id,
#             with_related=True,
#         )
#         if contribution is None:
#             raise HTTPException(status_code=404, detail="Contribution not found.")

#         if contribution.program_id != payload.program_id:
#             raise HTTPException(
#                 status_code=400,
#                 detail="Contribution does not belong to the supplied program.",
#             )

#         try:
#             notification = self.repository.create_notification(
#                 program_id=payload.program_id,
#                 contributor_id=contribution.contributor_id,
#                 user_id=payload.reviewer_user_id,
#                 channel=payload.channel,
#                 subject=payload.subject or "Contribution awaiting verification",
#                 message=payload.message,
#                 reference_table="cooperative_contributions",
#                 reference_id=contribution.id,
#                 status=CooperativeNotificationStatus.PENDING,
#             )

#             self.repository.commit()
#             return notification

#         except Exception as exc:
#             self.repository.rollback()
#             logging_helper.log_exception(
#                 "Failed to notify contribution reviewer",
#                 exc,
#             )
#             raise HTTPException(
#                 status_code=500,
#                 detail=f"Failed to notify reviewer: {exc}",
#             ) from exc
