# routes/cooperative_contribution_routes.py
from __future__ import annotations

"""
routes/cooperative_contribution_routes.py

API routes for Cooperative Contribution Management.

Purpose
-------
This module exposes all HTTP endpoints required for the Contribution Management
Module and delegates business logic to the cooperative contribution service.

Implemented capabilities
------------------------
- payroll batch import
- bulk contribution creation for selected employee contributors
- direct contribution submission
- multipart proof upload
- contribution verification
- contribution rejection
- idempotent posting into wallet and ledger
- cached balance recomputation
- payment intent initialization
- manual payment verification / reconciliation
- webhook / callback reconciliation
- employee contributors-yet-to-contribute template preview
- employee contributors-yet-to-contribute Excel template download
- contribution listing and fetch-by-id
- reviewer/admin notification record creation

Important route-layer responsibilities
--------------------------------------
This route module is responsible for:
- request parsing
- dependency injection
- multipart/form parsing
- response shaping
- transport-level error handling

This route module is NOT responsible for:
- persistence
- business workflow orchestration
- S3 upload internals
- SMTP delivery internals
- idempotent posting logic
- payment fulfillment logic

Those responsibilities belong to the service layer.
"""

from typing import Any, Optional

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Response,
    UploadFile,
    status,
)
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user
from app.db.database import get_db
from app.models.all_models import (
    CooperativeContributionSource,
    CooperativeNotificationChannel,
    CooperativeVerificationStatus,
    User,
)
from app.repositories.cooperative_contribution_repository import (
    CooperativeContributionRepository,
)
from app.schemas.cooperative_contribution_schemas import (
    BulkSelectedEmployeeContributionIn,
    BulkSelectedEmployeeContributionMultipartForm,
    BulkSelectedEmployeeContributionResult,
    CachedBalanceRecomputeResponse,
    ContributionActionResponse,
    ContributionListResponse,
    ContributionPaymentActionResponse,
    ContributionPaymentIntentIn,
    ContributionPaymentIntentOut,
    ContributionPaymentManualVerifyIn,
    ContributionPaymentWebhookIn,
    ContributionRead,
    ContributionRejectIn,
    ContributionReviewerNotifyIn,
    ContributionVerifyIn,
    DirectContributionCreateIn,
    DirectContributionMultipartForm,
    EmployeeYetToContributeTemplateRequest,
    EmployeeYetToContributeTemplateResponse,
    PayrollContributionBatchIn,
    PayrollContributionBatchMultipartForm,
    PayrollContributionBatchResult,
)
from app.services.cooperative_contribution_service import (
    CooperativeContributionService,
)

router = APIRouter(
    # prefix="/cooperative/contributions", tags=["Cooperative: Contributions"]
)


# ============================================================================
# DEPENDENCY HELPERS
# ============================================================================


def get_contribution_service(
    db: Session = Depends(get_db),
) -> CooperativeContributionService:
    """
    Provide a fully initialized contribution service.

    Args:
        db: Active SQLAlchemy session.

    Returns:
        CooperativeContributionService instance.
    """
    repository = CooperativeContributionRepository(db)
    return CooperativeContributionService(repository)


def _extract_current_user_id(current_user: Any) -> int:
    """
    Extract user ID from the authenticated principal.

    This helper supports either:
    - ORM User instance
    - Pydantic user schema with `.id`
    - dict-like principal containing `id`

    Args:
        current_user: Authenticated user principal.

    Returns:
        Integer user ID.

    Raises:
        HTTPException: If user ID cannot be determined.
    """
    if current_user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )

    if isinstance(current_user, dict):
        user_id = current_user.get("id")
        if user_id:
            return int(user_id)

    user_id = getattr(current_user, "id", None)
    if user_id is not None:
        return int(user_id)

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Unable to resolve authenticated user ID.",
    )


# ============================================================================
# READ / LIST ENDPOINTS
# ============================================================================


@router.get(
    "/cooperative/contributions/",
    response_model=ContributionListResponse,
    summary="List contributions",
)
def list_contributions(
    program_id: Optional[int] = Query(None, gt=0),
    contributor_id: Optional[int] = Query(None, gt=0),
    status_filter: Optional[CooperativeVerificationStatus] = Query(
        None,
        alias="status",
    ),
    source: Optional[CooperativeContributionSource] = Query(None),
    batch_reference: Optional[str] = Query(None),
    bulk_upload_reference: Optional[str] = Query(None),
    payment_date_from: Optional[str] = Query(None),
    payment_date_to: Optional[str] = Query(None),
    period_start_from: Optional[str] = Query(None),
    period_start_to: Optional[str] = Query(None),
    search_term: Optional[str] = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    service: CooperativeContributionService = Depends(get_contribution_service),
    current_user: Any = Depends(get_current_user),
) -> ContributionListResponse:
    """
    List cooperative contributions with optional filters.

    Query parameters support filtering by:
    - program
    - contributor
    - contribution verification status
    - contribution source
    - batch/upload references
    - payment and period date ranges
    - note/reference text search

    Args:
        program_id: Optional cooperative program filter.
        contributor_id: Optional contributor filter.
        status_filter: Optional verification status filter.
        source: Optional contribution source filter.
        batch_reference: Optional batch reference.
        bulk_upload_reference: Optional bulk upload reference.
        payment_date_from: Optional payment date lower bound in YYYY-MM-DD format.
        payment_date_to: Optional payment date upper bound in YYYY-MM-DD format.
        period_start_from: Optional period-start lower bound in YYYY-MM-DD format.
        period_start_to: Optional period-start upper bound in YYYY-MM-DD format.
        search_term: Optional note/reference search term.
        skip: Pagination offset.
        limit: Pagination size.
        service: Contribution service dependency.
        current_user: Authenticated user.

    Returns:
        Paginated contribution list response.
    """
    from datetime import date

    def _parse_date(value: Optional[str], field_name: str) -> Optional[date]:
        if value is None:
            return None
        try:
            return date.fromisoformat(value)
        except ValueError as exc:
            raise HTTPException(
                status_code=422,
                detail=f"{field_name} must be a valid ISO date (YYYY-MM-DD).",
            ) from exc

    return service.list_contributions(
        program_id=program_id,
        contributor_id=contributor_id,
        status=status_filter,
        source=source,
        batch_reference=batch_reference,
        bulk_upload_reference=bulk_upload_reference,
        payment_date_from=_parse_date(payment_date_from, "payment_date_from"),
        payment_date_to=_parse_date(payment_date_to, "payment_date_to"),
        period_start_from=_parse_date(period_start_from, "period_start_from"),
        period_start_to=_parse_date(period_start_to, "period_start_to"),
        search_term=search_term,
        skip=skip,
        limit=limit,
    )


