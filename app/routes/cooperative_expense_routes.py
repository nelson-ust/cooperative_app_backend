#routes/cooperative_expense_routes.py
from __future__ import annotations

"""
routes/cooperative_expense_routes.py

API routes for the Cooperative Expense Management Module.

Purpose
-------
This module exposes HTTP endpoints for cooperative expense workflows.

Covered capabilities
--------------------
- expense creation
- receipt upload
- request/workflow linkage
- approval and rejection handling
- posting into wallet where appropriate
- tracking posted_wallet_tx_id
- expense lifecycle transitions
- finance reporting support

Architecture
------------
- Route layer:
  - parses transport payloads
  - resolves authenticated user IDs
  - handles multipart/file upload transport concerns
  - delegates business logic to the service layer
- Service layer:
  - owns validation and orchestration
- Repository layer:
  - owns persistence

Notes
-----
- Authentication is required for all endpoints below.
- Receipt upload is handled here at the route layer using the S3 helper.
- Posting into wallet requires a contributor_id because the expense model does
  not directly store contributor_id.
"""

from decimal import Decimal
import os
import uuid
from typing import Any, Optional

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
    status,
)
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user
from app.db.database import get_db
from app.models.all_models import CooperativeExpenseSource, CooperativeExpenseStatus
from app.repositories.cooperative_expense_repository import CooperativeExpenseRepository
from app.schemas.cooperative_expense_schemas import (
    CooperativeExpenseActionResponse,
    CooperativeExpenseApproveIn,
    CooperativeExpenseCreateIn,
    CooperativeExpenseDetailResponse,
    CooperativeExpenseListResponse,
    CooperativeExpenseMultipartCreateForm,
    CooperativeExpensePostIn,
    CooperativeExpenseRead,
    CooperativeExpenseReceiptAttachIn,
    CooperativeExpenseReceiptMultipartForm,
    CooperativeExpenseRejectIn,
    CooperativeExpenseReportFilterIn,
    CooperativeExpenseReportResponse,
    CooperativeExpenseStatusTransitionIn,
    CooperativeExpenseSummaryListResponse,
    CooperativeExpenseUpdateIn,
)
from app.services.cooperative_expense_service import CooperativeExpenseService
from app.utils.s3_utils import upload_file_to_s3

router = APIRouter(
    # prefix="/cooperative/expenses",
    # tags=["Cooperative Expenses"],
)


# ============================================================================
# DEPENDENCY HELPERS
# ============================================================================


def get_expense_service(
    db: Session = Depends(get_db),
) -> CooperativeExpenseService:
    """
    Provide a fully initialized expense service.

    Args:
        db: Active SQLAlchemy session.

    Returns:
        CooperativeExpenseService instance.
    """
    repository = CooperativeExpenseRepository(db)
    return CooperativeExpenseService(repository)


def _extract_current_user_id(current_user: Any) -> int:
    """
    Extract authenticated internal user ID.

    Supported principal shapes
    --------------------------
    - dict with `id` or `user_id`
    - object with `.id` or `.user_id`

    Args:
        current_user: Authenticated principal.

    Returns:
        User ID.

    Raises:
        HTTPException: If user ID cannot be resolved.
    """
    if current_user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )

    if isinstance(current_user, dict):
        raw_user_id = current_user.get("user_id", current_user.get("id"))
        if raw_user_id is not None:
            try:
                return int(raw_user_id)
            except (TypeError, ValueError):
                pass

    raw_user_id = getattr(current_user, "user_id", None)
    if raw_user_id is None:
        raw_user_id = getattr(current_user, "id", None)

    if raw_user_id is not None:
        try:
            return int(raw_user_id)
        except (TypeError, ValueError):
            pass

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Unable to resolve authenticated user ID.",
    )


# ============================================================================
# S3 HELPERS
# ============================================================================


def _upload_expense_receipt_to_s3(
    *,
    file: UploadFile,
    expense_id: Optional[int] = None,
) -> str:
    """
    Upload an expense receipt file to S3 and return the stored reference.

    Expected environment
    --------------------
    - S3_BUCKET_NAME or AWS_S3_BUCKET_NAME

    Args:
        file: Uploaded file.
        expense_id: Optional existing expense ID. If absent, a temp folder is used.

    Returns:
        S3 object key or URL returned by the S3 helper.

    Raises:
        HTTPException: If upload fails or bucket config is missing.
    """
    if file is None:
        raise HTTPException(status_code=400, detail="Receipt file is required.")

    bucket_name = os.getenv("S3_BUCKET_NAME") or os.getenv("AWS_S3_BUCKET_NAME")
    if not bucket_name:
        raise HTTPException(
            status_code=500,
            detail="S3 bucket is not configured.",
        )

    safe_filename = (file.filename or "receipt.bin").strip().replace(" ", "_")
    folder = f"expense_{expense_id}" if expense_id is not None else "draft_expense"

    object_name = (
        f"cooperative/expenses/{folder}/receipts/"
        f"{uuid.uuid4().hex}_{safe_filename}"
    )

    try:
        uploaded_ref = upload_file_to_s3(file.file, bucket_name, object_name)
        return uploaded_ref
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to upload expense receipt: {exc}",
        ) from exc