@router.get(
    "/cooperative/contributions/{contribution_id}",
    response_model=ContributionRead,
    summary="Get contribution by ID",
)
def get_contribution(
    contribution_id: int,
    service: CooperativeContributionService = Depends(get_contribution_service),
    current_user: Any = Depends(get_current_user),
) -> ContributionRead:
    """
    Get a single contribution by ID.

    Args:
        contribution_id: Contribution primary key.
        service: Contribution service dependency.
        current_user: Authenticated user.

    Returns:
        Contribution read response.
    """
    return service.get_contribution(contribution_id)


# ============================================================================
# PAYROLL BATCH IMPORT ENDPOINTS
# ============================================================================


@router.post(
    "/cooperative/contributions/payroll-batch-import",
    response_model=PayrollContributionBatchResult,
    status_code=status.HTTP_201_CREATED,
    summary="Import payroll contribution batch",
)
def import_payroll_batch(
    payload: PayrollContributionBatchIn,
    service: CooperativeContributionService = Depends(get_contribution_service),
    current_user: Any = Depends(get_current_user),
) -> PayrollContributionBatchResult:
    """
    Import payroll contribution rows as pending contributions.

    This endpoint expects a JSON payload containing batch metadata and lines.

    Args:
        payload: Payroll batch payload.
        service: Contribution service dependency.
        current_user: Authenticated user.

    Returns:
        Payroll batch import result.
    """
    acting_user_id = _extract_current_user_id(current_user)
    return service.import_payroll_batch(payload, acting_user_id=acting_user_id)


@router.post(
    "/cooperative/contributions/payroll-batch-import/multipart",
    response_model=PayrollContributionBatchResult,
    status_code=status.HTTP_201_CREATED,
    summary="Import payroll contribution batch via multipart form",
)
def import_payroll_batch_multipart(
    form_data: PayrollContributionBatchMultipartForm = Depends(
        PayrollContributionBatchMultipartForm.as_form
    ),
    service: CooperativeContributionService = Depends(get_contribution_service),
    current_user: Any = Depends(get_current_user),
) -> PayrollContributionBatchResult:
    """
    Import payroll contribution rows via multipart form.

    This endpoint is useful when the frontend sends a `payload_json` form field
    as multipart/form-data.

    Args:
        form_data: Multipart form helper.
        service: Contribution service dependency.
        current_user: Authenticated user.

    Returns:
        Payroll batch import result.
    """
    acting_user_id = _extract_current_user_id(current_user)
    payload = form_data.parse_payload()
    return service.import_payroll_batch(payload, acting_user_id=acting_user_id)


# ============================================================================
# BULK CREATION FOR SELECTED EMPLOYEE CONTRIBUTORS
# ============================================================================


@router.post(
    "/cooperative/contributions/bulk-selected-employees",
    response_model=BulkSelectedEmployeeContributionResult,
    status_code=status.HTTP_201_CREATED,
    summary="Create bulk contributions for selected employee contributors",
)
def create_bulk_contributions_for_selected_employees(
    payload: BulkSelectedEmployeeContributionIn,
    service: CooperativeContributionService = Depends(get_contribution_service),
    current_user: Any = Depends(get_current_user),
) -> BulkSelectedEmployeeContributionResult:
    """
    Create pending contribution rows for selected employee contributors.

    This endpoint is useful for admin/finance users manually selecting staff
    contributors for a target contribution period.

    Args:
        payload: Bulk selected employee contribution payload.
        service: Contribution service dependency.
        current_user: Authenticated user.

    Returns:
        Bulk contribution creation result.
    """
    acting_user_id = _extract_current_user_id(current_user)
    return service.create_bulk_contributions_for_selected_employees(
        payload,
        acting_user_id=acting_user_id,
    )


@router.post(
    "/cooperative/contributions/bulk-selected-employees/multipart",
    response_model=BulkSelectedEmployeeContributionResult,
    status_code=status.HTTP_201_CREATED,
    summary="Create bulk contributions for selected employee contributors via multipart form",
)
def create_bulk_contributions_for_selected_employees_multipart(
    form_data: BulkSelectedEmployeeContributionMultipartForm = Depends(
        BulkSelectedEmployeeContributionMultipartForm.as_form
    ),
    service: CooperativeContributionService = Depends(get_contribution_service),
    current_user: Any = Depends(get_current_user),
) -> BulkSelectedEmployeeContributionResult:
    """
    Create pending contribution rows for selected employee contributors via
    multipart form using a `payload_json` field.

    Args:
        form_data: Multipart form helper.
        service: Contribution service dependency.
        current_user: Authenticated user.

    Returns:
        Bulk contribution creation result.
    """
    acting_user_id = _extract_current_user_id(current_user)
    payload = form_data.parse_payload()
    return service.create_bulk_contributions_for_selected_employees(
        payload,
        acting_user_id=acting_user_id,
    )


# ============================================================================
# DIRECT CONTRIBUTION SUBMISSION ENDPOINTS
# ============================================================================


@router.post(
    "/cooperative/contributions/direct-submit",
    response_model=ContributionActionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Submit direct contribution",
)
def submit_direct_contribution(
    payload: DirectContributionCreateIn,
    service: CooperativeContributionService = Depends(get_contribution_service),
    current_user: Any = Depends(get_current_user),
) -> ContributionActionResponse:
    """
    Submit a direct contribution without file upload.

    Intended mostly for non-employee contributors.

    Args:
        payload: Direct contribution payload.
        service: Contribution service dependency.
        current_user: Authenticated user.

    Returns:
        Contribution action response.
    """
    acting_user_id = _extract_current_user_id(current_user)
    return service.submit_direct_contribution(
        payload,
        acting_user_id=acting_user_id,
        evidence_file=None,
    )


@router.post(
    "/cooperative/contributions/direct-submit/multipart",
    response_model=ContributionActionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Submit direct contribution with multipart proof upload",
)
def submit_direct_contribution_multipart(
    form_data: DirectContributionMultipartForm = Depends(
        DirectContributionMultipartForm.as_form
    ),
    evidence_file: Optional[UploadFile] = File(
        None,
        description="Optional proof/evidence file for the direct contribution.",
    ),
    service: CooperativeContributionService = Depends(get_contribution_service),
    current_user: Any = Depends(get_current_user),
) -> ContributionActionResponse:
    """
    Submit a direct contribution using multipart/form-data.

    Expected form fields
    --------------------
    - payload_json: JSON string matching DirectContributionCreateIn
    - evidence_file: optional uploaded proof file

    Args:
        form_data: Multipart form helper containing `payload_json`.
        evidence_file: Optional uploaded file.
        service: Contribution service dependency.
        current_user: Authenticated user.

    Returns:
        Contribution action response.
    """
    acting_user_id = _extract_current_user_id(current_user)
    payload = form_data.parse_payload()
    return service.submit_direct_contribution(
        payload,
        acting_user_id=acting_user_id,
        evidence_file=evidence_file,
    )


# ============================================================================
# VERIFICATION / REJECTION / POSTING ENDPOINTS
# ============================================================================


@router.post(
    "/cooperative/contributions/{contribution_id}/verify",
    response_model=ContributionActionResponse,
    summary="Verify contribution",
)
def verify_contribution(
    contribution_id: int,
    payload: ContributionVerifyIn,
    service: CooperativeContributionService = Depends(get_contribution_service),
    current_user: Any = Depends(get_current_user),
) -> ContributionActionResponse:
    """
    Verify a contribution and post it idempotently into wallet and ledger.

    Authorization
    -------------
    Only FINANCIAL_SECRETARY or superuser should be allowed. This is enforced
    inside the service layer.

    Args:
        contribution_id: Contribution ID.
        payload: Verification payload.
        service: Contribution service dependency.
        current_user: Authenticated user.

    Returns:
        Contribution action response with posting result.
    """
    acting_user_id = _extract_current_user_id(current_user)
    return service.verify_contribution(
        contribution_id,
        payload,
        acting_user_id=acting_user_id,
    )


@router.post(
    "/cooperative/contributions/{contribution_id}/reject",
    response_model=ContributionActionResponse,
    summary="Reject contribution",
)
def reject_contribution(
    contribution_id: int,
    payload: ContributionRejectIn,
    service: CooperativeContributionService = Depends(get_contribution_service),
    current_user: Any = Depends(get_current_user),
) -> ContributionActionResponse:
    """
    Reject a contribution without affecting balances.

    Authorization
    -------------
    Only FINANCIAL_SECRETARY or superuser should be allowed. This is enforced
    inside the service layer.

    Args:
        contribution_id: Contribution ID.
        payload: Rejection payload.
        service: Contribution service dependency.
        current_user: Authenticated user.

    Returns:
        Contribution action response.
    """
    acting_user_id = _extract_current_user_id(current_user)
    return service.reject_contribution(
        contribution_id,
        payload,
        acting_user_id=acting_user_id,
    )


@router.post(
    "/cooperative/contributions/{contribution_id}/recompute-balances",
    response_model=CachedBalanceRecomputeResponse,
    summary="Recompute contributor cached balances from contribution owner",
)
def recompute_contribution_owner_balances(
    contribution_id: int,
    service: CooperativeContributionService = Depends(get_contribution_service),
    current_user: Any = Depends(get_current_user),
) -> CachedBalanceRecomputeResponse:
    """
    Recompute cached balances for the contributor who owns a contribution.

    This is useful for recovery/administrative maintenance scenarios.

    Args:
        contribution_id: Contribution ID.
        service: Contribution service dependency.
        current_user: Authenticated user.

    Returns:
        Cached balance recomputation response.
    """
    contribution = service.get_contribution(contribution_id)
    return service.recompute_contributor_cached_balances(contribution.contributor_id)


@router.post(
    "/cooperative/contributions/contributors/{contributor_id}/recompute-balances",
    response_model=CachedBalanceRecomputeResponse,
    summary="Recompute cached balances for a contributor",
)
def recompute_contributor_balances(
    contributor_id: int,
    service: CooperativeContributionService = Depends(get_contribution_service),
    current_user: Any = Depends(get_current_user),
) -> CachedBalanceRecomputeResponse:
    """
    Recompute cached balances for a specific contributor.

    Args:
        contributor_id: Contributor ID.
        service: Contribution service dependency.
        current_user: Authenticated user.

    Returns:
        Cached balance recomputation response.
    """
    return service.recompute_contributor_cached_balances(contributor_id)


# ============================================================================
# PAYMENT INTENT / RECONCILIATION ENDPOINTS
# ============================================================================


@router.post(
    "/cooperative/contributions/payments/initialize",
    response_model=ContributionPaymentIntentOut,
    status_code=status.HTTP_201_CREATED,
    summary="Initialize contribution payment intent",
)
def initialize_payment_intent(
    payload: ContributionPaymentIntentIn,
    service: CooperativeContributionService = Depends(get_contribution_service),
    current_user: Any = Depends(get_current_user),
) -> ContributionPaymentIntentOut:
    """
    Initialize a payment attempt for a contribution.

    This creates a payment record only; it does not yet create a verified
    contribution row.

    Args:
        payload: Payment intent payload.
        service: Contribution service dependency.
        current_user: Authenticated user.

    Returns:
        Payment intent response.
    """
    acting_user_id = _extract_current_user_id(current_user)
    return service.initialize_payment_intent(
        payload,
        acting_user_id=acting_user_id,
    )