# ============================================================================
# CREATE / READ / LIST
# ============================================================================


@router.post(
    "/cooperative/expenses/",
    response_model=CooperativeExpenseActionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create expense",
)
def create_expense(
    payload: CooperativeExpenseCreateIn,
    service: CooperativeExpenseService = Depends(get_expense_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeExpenseActionResponse:
    """
    Create an expense.

    Supports:
    - direct expense creation
    - request/workflow linkage via request_id
    - pre-supplied receipt URL/reference if already uploaded

    Args:
        payload: Expense create payload.
        service: Expense service dependency.
        current_user: Authenticated internal user.

    Returns:
        Expense action response.
    """
    acting_user_id = _extract_current_user_id(current_user)
    return service.create_expense(payload, acting_user_id=acting_user_id)


@router.post(
    "/cooperative/expenses/multipart",
    response_model=CooperativeExpenseActionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create expense with multipart receipt upload",
)
def create_expense_multipart(
    form_data: CooperativeExpenseMultipartCreateForm = Depends(
        CooperativeExpenseMultipartCreateForm.as_form
    ),
    receipt_file: Optional[UploadFile] = File(
        None,
        description="Optional expense receipt file.",
    ),
    service: CooperativeExpenseService = Depends(get_expense_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeExpenseActionResponse:
    """
    Create an expense with optional multipart receipt upload.

    Expected multipart fields
    -------------------------
    - payload_json: JSON string matching CooperativeExpenseCreateIn
    - receipt_file: optional uploaded receipt file

    Upload behavior
    ---------------
    - If a receipt file is supplied, it is uploaded to S3 first
    - The stored file reference is injected into the create payload
    - The final payload is then passed to the service layer

    Args:
        form_data: Multipart form parser helper.
        receipt_file: Optional uploaded receipt file.
        service: Expense service dependency.
        current_user: Authenticated internal user.

    Returns:
        Expense action response.
    """
    acting_user_id = _extract_current_user_id(current_user)
    payload = form_data.parse_payload()

    receipt_document_url = payload.receipt_document_url
    if receipt_file is not None:
        receipt_document_url = _upload_expense_receipt_to_s3(
            file=receipt_file,
            expense_id=None,
        )

    final_payload = CooperativeExpenseCreateIn(
        program_id=payload.program_id,
        request_id=payload.request_id,
        expense_source=payload.expense_source,
        category_id=payload.category_id,
        amount=payload.amount,
        currency_id=payload.currency_id,
        expense_date=payload.expense_date,
        vendor_name=payload.vendor_name,
        description=payload.description,
        receipt_document_url=receipt_document_url,
    )

    return service.create_expense(final_payload, acting_user_id=acting_user_id)


@router.get(
    "/cooperative/expenses/",
    response_model=CooperativeExpenseListResponse,
    summary="List expenses",
)
def list_expenses(
    program_id: int = Query(..., gt=0, description="Cooperative program ID."),
    category_id: Optional[int] = Query(None, gt=0),
    status_filter: Optional[CooperativeExpenseStatus] = Query(None, alias="status"),
    expense_source: Optional[CooperativeExpenseSource] = Query(None),
    currency_id: Optional[int] = Query(None, gt=0),
    request_id: Optional[int] = Query(None, gt=0),
    posted_only: Optional[bool] = Query(
        None,
        description="If true only posted, if false only unposted, if null all.",
    ),
    include_inactive: bool = Query(False),
    date_from: Optional[str] = Query(None, description="YYYY-MM-DD"),
    date_to: Optional[str] = Query(None, description="YYYY-MM-DD"),
    search: Optional[str] = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    service: CooperativeExpenseService = Depends(get_expense_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeExpenseListResponse:
    """
    List expenses using finance/reporting-friendly filters.

    Args:
        program_id: Cooperative program ID.
        category_id: Optional category filter.
        status_filter: Optional expense status filter.
        expense_source: Optional source filter.
        currency_id: Optional currency filter.
        request_id: Optional linked request filter.
        posted_only: Posted/unposted filter.
        include_inactive: Whether to include inactive rows.
        date_from: Optional start date in YYYY-MM-DD format.
        date_to: Optional end date in YYYY-MM-DD format.
        search: Optional search term.
        skip: Pagination offset.
        limit: Pagination limit.
        service: Expense service dependency.
        current_user: Authenticated internal user.

        Returns:
            Expense list response.
    """
    from datetime import date

    parsed_date_from = date.fromisoformat(date_from) if date_from else None
    parsed_date_to = date.fromisoformat(date_to) if date_to else None

    return service.list_expenses(
        program_id=program_id,
        category_id=category_id,
        status=status_filter,
        expense_source=expense_source,
        currency_id=currency_id,
        request_id=request_id,
        posted_only=posted_only,
        include_inactive=include_inactive,
        date_from=parsed_date_from,
        date_to=parsed_date_to,
        search=search,
        skip=skip,
        limit=limit,
    )


@router.get(
    "/cooperative/expenses/summaries",
    response_model=CooperativeExpenseSummaryListResponse,
    summary="List lightweight expense summaries",
)
def list_expense_summaries(
    program_id: int = Query(..., gt=0),
    category_id: Optional[int] = Query(None, gt=0),
    status_filter: Optional[CooperativeExpenseStatus] = Query(None, alias="status"),
    expense_source: Optional[CooperativeExpenseSource] = Query(None),
    currency_id: Optional[int] = Query(None, gt=0),
    request_id: Optional[int] = Query(None, gt=0),
    posted_only: Optional[bool] = Query(None),
    date_from: Optional[str] = Query(None, description="YYYY-MM-DD"),
    date_to: Optional[str] = Query(None, description="YYYY-MM-DD"),
    search: Optional[str] = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    service: CooperativeExpenseService = Depends(get_expense_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeExpenseSummaryListResponse:
    """
    Return lightweight expense summaries for compact finance screens.

    Args:
        program_id: Cooperative program ID.
        category_id: Optional category filter.
        status_filter: Optional status filter.
        expense_source: Optional source filter.
        currency_id: Optional currency filter.
        request_id: Optional request filter.
        posted_only: Posted/unposted filter.
        date_from: Optional start date.
        date_to: Optional end date.
        search: Optional search term.
        skip: Pagination offset.
        limit: Pagination limit.
        service: Expense service dependency.
        current_user: Authenticated internal user.

    Returns:
        Summary list response.
    """
    from datetime import date

    filters = CooperativeExpenseReportFilterIn(
        program_id=program_id,
        category_id=category_id,
        status=status_filter,
        expense_source=expense_source,
        currency_id=currency_id,
        request_id=request_id,
        posted_only=posted_only,
        date_from=date.fromisoformat(date_from) if date_from else None,
        date_to=date.fromisoformat(date_to) if date_to else None,
        search=search,
        skip=skip,
        limit=limit,
    )
    return service.list_expense_summaries(filters)


@router.get(
    "/cooperative/expenses/{expense_id}",
    response_model=CooperativeExpenseRead,
    summary="Get expense by ID",
)
def get_expense(
    expense_id: int,
    service: CooperativeExpenseService = Depends(get_expense_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeExpenseRead:
    """
    Fetch a single expense by ID.

    Args:
        expense_id: Expense primary key.
        service: Expense service dependency.
        current_user: Authenticated internal user.

    Returns:
        Expense read response.
    """
    return service.get_expense(expense_id)


@router.get(
    "/cooperative/expenses/{expense_id}/detail",
    response_model=CooperativeExpenseDetailResponse,
    summary="Get rich expense detail",
)
def get_expense_detail(
    expense_id: int,
    service: CooperativeExpenseService = Depends(get_expense_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeExpenseDetailResponse:
    """
    Fetch rich expense detail including lifecycle/timeline information.

    Args:
        expense_id: Expense primary key.
        service: Expense service dependency.
        current_user: Authenticated internal user.

    Returns:
        Expense detail response.
    """
    return service.get_expense_detail(expense_id)


# ============================================================================
# UPDATE / RECEIPT ATTACHMENT
# ============================================================================


@router.put(
    "/cooperative/expenses/{expense_id}",
    response_model=CooperativeExpenseActionResponse,
    summary="Update expense",
)
def update_expense(
    expense_id: int,
    payload: CooperativeExpenseUpdateIn,
    service: CooperativeExpenseService = Depends(get_expense_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeExpenseActionResponse:
    """
    Update mutable expense fields.

    Args:
        expense_id: Expense primary key.
        payload: Update payload.
        service: Expense service dependency.
        current_user: Authenticated internal user.

    Returns:
        Expense action response.
    """
    acting_user_id = _extract_current_user_id(current_user)
    return service.update_expense(
        expense_id,
        payload,
        acting_user_id=acting_user_id,
    )


@router.post(
    "/cooperative/expenses/{expense_id}/attach-receipt",
    response_model=CooperativeExpenseActionResponse,
    summary="Attach or replace expense receipt",
)
def attach_expense_receipt(
    expense_id: int,
    payload: CooperativeExpenseReceiptAttachIn,
    service: CooperativeExpenseService = Depends(get_expense_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeExpenseActionResponse:
    """
    Attach or replace the receipt reference for an existing expense.

    Use this endpoint when the file is already uploaded/stored elsewhere and
    only the stored reference needs to be persisted.

    Args:
        expense_id: Expense primary key.
        payload: Receipt attachment payload.
        service: Expense service dependency.
        current_user: Authenticated internal user.

    Returns:
        Expense action response.
    """
    acting_user_id = _extract_current_user_id(current_user)
    return service.attach_receipt(
        expense_id,
        payload,
        acting_user_id=acting_user_id,
    )


@router.post(
    "/cooperative/expenses/{expense_id}/attach-receipt-multipart",
    response_model=CooperativeExpenseActionResponse,
    summary="Upload and attach expense receipt via multipart form",
)
def attach_expense_receipt_multipart(
    expense_id: int,
    form_data: CooperativeExpenseReceiptMultipartForm = Depends(
        CooperativeExpenseReceiptMultipartForm.as_form
    ),
    receipt_file: UploadFile = File(..., description="Receipt file."),
    service: CooperativeExpenseService = Depends(get_expense_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeExpenseActionResponse:
    """
    Upload a receipt file to S3 and attach it to an existing expense.

    Expected multipart fields
    -------------------------
    - payload_json: JSON string matching CooperativeExpenseReceiptAttachIn
    - receipt_file: uploaded receipt file

    Upload behavior
    ---------------
    - File is uploaded to S3 in the route layer
    - The stored reference is persisted by the service layer

    Args:
        expense_id: Expense primary key.
        form_data: Multipart form parser helper.
        receipt_file: Uploaded receipt file.
        service: Expense service dependency.
        current_user: Authenticated internal user.

    Returns:
        Expense action response.
    """
    acting_user_id = _extract_current_user_id(current_user)

    # Parse payload for validation symmetry, though the uploaded file reference
    # becomes the final persisted value.
    _ = form_data.parse_payload()

    stored_ref = _upload_expense_receipt_to_s3(
        file=receipt_file,
        expense_id=expense_id,
    )

    payload = CooperativeExpenseReceiptAttachIn(
        receipt_document_url=stored_ref,
    )

    return service.attach_receipt(
        expense_id,
        payload,
        acting_user_id=acting_user_id,
    )


# ============================================================================
# REQUEST / WORKFLOW LINKAGE
# ============================================================================


@router.post(
    "/cooperative/expenses/{expense_id}/sync-from-request",
    response_model=CooperativeExpenseActionResponse,
    summary="Synchronize expense status from linked request",
)
def sync_expense_from_request(
    expense_id: int,
    service: CooperativeExpenseService = Depends(get_expense_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeExpenseActionResponse:
    """
    Synchronize expense lifecycle state from the linked request/workflow.

    Args:
        expense_id: Expense primary key.
        service: Expense service dependency.
        current_user: Authenticated internal user.

    Returns:
        Expense action response.
    """
    acting_user_id = _extract_current_user_id(current_user)
    return service.sync_expense_from_linked_request(
        expense_id,
        acting_user_id=acting_user_id,
    )


# ============================================================================
# APPROVAL / REJECTION / LIFECYCLE TRANSITIONS
# ============================================================================


@router.post(
    "/cooperative/expenses/{expense_id}/approve",
    response_model=CooperativeExpenseActionResponse,
    summary="Approve expense",
)
def approve_expense(
    expense_id: int,
    payload: Optional[CooperativeExpenseApproveIn] = None,
    service: CooperativeExpenseService = Depends(get_expense_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeExpenseActionResponse:
    """
    Approve an expense.

    Approval does not automatically post into wallet. Posting is a separate step.

    Args:
        expense_id: Expense primary key.
        payload: Optional approval payload.
        service: Expense service dependency.
        current_user: Authenticated internal user.

    Returns:
        Expense action response.
    """
    acting_user_id = _extract_current_user_id(current_user)
    return service.approve_expense(
        expense_id,
        payload,
        acting_user_id=acting_user_id,
    )


@router.post(
    "/cooperative/expenses/{expense_id}/reject",
    response_model=CooperativeExpenseActionResponse,
    summary="Reject expense",
)
def reject_expense(
    expense_id: int,
    payload: CooperativeExpenseRejectIn,
    service: CooperativeExpenseService = Depends(get_expense_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeExpenseActionResponse:
    """
    Reject an expense.

    Args:
        expense_id: Expense primary key.
        payload: Rejection payload.
        service: Expense service dependency.
        current_user: Authenticated internal user.

    Returns:
        Expense action response.
    """
    acting_user_id = _extract_current_user_id(current_user)
    return service.reject_expense(
        expense_id,
        payload,
        acting_user_id=acting_user_id,
    )


@router.post(
    "/cooperative/expenses/{expense_id}/transition-status",
    response_model=CooperativeExpenseActionResponse,
    summary="Perform generic expense lifecycle transition",
)
def transition_expense_status(
    expense_id: int,
    payload: CooperativeExpenseStatusTransitionIn,
    service: CooperativeExpenseService = Depends(get_expense_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeExpenseActionResponse:
    """
    Perform a generic lifecycle transition for an expense.

    Intended for admin/internal workflows.

    Args:
        expense_id: Expense primary key.
        payload: Target status transition payload.
        service: Expense service dependency.
        current_user: Authenticated internal user.

    Returns:
        Expense action response.
    """
    acting_user_id = _extract_current_user_id(current_user)
    return service.transition_expense_status(
        expense_id,
        payload,
        acting_user_id=acting_user_id,
    )


# ============================================================================
# POSTING INTO WALLET
# ============================================================================


@router.post(
    "/cooperative/expenses/{expense_id}/post",
    response_model=CooperativeExpenseActionResponse,
    summary="Post approved expense into wallet",
)
def post_expense_to_wallet(
    expense_id: int,
    contributor_id: int = Form(..., gt=0, description="Contributor to debit."),
    note: Optional[str] = Form(
        None,
        description="Optional posting note/reference.",
    ),
    balance_before: Optional[Decimal] = Form(
        None,
        description="Optional balance snapshot before posting.",
    ),
    balance_after: Optional[Decimal] = Form(
        None,
        description="Optional balance snapshot after posting.",
    ),
    service: CooperativeExpenseService = Depends(get_expense_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeExpenseActionResponse:
    """
    Post an approved expense into the wallet.

    Why contributor_id is required
    ------------------------------
    The wallet transaction model requires contributor_id, but the expense model
    does not directly store it, so the caller must provide it.

    Args:
        expense_id: Expense primary key.
        contributor_id: Contributor to debit.
        note: Optional posting note/reference.
        balance_before: Optional balance snapshot before posting.
        balance_after: Optional balance snapshot after posting.
        service: Expense service dependency.
        current_user: Authenticated internal user.

    Returns:
        Expense action response.
    """
    acting_user_id = _extract_current_user_id(current_user)
    payload = CooperativeExpensePostIn(note=note)

    return service.post_expense_to_wallet(
        expense_id,
        payload,
        contributor_id=contributor_id,
        acting_user_id=acting_user_id,
        balance_before=balance_before,
        balance_after=balance_after,
    )


# ============================================================================
# REPORTING
# ============================================================================


@router.post(
    "/cooperative/expenses/report",
    response_model=CooperativeExpenseReportResponse,
    summary="Generate finance expense report",
)
def generate_expense_report(
    filters: CooperativeExpenseReportFilterIn,
    service: CooperativeExpenseService = Depends(get_expense_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeExpenseReportResponse:
    """
    Generate a finance/reporting response for expenses.

    Args:
        filters: Structured report filter schema.
        service: Expense service dependency.
        current_user: Authenticated internal user.

    Returns:
        Finance reporting response.
    """
    return service.get_expense_report(filters)


# ============================================================================
# DEACTIVATE
# ============================================================================


@router.delete(
    "/cooperative/expenses/{expense_id}",
    response_model=CooperativeExpenseActionResponse,
    summary="Deactivate expense",
)
def deactivate_expense(
    expense_id: int,
    service: CooperativeExpenseService = Depends(get_expense_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeExpenseActionResponse:
    """
    Soft delete/deactivate an expense.

    This affects active visibility but preserves historical records.

    Args:
        expense_id: Expense primary key.
        service: Expense service dependency.
        current_user: Authenticated internal user.

    Returns:
        Expense action response.
    """
    acting_user_id = _extract_current_user_id(current_user)
    return service.deactivate_expense(
        expense_id,
        acting_user_id=acting_user_id,
    )