@router.post(
    "/cooperative/contributions/payments/manual-verify",
    response_model=ContributionPaymentActionResponse,
    summary="Manually verify or reconcile contribution payment",
)
def manual_verify_payment(
    payload: ContributionPaymentManualVerifyIn,
    service: CooperativeContributionService = Depends(get_contribution_service),
    current_user: Any = Depends(get_current_user),
) -> ContributionPaymentActionResponse:
    """
    Manually verify or reconcile a contribution payment attempt.

    Authorization
    -------------
    Only FINANCIAL_SECRETARY or superuser should be allowed. This is enforced
    inside the service layer.

    Args:
        payload: Manual verification payload.
        service: Contribution service dependency.
        current_user: Authenticated user.

    Returns:
        Payment action response.
    """
    acting_user_id = _extract_current_user_id(current_user)
    return service.manual_verify_payment(
        payload,
        acting_user_id=acting_user_id,
    )


@router.post(
    "/cooperative/contributions/payments/webhook-reconcile",
    response_model=ContributionPaymentActionResponse,
    summary="Reconcile contribution payment webhook/callback",
)
def reconcile_payment_webhook(
    payload: ContributionPaymentWebhookIn,
    service: CooperativeContributionService = Depends(get_contribution_service),
    current_user: Optional[Any] = Depends(get_current_user),
) -> ContributionPaymentActionResponse:
    """
    Reconcile a payment webhook/callback payload.

    This endpoint may be used by:
    - an internal authenticated caller
    - a webhook consumer flow

    Note
    ----
    Gateway signature validation is not implemented here. Add that separately
    if integrating a real payment provider webhook.

    Args:
        payload: Webhook reconciliation payload.
        service: Contribution service dependency.
        current_user: Optional authenticated user.

    Returns:
        Payment action response.
    """
    acting_user_id = None
    if current_user is not None:
        try:
            acting_user_id = _extract_current_user_id(current_user)
        except HTTPException:
            acting_user_id = None

    return service.reconcile_payment_webhook(
        payload,
        acting_user_id=acting_user_id,
    )


# ============================================================================
# TEMPLATE PREVIEW / DOWNLOAD ENDPOINTS
# ============================================================================


@router.post(
    "/cooperative/contributions/template/preview",
    response_model=EmployeeYetToContributeTemplateResponse,
    summary="Preview employee contributors yet to contribute for a period",
)
def preview_employee_contribution_template(
    payload: EmployeeYetToContributeTemplateRequest,
    service: CooperativeContributionService = Depends(get_contribution_service),
    current_user: Any = Depends(get_current_user),
) -> EmployeeYetToContributeTemplateResponse:
    """
    Preview employee contributors who have not yet contributed for a target period.

    Args:
        payload: Template request payload.
        service: Contribution service dependency.
        current_user: Authenticated user.

    Returns:
        Template preview response.
    """
    return service.preview_employee_contribution_template(payload)


@router.post(
    "/cooperative/contributions/template/download",
    summary="Download Excel template of employee contributors yet to contribute",
)
def download_employee_contribution_template(
    payload: EmployeeYetToContributeTemplateRequest,
    service: CooperativeContributionService = Depends(get_contribution_service),
    current_user: Any = Depends(get_current_user),
):
    """
    Download an Excel file containing employee contributors who have not yet
    made their contribution for the specified period.

    This file can be used as a working template for bulk contribution upload.

    Args:
        payload: Template request payload.
        service: Contribution service dependency.
        current_user: Authenticated user.

    Returns:
        StreamingResponse containing the generated Excel file.
    """
    file_bytes, filename = service.generate_employee_contribution_template_excel(
        payload
    )

    return StreamingResponse(
        iter([file_bytes]),
        media_type=(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ),
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
        },
    )


# ============================================================================
# REVIEWER / ADMIN NOTIFICATION ENDPOINTS
# ============================================================================


@router.post(
    "/cooperative/contributions/reviewer-notify",
    summary="Create reviewer/admin notification for a contribution",
)
def notify_reviewer(
    payload: ContributionReviewerNotifyIn,
    service: CooperativeContributionService = Depends(get_contribution_service),
    current_user: Any = Depends(get_current_user),
):
    """
    Create a reviewer/admin notification record tied to a contribution.

    This endpoint persists a CooperativeNotification row for workflow or UI use.

    Args:
        payload: Reviewer notification payload.
        service: Contribution service dependency.
        current_user: Authenticated user.

    Returns:
        Created notification ORM object serialized as dict by FastAPI.
    """
    acting_user_id = _extract_current_user_id(current_user)
    notification = service.notify_reviewer(
        payload,
        acting_user_id=acting_user_id,
    )
    return {
        "message": "Reviewer notification created successfully.",
        "notification_id": notification.id,
        "channel": notification.channel.value,
        "status": notification.status.value,
        "reference_table": notification.reference_table,
        "reference_id": notification.reference_id,
    }


# from __future__ import annotations

# """
# routes/cooperative_contribution_routes.py

# FastAPI routes for Cooperative Contribution Management.

# What this module exposes
# ------------------------
# This route module provides HTTP endpoints for the full contribution workflow,
# including:

# 1. Employee payroll batch contribution import
# 2. Bulk contribution creation for selected employee contributors
# 3. Download of Excel template for employee contributors who have not yet
#    contributed for a specified period
# 4. Non-employee direct contribution submission (JSON and multipart)
# 5. Contribution retrieval and listing
# 6. Contribution verification and rejection
# 7. Contribution payment-intent initialization
# 8. Manual payment verification/reconciliation
# 9. Webhook/callback reconciliation
# 10. Reviewer notification creation

# Architectural responsibility
# ----------------------------
# - Route layer:
#     Handles HTTP transport concerns only.
#     Examples:
#     - request parsing
#     - dependency injection
#     - multipart payload parsing
#     - returning file/stream responses

# - Service layer:
#     Handles validation, business rules, orchestration, and transaction control.

# - Repository layer:
#     Handles persistence and query composition.

# Security notes
# --------------
# - General authenticated access is used for read and self-service endpoints.
# - Financial Secretary restrictions are enforced for verification/rejection
#   and manual reconciliation endpoints.
# - Superuser bypass is expected to be supported by the auth dependency/service
#   layer where appropriate.

# Important assumptions
# ---------------------
# This module assumes the following project utilities already exist:

# - `get_db` in `app.db.database`
# - `get_current_active_user` in `app.auth.dependencies`
# - `require_role` in `app.auth.dependencies`
# - `User` ORM model in `app.models.all_models`

# If your actual project uses slightly different dependency names or return types,
# adjust the imports accordingly.
# """

# import json
# from datetime import date
# from io import BytesIO
# from typing import Any, Dict, List, Optional, Sequence

# from fastapi import (
#     APIRouter,
#     Depends,
#     File,
#     Form,
#     HTTPException,
#     Query,
#     UploadFile,
#     status,
# )
# from fastapi.responses import StreamingResponse
# from pydantic import BaseModel, Field, ValidationError
# from sqlalchemy.orm import Session

# from app.auth.dependencies import get_current_active_user, require_role
# from app.db.database import get_db
# from app.models.all_models import (
#     CooperativeContributionSource,
#     CooperativeVerificationStatus,
#     User,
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
#     ContributionPaymentWebhookIn,
#     ContributionRead,
#     ContributionRejectIn,
#     ContributionReviewerNotifyIn,
#     ContributionVerifyIn,
#     DirectContributionCreateIn,
#     PayrollContributionBatchIn,
#     PayrollContributionBatchResult,
# )
# from app.services.cooperative_contribution_service import (
#     CooperativeContributionService,
# )

# router = APIRouter(
#     prefix="/cooperative/contributions",
#     tags=["Cooperative Contributions"],
# )


# # ============================================================================
# # AUXILIARY REQUEST SCHEMAS FOR ROUTE-LEVEL USE
# # ============================================================================


# class DirectContributionMultipartForm(BaseModel):
#     """
#     Helper schema used only by the route layer for parsing multipart direct
#     contribution submissions.

#     Expected multipart field:
#         payload_json = JSON string matching DirectContributionCreateIn

#     Why this helper exists
#     ----------------------
#     FastAPI cannot automatically deserialize a nested JSON object from a
#     multipart form field into a Pydantic model without manual parsing.
#     This helper centralizes that parsing logic.
#     """

#     payload_json: str

#     @classmethod
#     def as_form(cls, payload_json: str = Form(...)) -> "DirectContributionMultipartForm":
#         """
#         Parse the multipart form field into a helper object.

#         Args:
#             payload_json: JSON string from multipart form data.

#         Returns:
#             DirectContributionMultipartForm instance.
#         """
#         return cls(payload_json=payload_json)

#     def parse_payload(self) -> DirectContributionCreateIn:
#         """
#         Deserialize the `payload_json` string into the actual direct contribution
#         schema used by the service layer.

#         Returns:
#             DirectContributionCreateIn.

#         Raises:
#             HTTPException: If the JSON is invalid or does not match the schema.
#         """
#         try:
#             data = json.loads(self.payload_json)
#         except json.JSONDecodeError as exc:
#             raise HTTPException(
#                 status_code=400,
#                 detail=f"Invalid payload_json: {exc}",
#             ) from exc

#         try:
#             return DirectContributionCreateIn(**data)
#         except ValidationError as exc:
#             # Return Pydantic validation details in the standard HTTP 422 shape.
#             raise HTTPException(
#                 status_code=422,
#                 detail=exc.errors(),
#             ) from exc


# class SelectedEmployeeContributionLineIn(BaseModel):
#     """
#     One line used for bulk creation of contributions for selected employee
#     contributors.

#     This is intentionally defined in the route layer because the earlier
#     shared schema file may not yet contain this specialized admin payload.

#     Required fields
#     ---------------
#     - contributor_id
#     - amount
#     - period_start

#     Optional fields
#     ---------------
#     - currency_id
#     - period_end
#     - payment_date
#     - evidence_note
#     - batch_reference
#     - bulk_upload_reference
#     - status
#     - source
#     """

#     contributor_id: int = Field(..., gt=0)
#     amount: float = Field(..., gt=0)
#     period_start: date
#     currency_id: Optional[int] = Field(None, gt=0)
#     period_end: Optional[date] = None
#     payment_date: Optional[date] = None
#     evidence_note: Optional[str] = None
#     batch_reference: Optional[str] = None
#     bulk_upload_reference: Optional[str] = None
#     status: Optional[CooperativeVerificationStatus] = None
#     source: Optional[CooperativeContributionSource] = None


# class BulkSelectedEmployeeContributionIn(BaseModel):
#     """
#     Request payload for creating contribution rows for a selected set of
#     employee contributors.

#     Why this payload exists
#     -----------------------
#     This endpoint supports admin/finance workflows where the user explicitly
#     selects employee contributors and posts pending contribution rows in bulk
#     without necessarily uploading a full payroll file.
#     """

#     program_id: int = Field(..., gt=0)
#     default_currency_id: Optional[int] = Field(None, gt=0)
#     default_batch_reference: Optional[str] = None
#     default_bulk_upload_reference: Optional[str] = None
#     default_status: CooperativeVerificationStatus = CooperativeVerificationStatus.PENDING
#     selected_lines: List[SelectedEmployeeContributionLineIn] = Field(
#         ...,
#         min_length=1,
#     )


# class BulkSelectedEmployeeContributionResult(BaseModel):
#     """
#     Response payload for bulk creation of contribution rows for selected
#     employee contributors.
#     """

#     created_count: int
#     skipped_count: int
#     created_contribution_ids: List[int]
#     skipped_reasons: List[str]


# # ============================================================================
# # DEPENDENCY FACTORY
# # ============================================================================


# def get_cooperative_contribution_service(
#     db: Session = Depends(get_db),
# ) -> CooperativeContributionService:
#     """
#     Build the contribution service for the current request.

#     This dependency keeps the route layer thin and ensures that each request
#     receives a service instance bound to the active SQLAlchemy session.

#     Args:
#         db: SQLAlchemy session injected by FastAPI.

#     Returns:
#         CooperativeContributionService instance.
#     """
#     repository = CooperativeContributionRepository(db)
#     return CooperativeContributionService(repository)


# # ============================================================================
# # CREATE / IMPORT ENDPOINTS
# # ============================================================================


# @router.post(
#     "/payroll-batch",
#     response_model=PayrollContributionBatchResult,
#     status_code=status.HTTP_201_CREATED,
#     summary="Import employee payroll contribution batch",
# )
# def import_payroll_contribution_batch(
#     payload: PayrollContributionBatchIn,
#     service: CooperativeContributionService = Depends(get_cooperative_contribution_service),
#     current_user: User = Depends(get_current_active_user),
# ):
#     """
#     Import employee payroll contribution rows in bulk.

#     Behavior
#     --------
#     - Each valid line creates a PENDING contribution row.
#     - Duplicate lines for the same contributor and period are skipped.
#     - Partial success is allowed.

#     Access
#     ------
#     Authenticated endpoint. If your project requires stricter finance/admin
#     access, swap the dependency to a stricter role-based dependency.

#     Args:
#         payload: Payroll batch payload.
#         service: Injected contribution service.
#         current_user: Authenticated user.

#     Returns:
#         PayrollContributionBatchResult summary.
#     """
#     return service.import_payroll_batch(
#         payload,
#         acting_user_id=current_user.id,
#     )


# @router.post(
#     "/bulk-selected-employees",
#     response_model=BulkSelectedEmployeeContributionResult,
#     status_code=status.HTTP_201_CREATED,
#     summary="Create contribution rows for selected employee contributors",
# )
# def create_bulk_contributions_for_selected_employees(
#     payload: BulkSelectedEmployeeContributionIn,
#     service: CooperativeContributionService = Depends(get_cooperative_contribution_service),
#     current_user: User = Depends(get_current_active_user),
# ):
#     """
#     Create contribution rows for a selected set of employee contributors.

#     Use case
#     --------
#     This endpoint is useful when finance/admin users manually select employee
#     contributors from the UI and create pending contribution rows without using
#     the full payroll batch-import structure.

#     Notes
#     -----
#     - Only ACTIVE employee contributors should be accepted by the service layer.
#     - Duplicate period entries are skipped.
#     - Partial success is allowed.

#     Args:
#         payload: Bulk selected employee contribution payload.
#         service: Injected contribution service.
#         current_user: Authenticated user.

#     Returns:
#         Summary of created rows and skipped reasons.
#     """
#     # Convert nested Pydantic models into plain dictionaries because the
#     # service method currently expects `selected_lines` as a sequence of dicts.
#     selected_lines = [line.model_dump() for line in payload.selected_lines]

#     result = service.create_bulk_contributions_for_selected_employees(
#         program_id=payload.program_id,
#         selected_lines=selected_lines,
#         acting_user_id=current_user.id,
#         default_currency_id=payload.default_currency_id,
#         default_batch_reference=payload.default_batch_reference,
#         default_bulk_upload_reference=payload.default_bulk_upload_reference,
#         default_status=payload.default_status,
#     )
#     return BulkSelectedEmployeeContributionResult(**result)


# @router.get(
#     "/template/employee-yet-to-contribute",
#     status_code=status.HTTP_200_OK,
#     summary="Download Excel template of employee contributors yet to contribute for a period",
# )
# def download_employee_contribution_template(
#     program_id: int = Query(..., gt=0, description="Cooperative program ID."),
#     period_start: date = Query(..., description="Contribution period start date."),
#     include_default_amount: bool = Query(
#         True,
#         description="Whether to include suggested default contribution amounts.",
#     ),
#     contributor_ids: Optional[List[int]] = Query(
#         None,
#         description="Optional explicit employee contributor subset.",
#     ),
#     include_inactive_users: bool = Query(
#         False,
#         description="Whether contributors linked to inactive users should be included.",
#     ),
#     service: CooperativeContributionService = Depends(get_cooperative_contribution_service),
#     current_user: User = Depends(get_current_active_user),
# ):
#     """
#     Download an Excel template of employee contributors who have not yet made
#     their contribution for the specified period.

#     Intended workflow
#     -----------------
#     1. Finance/admin downloads this file.
#     2. The file contains rows for eligible employee contributors without
#        contributions for the target period.
#     3. The user fills or adjusts values as needed.
#     4. The file can then be used for bulk upload/import.

#     Response
#     --------
#     Returns a downloadable `.xlsx` file using `StreamingResponse`.

#     Args:
#         program_id: Cooperative program ID.
#         period_start: Target contribution period start.
#         include_default_amount: Include suggested monthly contribution values.
#         contributor_ids: Optional contributor subset.
#         include_inactive_users: Whether inactive linked users are included.
#         service: Injected contribution service.
#         current_user: Authenticated user.

#     Returns:
#         StreamingResponse with Excel file bytes.
#     """
#     file_bytes, filename = service.generate_employee_contribution_template_excel(
#         program_id=program_id,
#         period_start=period_start,
#         include_default_amount=include_default_amount,
#         contributor_ids=contributor_ids,
#         include_inactive_users=include_inactive_users,
#     )

#     # Wrap in BytesIO so FastAPI can stream the generated in-memory workbook.
#     buffer = BytesIO(file_bytes)

#     return StreamingResponse(
#         buffer,
#         media_type=(
#             "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
#         ),
#         headers={
#             "Content-Disposition": f'attachment; filename="{filename}"'
#         },
#     )


# @router.post(
#     "/direct",
#     response_model=ContributionActionResponse,
#     status_code=status.HTTP_201_CREATED,
#     summary="Submit a direct contribution without multipart upload",
# )
# def submit_direct_contribution_json(
#     payload: DirectContributionCreateIn,
#     service: CooperativeContributionService = Depends(get_cooperative_contribution_service),
#     current_user: User = Depends(get_current_active_user),
# ):
#     """
#     Submit a direct contribution using a standard JSON request body.

#     This endpoint is mainly useful for:
#     - internal API clients
#     - service-to-service calls
#     - admin simulations/tests

#     For proof upload scenarios, use the multipart variant instead.

#     Args:
#         payload: Direct contribution schema.
#         service: Injected contribution service.
#         current_user: Authenticated user.

#     Returns:
#         ContributionActionResponse.
#     """
#     return service.submit_direct_contribution(
#         payload,
#         acting_user_id=current_user.id,
#         evidence_file=None,
#     )


# @router.post(
#     "/direct/multipart",
#     response_model=ContributionActionResponse,
#     status_code=status.HTTP_201_CREATED,
#     summary="Submit a direct contribution with proof upload",
# )
# def submit_direct_contribution_multipart(
#     multipart_payload: DirectContributionMultipartForm = Depends(
#         DirectContributionMultipartForm.as_form
#     ),
#     evidence_file: Optional[UploadFile] = File(
#         default=None,
#         description="Optional proof of payment file.",
#     ),
#     service: CooperativeContributionService = Depends(get_cooperative_contribution_service),
#     current_user: User = Depends(get_current_active_user),
# ):
#     """
#     Submit a direct contribution via multipart form-data.

#     Expected multipart fields
#     -------------------------
#     - payload_json: serialized JSON matching DirectContributionCreateIn
#     - evidence_file: optional uploaded proof file

#     Why this route exists
#     ---------------------
#     Direct contribution submission frequently requires proof upload, which is
#     not possible with a plain JSON body alone.

#     Args:
#         multipart_payload: Multipart payload parser helper.
#         evidence_file: Optional proof-of-payment file.
#         service: Injected contribution service.
#         current_user: Authenticated user.

#     Returns:
#         ContributionActionResponse.
#     """
#     payload = multipart_payload.parse_payload()
#     return service.submit_direct_contribution(
#         payload,
#         acting_user_id=current_user.id,
#         evidence_file=evidence_file,
#     )


# # ============================================================================
# # READ / LIST ENDPOINTS
# # ============================================================================


# @router.get(
#     "/{contribution_id}",
#     response_model=ContributionRead,
#     status_code=status.HTTP_200_OK,
#     summary="Get a contribution by ID",
# )
# def get_contribution(
#     contribution_id: int,
#     service: CooperativeContributionService = Depends(get_cooperative_contribution_service),
#     current_user: User = Depends(get_current_active_user),
# ):
#     """
#     Fetch a single contribution record by ID.

#     Notes
#     -----
#     This endpoint currently only requires authentication. If you want to
#     restrict normal contributors to their own records only, add a self-access
#     check in the route or service layer.

#     Args:
#         contribution_id: Contribution primary key.
#         service: Injected contribution service.
#         current_user: Authenticated user.

#     Returns:
#         ContributionRead schema.
#     """
#     return service.get_contribution(contribution_id)


# @router.get(
#     "/",
#     response_model=ContributionListResponse,
#     status_code=status.HTTP_200_OK,
#     summary="List contributions with filters",
# )
# def list_contributions(
#     program_id: Optional[int] = Query(None, gt=0),
#     contributor_id: Optional[int] = Query(None, gt=0),
#     status_filter: Optional[CooperativeVerificationStatus] = Query(
#         None,
#         alias="status",
#     ),
#     source: Optional[CooperativeContributionSource] = Query(None),
#     batch_reference: Optional[str] = Query(None),
#     bulk_upload_reference: Optional[str] = Query(None),
#     payment_date_from: Optional[date] = Query(None),
#     payment_date_to: Optional[date] = Query(None),
#     period_start_from: Optional[date] = Query(None),
#     period_start_to: Optional[date] = Query(None),
#     search_term: Optional[str] = Query(None),
#     skip: int = Query(0, ge=0),
#     limit: int = Query(100, ge=1, le=500),
#     service: CooperativeContributionService = Depends(get_cooperative_contribution_service),
#     current_user: User = Depends(get_current_active_user),
# ):
#     """
#     List contribution records using filterable query parameters.

#     Filter examples
#     ---------------
#     - by program
#     - by contributor
#     - by status
#     - by source
#     - by batch reference
#     - by period/payment date ranges
#     - by simple search term

#     Args:
#         program_id: Optional program filter.
#         contributor_id: Optional contributor filter.
#         status_filter: Optional verification status filter.
#         source: Optional source filter.
#         batch_reference: Optional payroll batch reference filter.
#         bulk_upload_reference: Optional bulk import reference filter.
#         payment_date_from: Optional payment date lower bound.
#         payment_date_to: Optional payment date upper bound.
#         period_start_from: Optional period start lower bound.
#         period_start_to: Optional period start upper bound.
#         search_term: Optional evidence/reference search.
#         skip: Pagination offset.
#         limit: Pagination size.
#         service: Injected contribution service.
#         current_user: Authenticated user.

#     Returns:
#         ContributionListResponse.
#     """
#     return service.list_contributions(
#         program_id=program_id,
#         contributor_id=contributor_id,
#         status=status_filter,
#         source=source,
#         batch_reference=batch_reference,
#         bulk_upload_reference=bulk_upload_reference,
#         payment_date_from=payment_date_from,
#         payment_date_to=payment_date_to,
#         period_start_from=period_start_from,
#         period_start_to=period_start_to,
#         search_term=search_term,
#         skip=skip,
#         limit=limit,
#     )


# # ============================================================================
# # VERIFY / REJECT ENDPOINTS
# # ============================================================================


# @router.post(
#     "/{contribution_id}/verify",
#     response_model=ContributionActionResponse,
#     status_code=status.HTTP_200_OK,
#     summary="Verify and post a pending contribution",
# )
# def verify_contribution(
#     contribution_id: int,
#     payload: ContributionVerifyIn,
#     service: CooperativeContributionService = Depends(get_cooperative_contribution_service),
#     current_user: User = Depends(require_role("FINANCIAL_SECRETARY")),
# ):
#     """
#     Verify and post a pending contribution.

#     Access control
#     --------------
#     Restricted to FINANCIAL_SECRETARY via dependency.
#     Superuser bypass should be handled by the auth dependency/service stack.

#     Business effect
#     ---------------
#     Successful verification may:
#     - mark the contribution as VERIFIED
#     - create a payment verification record
#     - create wallet and ledger entries
#     - update cached contributor balances

#     Args:
#         contribution_id: Contribution primary key.
#         payload: Verification payload.
#         service: Injected contribution service.
#         current_user: Authenticated Financial Secretary.

#     Returns:
#         ContributionActionResponse including posting result.
#     """
#     return service.verify_contribution(
#         contribution_id,
#         payload,
#         acting_user_id=current_user.id,
#     )


# @router.post(
#     "/{contribution_id}/reject",
#     response_model=ContributionActionResponse,
#     status_code=status.HTTP_200_OK,
#     summary="Reject a pending contribution",
# )
# def reject_contribution(
#     contribution_id: int,
#     payload: ContributionRejectIn,
#     service: CooperativeContributionService = Depends(get_cooperative_contribution_service),
#     current_user: User = Depends(require_role("FINANCIAL_SECRETARY")),
# ):
#     """
#     Reject a pending contribution.

#     Access control
#     --------------
#     Restricted to FINANCIAL_SECRETARY.

#     Business effect
#     ---------------
#     Rejection:
#     - marks contribution as REJECTED
#     - may create a rejection verification record
#     - does NOT create wallet or ledger entries
#     - does NOT alter contributor balances

#     Args:
#         contribution_id: Contribution primary key.
#         payload: Rejection payload.
#         service: Injected contribution service.
#         current_user: Authenticated Financial Secretary.

#     Returns:
#         ContributionActionResponse.
#     """
#     return service.reject_contribution(
#         contribution_id,
#         payload,
#         acting_user_id=current_user.id,
#     )


# # ============================================================================
# # PAYMENT INTENT / RECONCILIATION ENDPOINTS
# # ============================================================================


# @router.post(
#     "/payments/initialize",
#     response_model=ContributionPaymentIntentOut,
#     status_code=status.HTTP_201_CREATED,
#     summary="Initialize a contribution payment intent",
# )
# def initialize_contribution_payment_intent(
#     payload: ContributionPaymentIntentIn,
#     service: CooperativeContributionService = Depends(get_cooperative_contribution_service),
#     current_user: User = Depends(get_current_active_user),
# ):
#     """
#     Initialize a contribution payment intent.

#     Important
#     ---------
#     This creates a payment-attempt record only.
#     It does NOT immediately create a verified contribution.

#     Args:
#         payload: Payment intent payload.
#         service: Injected contribution service.
#         current_user: Authenticated user.

#     Returns:
#         ContributionPaymentIntentOut.
#     """
#     return service.initialize_payment_intent(
#         payload,
#         acting_user_id=current_user.id,
#     )


# @router.post(
#     "/payments/manual-verify",
#     response_model=ContributionPaymentActionResponse,
#     status_code=status.HTTP_200_OK,
#     summary="Manually verify/reconcile a contribution payment",
# )
# def manual_verify_contribution_payment(
#     payload: ContributionPaymentManualVerifyIn,
#     service: CooperativeContributionService = Depends(get_cooperative_contribution_service),
#     current_user: User = Depends(require_role("FINANCIAL_SECRETARY")),
# ):
#     """
#     Manually verify or reconcile a contribution payment.

#     Access control
#     --------------
#     Restricted to FINANCIAL_SECRETARY.

#     Typical use case
#     ----------------
#     Finance verifies payment from a bank statement or gateway dashboard, then
#     marks the payment SUCCESS or FAILED and optionally fulfills it into a real
#     contribution.

#     Args:
#         payload: Manual verification payload.
#         service: Injected contribution service.
#         current_user: Authenticated Financial Secretary.

#     Returns:
#         ContributionPaymentActionResponse.
#     """
#     return service.manual_verify_payment(
#         payload,
#         acting_user_id=current_user.id,
#     )


# @router.post(
#     "/payments/webhook",
#     response_model=ContributionPaymentActionResponse,
#     status_code=status.HTTP_200_OK,
#     summary="Reconcile contribution payment from webhook payload",
# )
# def reconcile_contribution_payment_webhook(
#     payload: ContributionPaymentWebhookIn,
#     service: CooperativeContributionService = Depends(get_cooperative_contribution_service),
# ):
#     """
#     Reconcile a contribution payment using a webhook/callback payload.

#     Important security note
#     -----------------------
#     This route currently delegates directly to the service. In production,
#     you should add gateway signature verification and replay protection before
#     accepting external webhook calls.

#     Args:
#         payload: Webhook reconciliation payload.
#         service: Injected contribution service.

#     Returns:
#         ContributionPaymentActionResponse.
#     """
#     return service.reconcile_payment_webhook(payload)


# # ============================================================================
# # OPTIONAL REVIEWER NOTIFICATION ENDPOINT
# # ============================================================================


# @router.post(
#     "/notify-reviewer",
#     status_code=status.HTTP_201_CREATED,
#     summary="Create a contribution reviewer notification",
# )
# def notify_contribution_reviewer(
#     payload: ContributionReviewerNotifyIn,
#     service: CooperativeContributionService = Depends(get_cooperative_contribution_service),
#     current_user: User = Depends(get_current_active_user),
# ):
#     """
#     Create a reviewer notification record for a contribution.

#     Purpose
#     -------
#     This endpoint is useful when submissions should surface immediately to
#     finance reviewers or admins through in-app notifications or later outbound
#     dispatch jobs.

#     Args:
#         payload: Reviewer notification payload.
#         service: Injected contribution service.
#         current_user: Authenticated user.

#     Returns:
#         Notification ORM object or serialized response, depending on service behavior.
#     """
#     return service.notify_reviewer(
#         payload,
#         acting_user_id=current_user.id,
#     )
