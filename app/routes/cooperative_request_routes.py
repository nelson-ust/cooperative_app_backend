# #routes/cooperative_request_routes.py
# from __future__ import annotations

# """
# routes/cooperative_request_routes.py

# API routes for the Cooperative Request / Workflow Module.

# Purpose
# -------
# This module exposes all HTTP endpoints required for the generic cooperative
# request and approval workflow engine.

# Covered capabilities
# --------------------
# - generic request creation
# - workflow initialization
# - approval flow lookup by request type or custom flow
# - current step handling
# - assignee resolution
# - submit / approve / reject / return / comment / assign actions
# - request documents upload / attachment
# - action logging
# - workflow progress endpoints

# Architecture
# ------------
# - Route layer:
#   - parses transport payloads
#   - resolves authenticated actor
#   - handles multipart/file upload transport concerns
#   - delegates business logic to the service layer
# - Service layer:
#   - owns workflow orchestration and state transitions
# - Repository layer:
#   - owns persistence

# Important note
# --------------
# This route module supports both:
# - normal authenticated internal user principals
# - cooperative/self-service contributor principals when available

# The actor extraction helpers below attempt to support multiple principal shapes.
# """

# import os
# import uuid
# from typing import Any, Optional, Tuple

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
# from sqlalchemy.orm import Session

# from app.auth.dependencies import get_current_user #get_current_user_optional
# from app.db.database import get_db
# from app.repositories.cooperative_request_repository import CooperativeRequestRepository
# from app.schemas.cooperative_request_schemas import (
#     CooperativeRequestActionLogListResponse,
#     CooperativeRequestActionResponse,
#     CooperativeRequestApproveIn,
#     CooperativeRequestApprovalFlowLookupIn,
#     CooperativeRequestApprovalFlowLookupResponse,
#     CooperativeRequestAssignIn,
#     CooperativeRequestCommentIn,
#     CooperativeRequestCreateIn,
#     CooperativeRequestCreateResponse,
#     CooperativeRequestCurrentStepResponse,
#     CooperativeRequestDetailResponse,
#     CooperativeRequestDocumentAttachIn,
#     CooperativeRequestDocumentAttachResponse,
#     CooperativeRequestDocumentCreateIn,
#     CooperativeRequestDocumentListResponse,
#     CooperativeRequestDocumentMultipartForm,
#     CooperativeRequestListFilterIn,
#     CooperativeRequestListResponse,
#     CooperativeRequestRejectIn,
#     CooperativeRequestReturnIn,
#     CooperativeRequestSubmitIn,
#     CooperativeRequestWorkflowInitializeIn,
#     CooperativeRequestWorkflowInitializeResponse,
#     CooperativeStepAssigneeResolutionResponse,
#     CooperativeWorkflowProgressResponse,
# )
# from app.services.cooperative_request_service import CooperativeRequestService
# from app.utils.s3_utils import upload_file_to_s3

# router = APIRouter(
#     # prefix="/cooperative/requests",
#     # tags=["Cooperative Requests / Workflow"],
# )


# # ============================================================================
# # DEPENDENCY HELPERS
# # ============================================================================


# def get_request_service(
#     db: Session = Depends(get_db),
# ) -> CooperativeRequestService:
#     """
#     Provide a fully initialized request service.

#     Args:
#         db: Active SQLAlchemy session.

#     Returns:
#         CooperativeRequestService instance.
#     """
#     repository = CooperativeRequestRepository(db)
#     return CooperativeRequestService(repository)


# def _extract_actor_ids(current_principal: Any) -> Tuple[Optional[int], Optional[int]]:
#     """
#     Resolve acting user ID and/or contributor ID from an authenticated principal.

#     Supported principal shapes
#     --------------------------
#     1. ORM/Pydantic user object:
#        - principal.id
#        - principal.contributor_profile.id (optional)

#     2. dict-like JWT/session principal:
#        - {"id": 5}
#        - {"user_id": 5}
#        - {"contributor_id": 12}
#        - {"typ": "coop_session", "contributor_id": 12, ...}

#     3. object with:
#        - principal.id
#        - principal.user_id
#        - principal.contributor_id
#        - principal.contributor_profile.id

#     Resolution rule
#     ---------------
#     - Prefer explicit contributor_id for contributor-based principals
#     - Prefer user_id/id for internal authenticated user principals
#     - Never return both unless the principal truly exposes both; however,
#       workflow service expects only one actor per action. The route handlers
#       below choose the most specific available actor based on route intent.

#     Args:
#         current_principal: Authenticated principal.

#     Returns:
#         Tuple of (user_id, contributor_id).
#     """
#     if current_principal is None:
#         return None, None

#     user_id: Optional[int] = None
#     contributor_id: Optional[int] = None

#     if isinstance(current_principal, dict):
#         raw_user_id = current_principal.get("user_id", current_principal.get("id"))
#         raw_contributor_id = current_principal.get("contributor_id")

#         if raw_user_id is not None:
#             try:
#                 user_id = int(raw_user_id)
#             except (TypeError, ValueError):
#                 user_id = None

#         if raw_contributor_id is not None:
#             try:
#                 contributor_id = int(raw_contributor_id)
#             except (TypeError, ValueError):
#                 contributor_id = None

#         return user_id, contributor_id

#     raw_user_id = getattr(current_principal, "user_id", None)
#     if raw_user_id is None:
#         raw_user_id = getattr(current_principal, "id", None)

#     raw_contributor_id = getattr(current_principal, "contributor_id", None)

#     if raw_contributor_id is None:
#         contributor_profile = getattr(current_principal, "contributor_profile", None)
#         raw_contributor_id = getattr(contributor_profile, "id", None)

#     if raw_user_id is not None:
#         try:
#             user_id = int(raw_user_id)
#         except (TypeError, ValueError):
#             user_id = None

#     if raw_contributor_id is not None:
#         try:
#             contributor_id = int(raw_contributor_id)
#         except (TypeError, ValueError):
#             contributor_id = None

#     return user_id, contributor_id


# def _require_authenticated_user_id(current_principal: Any) -> int:
#     """
#     Require an internal authenticated user ID.

#     Args:
#         current_principal: Authenticated principal.

#     Returns:
#         User ID.

#     Raises:
#         HTTPException: If user ID cannot be resolved.
#     """
#     user_id, _ = _extract_actor_ids(current_principal)
#     if user_id is None:
#         raise HTTPException(
#             status_code=status.HTTP_401_UNAUTHORIZED,
#             detail="Authenticated internal user is required for this operation.",
#         )
#     return user_id


# def _resolve_single_actor(current_principal: Any) -> Tuple[Optional[int], Optional[int]]:
#     """
#     Resolve exactly one actor for workflow actions.

#     Preference
#     ----------
#     - If contributor_id exists and user_id does not, use contributor actor.
#     - Otherwise use user actor.

#     Args:
#         current_principal: Authenticated principal.

#     Returns:
#         Tuple of (acted_by_user_id, acted_by_contributor_id).

#     Raises:
#         HTTPException: If neither actor can be resolved.
#     """
#     user_id, contributor_id = _extract_actor_ids(current_principal)

#     if contributor_id is not None and user_id is None:
#         return None, contributor_id

#     if user_id is not None:
#         return user_id, None

#     if contributor_id is not None:
#         return None, contributor_id

#     raise HTTPException(
#         status_code=status.HTTP_401_UNAUTHORIZED,
#         detail="Unable to resolve an authenticated actor for this operation.",
#     )


# # ============================================================================
# # S3 DOCUMENT UPLOAD HELPER
# # ============================================================================


# def _upload_request_document_to_s3(
#     *,
#     file: UploadFile,
#     request_id: int,
# ) -> str:
#     """
#     Upload a request document file to S3 and return the stored reference.

#     This helper is intentionally transport-level because the route handles
#     multipart file upload concerns before delegating metadata persistence to
#     the service layer.

#     Expected environment
#     --------------------
#     - S3_BUCKET_NAME or AWS_S3_BUCKET_NAME

#     Args:
#         file: Uploaded file.
#         request_id: Request primary key.

#     Returns:
#         S3 object key or URL returned by the S3 helper.

#     Raises:
#         HTTPException: If upload fails or bucket config is missing.
#     """
#     if file is None:
#         raise HTTPException(status_code=400, detail="Document file is required.")

#     bucket_name = os.getenv("S3_BUCKET_NAME") or os.getenv("AWS_S3_BUCKET_NAME")
#     if not bucket_name:
#         raise HTTPException(
#             status_code=500,
#             detail="S3 bucket is not configured.",
#         )

#     safe_filename = (file.filename or "document.bin").strip().replace(" ", "_")
#     object_name = (
#         f"cooperative/requests/{request_id}/documents/"
#         f"{uuid.uuid4().hex}_{safe_filename}"
#     )

#     try:
#         uploaded_ref = upload_file_to_s3(file.file, bucket_name, object_name)
#         return uploaded_ref
#     except HTTPException:
#         raise
#     except Exception as exc:
#         raise HTTPException(
#             status_code=500,
#             detail=f"Failed to upload request document: {exc}",
#         ) from exc


# # ============================================================================
# # REQUEST CREATE / LIST / DETAIL
# # ============================================================================


# @router.post(
#     "/cooperative/requests/",
#     response_model=CooperativeRequestCreateResponse,
#     status_code=status.HTTP_201_CREATED,
#     summary="Create generic cooperative request",
# )
# def create_request(
#     payload: CooperativeRequestCreateIn,
#     service: CooperativeRequestService = Depends(get_request_service),
#     current_user: Any = Depends(get_current_user),
# ) -> CooperativeRequestCreateResponse:
#     """
#     Create a generic cooperative request.

#     Supports:
#     - request creation in DRAFT
#     - optional workflow initialization
#     - optional auto-submit

#     Args:
#         payload: Request creation payload.
#         service: Request service dependency.
#         current_user: Authenticated internal user.

#     Returns:
#         Created request response.
#     """
#     acting_user_id = _require_authenticated_user_id(current_user)
#     return service.create_request(payload, acting_user_id=acting_user_id)


# @router.get(
#     "/cooperative/requests/",
#     response_model=CooperativeRequestListResponse,
#     summary="List cooperative requests",
# )
# def list_requests(
#     program_id: Optional[int] = Query(None, gt=0),
#     request_type: Optional[str] = Query(None),
#     status_filter: Optional[str] = Query(None, alias="status"),
#     contributor_id: Optional[int] = Query(None, gt=0),
#     owner_user_id: Optional[int] = Query(None, gt=0),
#     submitted_by_user_id: Optional[int] = Query(None, gt=0),
#     request_no: Optional[str] = Query(None),
#     search: Optional[str] = Query(None),
#     skip: int = Query(0, ge=0),
#     limit: int = Query(100, ge=1, le=500),
#     service: CooperativeRequestService = Depends(get_request_service),
#     current_user: Any = Depends(get_current_user),
# ) -> CooperativeRequestListResponse:
#     """
#     List cooperative requests with optional filters.

#     Args:
#         program_id: Optional program filter.
#         request_type: Optional request type enum value.
#         status_filter: Optional request status enum value.
#         contributor_id: Optional contributor filter.
#         owner_user_id: Optional owner filter.
#         submitted_by_user_id: Optional submitter filter.
#         request_no: Optional exact request number.
#         search: Optional search string.
#         skip: Pagination offset.
#         limit: Pagination limit.
#         service: Request service dependency.
#         current_user: Authenticated user.

#     Returns:
#         Paginated request list response.
#     """
#     from app.models.all_models import CooperativeRequestStatus, CooperativeRequestType

#     parsed_request_type = (
#         CooperativeRequestType(request_type) if request_type is not None else None
#     )
#     parsed_status = (
#         CooperativeRequestStatus(status_filter) if status_filter is not None else None
#     )

#     payload = CooperativeRequestListFilterIn(
#         program_id=program_id,
#         request_type=parsed_request_type,
#         status=parsed_status,
#         contributor_id=contributor_id,
#         owner_user_id=owner_user_id,
#         submitted_by_user_id=submitted_by_user_id,
#         request_no=request_no,
#         search=search,
#         skip=skip,
#         limit=limit,
#     )
#     return service.list_requests(payload)


# @router.get(
#     "/cooperative/requests/{request_id}",
#     response_model=CooperativeRequestDetailResponse,
#     summary="Get cooperative request detail",
# )
# def get_request_detail(
#     request_id: int,
#     service: CooperativeRequestService = Depends(get_request_service),
#     current_user: Any = Depends(get_current_user),
# ) -> CooperativeRequestDetailResponse:
#     """
#     Get a rich request detail view.

#     Includes:
#     - request
#     - workflow
#     - current step
#     - resolved assignees
#     - attached documents
#     - action logs

#     Args:
#         request_id: Request primary key.
#         service: Request service dependency.
#         current_user: Optional authenticated actor.

#     Returns:
#         Request detail response.
#     """
#     return service.get_request_detail(request_id)


# # ============================================================================
# # FLOW LOOKUP / WORKFLOW INITIALIZATION
# # ============================================================================


# @router.post(
#     "/cooperative/requests/flows/lookup",
#     response_model=CooperativeRequestApprovalFlowLookupResponse,
#     summary="Lookup approval flow by request type or custom flow ID",
# )
# def lookup_flow(
#     payload: CooperativeRequestApprovalFlowLookupIn,
#     service: CooperativeRequestService = Depends(get_request_service),
#     current_user: Any = Depends(get_current_user),
# ) -> CooperativeRequestApprovalFlowLookupResponse:
#     """
#     Resolve an approval flow.

#     Supported modes
#     ---------------
#     - explicit flow lookup by flow_id
#     - default flow lookup by request_type

#     Args:
#         payload: Flow lookup payload.
#         service: Request service dependency.
#         current_user: Authenticated internal user.

#     Returns:
#         Flow lookup response.
#     """
#     return service.lookup_flow(payload)


# @router.post(
#     "/cooperative/requests/workflow/initialize",
#     response_model=CooperativeRequestWorkflowInitializeResponse,
#     summary="Initialize workflow for an existing request",
# )
# def initialize_workflow(
#     payload: CooperativeRequestWorkflowInitializeIn,
#     service: CooperativeRequestService = Depends(get_request_service),
#     current_user: Any = Depends(get_current_user),
# ) -> CooperativeRequestWorkflowInitializeResponse:
#     """
#     Initialize workflow for an existing request.

#     Args:
#         payload: Workflow initialization payload.
#         service: Request service dependency.
#         current_user: Authenticated internal user.

#     Returns:
#         Workflow initialization response.
#     """
#     acting_user_id = _require_authenticated_user_id(current_user)
#     return service.initialize_workflow(payload, acting_user_id=acting_user_id)


# @router.get(
#     "/cooperative/requests/{request_id}/current-step",
#     response_model=CooperativeRequestCurrentStepResponse,
#     summary="Get current workflow step for a request",
# )
# def get_current_step(
#     request_id: int,
#     service: CooperativeRequestService = Depends(get_request_service),
#     current_user: Any = Depends(get_current_user),
# ) -> CooperativeRequestCurrentStepResponse:
#     """
#     Get the current step for a request workflow.

#     Args:
#         request_id: Request primary key.
#         service: Request service dependency.
#         current_user: Optional authenticated actor.

#     Returns:
#         Current step response.
#     """
#     return service.get_current_step(request_id)


# @router.get(
#     "/cooperative/requests/steps/{step_id}/resolved-assignees",
#     response_model=CooperativeStepAssigneeResolutionResponse,
#     summary="Resolve assignees for a workflow step",
# )
# def resolve_step_assignees(
#     step_id: int,
#     service: CooperativeRequestService = Depends(get_request_service),
#     current_user: Any = Depends(get_current_user),
# ) -> CooperativeStepAssigneeResolutionResponse:
#     """
#     Resolve assignees for an approval step.

#     Args:
#         step_id: Approval step primary key.
#         service: Request service dependency.
#         current_user: Optional authenticated actor.

#     Returns:
#         Assignee resolution response.
#     """
#     return service.resolve_step_assignees(step_id)


# # ============================================================================
# # WORKFLOW ACTIONS
# # ============================================================================


# @router.post(
#     "/cooperative/requests/{request_id}/submit",
#     response_model=CooperativeRequestActionResponse,
#     summary="Submit request into workflow",
# )
# def submit_request(
#     request_id: int,
#     payload: Optional[CooperativeRequestSubmitIn] = None,
#     service: CooperativeRequestService = Depends(get_request_service),
#     current_principal: Any = Depends(get_current_user),
# ) -> CooperativeRequestActionResponse:
#     """
#     Submit a request into workflow review.

#     Args:
#         request_id: Request primary key.
#         payload: Optional submit payload.
#         service: Request service dependency.
#         current_principal: Authenticated actor.

#     Returns:
#         Request action response.
#     """
#     acted_by_user_id, acted_by_contributor_id = _resolve_single_actor(current_principal)
#     return service.submit_request(
#         request_id,
#         payload,
#         acted_by_user_id=acted_by_user_id,
#         acted_by_contributor_id=acted_by_contributor_id,
#     )


# @router.post(
#     "/cooperative/requests/{request_id}/approve",
#     response_model=CooperativeRequestActionResponse,
#     summary="Approve current workflow step",
# )
# def approve_request(
#     request_id: int,
#     payload: Optional[CooperativeRequestApproveIn] = None,
#     service: CooperativeRequestService = Depends(get_request_service),
#     current_principal: Any = Depends(get_current_user),
# ) -> CooperativeRequestActionResponse:
#     """
#     Approve the current workflow step for a request.

#     Args:
#         request_id: Request primary key.
#         payload: Optional approve payload.
#         service: Request service dependency.
#         current_principal: Authenticated actor.

#     Returns:
#         Request action response.
#     """
#     acted_by_user_id, acted_by_contributor_id = _resolve_single_actor(current_principal)
#     return service.approve_request(
#         request_id,
#         payload,
#         acted_by_user_id=acted_by_user_id,
#         acted_by_contributor_id=acted_by_contributor_id,
#     )


# @router.post(
#     "/cooperative/requests/{request_id}/reject",
#     response_model=CooperativeRequestActionResponse,
#     summary="Reject request",
# )
# def reject_request(
#     request_id: int,
#     payload: CooperativeRequestRejectIn,
#     service: CooperativeRequestService = Depends(get_request_service),
#     current_principal: Any = Depends(get_current_user),
# ) -> CooperativeRequestActionResponse:
#     """
#     Reject a request.

#     Args:
#         request_id: Request primary key.
#         payload: Reject payload.
#         service: Request service dependency.
#         current_principal: Authenticated actor.

#     Returns:
#         Request action response.
#     """
#     acted_by_user_id, acted_by_contributor_id = _resolve_single_actor(current_principal)
#     return service.reject_request(
#         request_id,
#         payload,
#         acted_by_user_id=acted_by_user_id,
#         acted_by_contributor_id=acted_by_contributor_id,
#     )


# @router.post(
#     "/cooperative/requests/{request_id}/return",
#     response_model=CooperativeRequestActionResponse,
#     summary="Return request for correction",
# )
# def return_request(
#     request_id: int,
#     payload: CooperativeRequestReturnIn,
#     service: CooperativeRequestService = Depends(get_request_service),
#     current_principal: Any = Depends(get_current_user),
# ) -> CooperativeRequestActionResponse:
#     """
#     Return a request for correction.

#     Args:
#         request_id: Request primary key.
#         payload: Return payload.
#         service: Request service dependency.
#         current_principal: Authenticated actor.

#     Returns:
#         Request action response.
#     """
#     acted_by_user_id, acted_by_contributor_id = _resolve_single_actor(current_principal)
#     return service.return_request(
#         request_id,
#         payload,
#         acted_by_user_id=acted_by_user_id,
#         acted_by_contributor_id=acted_by_contributor_id,
#     )


# @router.post(
#     "/cooperative/requests/{request_id}/comment",
#     response_model=CooperativeRequestActionResponse,
#     summary="Add workflow comment",
# )
# def comment_on_request(
#     request_id: int,
#     payload: CooperativeRequestCommentIn,
#     service: CooperativeRequestService = Depends(get_request_service),
#     current_principal: Any = Depends(get_current_user),
# ) -> CooperativeRequestActionResponse:
#     """
#     Add a comment to a request/workflow.

#     Args:
#         request_id: Request primary key.
#         payload: Comment payload.
#         service: Request service dependency.
#         current_principal: Authenticated actor.

#     Returns:
#         Request action response.
#     """
#     acted_by_user_id, acted_by_contributor_id = _resolve_single_actor(current_principal)
#     return service.comment_on_request(
#         request_id,
#         payload,
#         acted_by_user_id=acted_by_user_id,
#         acted_by_contributor_id=acted_by_contributor_id,
#     )


# @router.post(
#     "/cooperative/requests/{request_id}/assign",
#     response_model=CooperativeRequestActionResponse,
#     summary="Assign or reassign step assignees",
# )
# def assign_request_step(
#     request_id: int,
#     payload: CooperativeRequestAssignIn,
#     service: CooperativeRequestService = Depends(get_request_service),
#     current_principal: Any = Depends(get_current_user),
# ) -> CooperativeRequestActionResponse:
#     """
#     Assign or reassign assignees for the current or specified step.

#     Args:
#         request_id: Request primary key.
#         payload: Assignment payload.
#         service: Request service dependency.
#         current_principal: Authenticated actor.

#     Returns:
#         Request action response.
#     """
#     acted_by_user_id, acted_by_contributor_id = _resolve_single_actor(current_principal)
#     return service.assign_request_step(
#         request_id,
#         payload,
#         acted_by_user_id=acted_by_user_id,
#         acted_by_contributor_id=acted_by_contributor_id,
#     )


# # ============================================================================
# # DOCUMENT ATTACHMENT / UPLOAD
# # ============================================================================


# @router.post(
#     "/cooperative/requests/documents",
#     response_model=CooperativeRequestDocumentAttachResponse,
#     status_code=status.HTTP_201_CREATED,
#     summary="Attach request document metadata",
# )
# def attach_request_document(
#     payload: CooperativeRequestDocumentCreateIn,
#     service: CooperativeRequestService = Depends(get_request_service),
#     current_user: Any = Depends(get_current_user),
# ) -> CooperativeRequestDocumentAttachResponse:
#     """
#     Persist a request document attachment row when file storage is already done.

#     Args:
#         payload: Request document create payload.
#         service: Request service dependency.
#         current_user: Authenticated internal user.

#     Returns:
#         Document attachment response.
#     """
#     uploaded_by_user_id = _require_authenticated_user_id(current_user)
#     return service.attach_request_document(
#         payload,
#         uploaded_by_user_id=uploaded_by_user_id,
#     )


# @router.post(
#     "/cooperative/requests/documents/multipart",
#     response_model=CooperativeRequestDocumentAttachResponse,
#     status_code=status.HTTP_201_CREATED,
#     summary="Upload and attach request document via multipart form",
# )
# def attach_request_document_multipart(
#     form_data: CooperativeRequestDocumentMultipartForm = Depends(
#         CooperativeRequestDocumentMultipartForm.as_form
#     ),
#     file: UploadFile = File(..., description="Request document file."),
#     service: CooperativeRequestService = Depends(get_request_service),
#     current_user: Any = Depends(get_current_user),
# ) -> CooperativeRequestDocumentAttachResponse:
#     """
#     Upload a request document file and persist its attachment row.

#     Expected multipart fields
#     -------------------------
#     - payload_json: JSON matching CooperativeRequestDocumentAttachIn
#     - file: uploaded document

#     Upload behavior
#     ---------------
#     - File is uploaded to S3 in this route layer
#     - Resulting stored reference is passed to the service layer for persistence

#     Args:
#         form_data: Multipart form helper.
#         file: Uploaded file.
#         service: Request service dependency.
#         current_user: Authenticated internal user.

#     Returns:
#         Document attachment response.
#     """
#     uploaded_by_user_id = _require_authenticated_user_id(current_user)
#     attach_payload: CooperativeRequestDocumentAttachIn = form_data.parse_payload()

#     stored_ref = _upload_request_document_to_s3(
#         file=file,
#         request_id=attach_payload.request_id,
#     )

#     create_payload = CooperativeRequestDocumentCreateIn(
#         request_id=attach_payload.request_id,
#         document_type=attach_payload.document_type,
#         file_name=attach_payload.file_name or file.filename,
#         file_url=stored_ref,
#         mime_type=attach_payload.mime_type or file.content_type,
#     )

#     return service.attach_request_document(
#         create_payload,
#         uploaded_by_user_id=uploaded_by_user_id,
#     )


# @router.get(
#     "/cooperative/requests/{request_id}/documents",
#     response_model=CooperativeRequestDocumentListResponse,
#     summary="List request documents",
# )
# def list_request_documents(
#     request_id: int,
#     skip: int = Query(0, ge=0),
#     limit: int = Query(200, ge=1, le=1000),
#     service: CooperativeRequestService = Depends(get_request_service),
#     current_user: Any = Depends(get_current_user),
# ) -> CooperativeRequestDocumentListResponse:
#     """
#     List documents attached to a request.

#     Args:
#         request_id: Request primary key.
#         skip: Pagination offset.
#         limit: Pagination limit.
#         service: Request service dependency.
#         current_user: Optional authenticated actor.

#     Returns:
#         Request document list response.
#     """
#     return service.list_request_documents(
#         request_id=request_id,
#         skip=skip,
#         limit=limit,
#     )


# # ============================================================================
# # ACTION LOGS / PROGRESS
# # ============================================================================


# @router.get(
#     "/cooperative/requests/{request_id}/action-logs",
#     response_model=CooperativeRequestActionLogListResponse,
#     summary="List request action logs",
# )
# def list_request_action_logs(
#     request_id: int,
#     skip: int = Query(0, ge=0),
#     limit: int = Query(200, ge=1, le=1000),
#     service: CooperativeRequestService = Depends(get_request_service),
#     current_user: Any = Depends(get_current_user),
# ) -> CooperativeRequestActionLogListResponse:
#     """
#     List workflow action logs for a request.

#     Args:
#         request_id: Request primary key.
#         skip: Pagination offset.
#         limit: Pagination limit.
#         service: Request service dependency.
#         current_user: Optional authenticated actor.

#     Returns:
#         Action log list response.
#     """
#     return service.list_request_action_logs(
#         request_id=request_id,
#         skip=skip,
#         limit=limit,
#     )


# @router.get(
#     "/cooperative/requests/{request_id}/progress",
#     response_model=CooperativeWorkflowProgressResponse,
#     summary="Get workflow progress for a request",
# )
# def get_workflow_progress(
#     request_id: int,
#     service: CooperativeRequestService = Depends(get_request_service),
#     current_user: Any = Depends(get_current_user),
# ) -> CooperativeWorkflowProgressResponse:
#     """
#     Get workflow progress for a request.

#     Includes:
#     - flow steps
#     - current step
#     - completion flags
#     - resolved assignees
#     - approximate completion percentage

#     Args:
#         request_id: Request primary key.
#         service: Request service dependency.
#         current_user: Optional authenticated actor.

#     Returns:
#         Workflow progress response.
#     """
#     return service.get_workflow_progress(request_id)






from __future__ import annotations

"""
routes/cooperative_request_routes.py

API routes for the generic Cooperative Request and Approval Workflow module.

Purpose
-------
This router exposes the HTTP interface for the shared cooperative approval
engine built around the generic request/workflow subsystem.

Supported generic operations
----------------------------
These endpoints are intentionally request-centric rather than domain-centric,
and they work across multiple `CooperativeRequestType` values such as:

- LOAN
- WITHDRAWAL
- EXPENSE
- CONTRIBUTION_ADJUSTMENT

Main capabilities exposed here
------------------------------
1. Retrieve a single request with workflow details.
2. List/filter requests.
3. Fetch focused approval details.
4. Resolve eligible actors for the current step.
5. Submit a request into workflow.
6. Approve / reject / return / comment on the current step.
7. Forward / reassign a request to another eligible actor.
8. Attach request documents.
9. Retrieve dashboard/aggregation summaries.

Architectural boundary
----------------------
The routes are intentionally thin.

They are responsible for:
- receiving validated request payloads
- resolving dependencies such as DB session and authenticated user
- delegating business operations to the service layer
- returning structured responses

They are NOT responsible for:
- workflow progression logic
- persistence rules
- domain synchronization
- assignee resolution logic
- aggregation query logic

Those responsibilities belong to:
- the service layer
- the repository layer
- the shared cooperative workflow utility

Authorization model
-------------------
All endpoints require an authenticated active user.

Some endpoints additionally apply coarse-grained role checks via
`require_any_role(...)` because they represent approval/governance actions,
such as:
- approve
- reject
- return
- forward
- aggregation dashboards

Important note
--------------
Step-level approval eligibility is still enforced deeper in the system by the
repository/workflow utility, because request actors depend on:
- current step
- step assignees
- resolved role-based candidates
- request state
"""

from typing import Optional

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_active_user, require_any_role
from app.db.database import get_db
from app.models.all_models import (
    CooperativeApprovalWorkflowStatus,
    CooperativeRequestStatus,
    CooperativeRequestType,
    User,
)
from app.repositories.cooperative_request_repository import CooperativeRequestRepository
from app.schemas.cooperative_request_schemas import (
    CooperativeDashboardStatusCountsOut,
    CooperativeEligibleActorsResponse,
    CooperativeOwnedRequestsAggregationOut,
    CooperativePendingRequestsAggregationOut,
    CooperativeRequestActionResponse,
    CooperativeRequestApprovalDetailsOut,
    CooperativeRequestApproveIn,
    CooperativeRequestAttachDocumentIn,
    CooperativeRequestCancelIn,
    CooperativeRequestCommentIn,
    CooperativeRequestForwardIn,
    CooperativeRequestListItemOut,
    CooperativeRequestOut,
    CooperativeRequestRejectIn,
    CooperativeRequestReturnIn,
    CooperativeRequestSubmitIn,
    CooperativeCompletedRequestsAggregationOut,
)
from app.services.cooperative_request_service import CooperativeRequestService

# -----------------------------------------------------------------------------
# Router declaration
# -----------------------------------------------------------------------------
# All endpoints in this module live under the same prefix and share a common tag
# for documentation grouping in OpenAPI / Swagger.
router = APIRouter(
    # prefix="/cooperative-requests",
    # tags=["Cooperative: Requests"],
)


def get_cooperative_request_service(
    db: Session = Depends(get_db),
) -> CooperativeRequestService:
    """
    Dependency factory for the generic cooperative request service.

    Why this helper exists
    ----------------------
    FastAPI dependency injection is used here to:
    - obtain the request-scoped database session
    - construct the repository
    - wrap it with the service layer
    - keep route handlers short and readable

    Parameters
    ----------
    db:
        SQLAlchemy session provided by `get_db`.

    Returns
    -------
    CooperativeRequestService
        Service instance for request/workflow operations.
    """
    return CooperativeRequestService(CooperativeRequestRepository(db))


# ============================================================================
# Retrieval / listing endpoints
# ============================================================================

@router.get("/cooperative-requests/", response_model=list[CooperativeRequestListItemOut])
def list_cooperative_requests(
    program_id: Optional[int] = Query(default=None, gt=0),
    request_type: Optional[CooperativeRequestType] = Query(default=None),
    request_status: Optional[CooperativeRequestStatus] = Query(default=None),
    workflow_status: Optional[CooperativeApprovalWorkflowStatus] = Query(default=None),
    owner_user_id: Optional[int] = Query(default=None, gt=0),
    contributor_id: Optional[int] = Query(default=None, gt=0),
    submitted_by_user_id: Optional[int] = Query(default=None, gt=0),
    search: Optional[str] = Query(default=None),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    service: CooperativeRequestService = Depends(get_cooperative_request_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    List cooperative requests with optional filters.

    Supported filters
    -----------------
    - `program_id`
    - `request_type`
    - `request_status`
    - `workflow_status`
    - `owner_user_id`
    - `contributor_id`
    - `submitted_by_user_id`
    - `search`

    Pagination
    ----------
    Uses offset/limit style pagination through:
    - `skip`
    - `limit`

    Authentication
    --------------
    The caller must be authenticated. More granular visibility policies can be
    added later in the service or repository layer without changing the route
    contract.

    Returns
    -------
    list[CooperativeRequestListItemOut]
        Filtered request list suitable for inboxes and dashboards.
    """
    _ = current_user  # Enforces authentication even if not otherwise used here.

    return service.list_requests(
        program_id=program_id,
        request_type=request_type,
        request_status=request_status,
        workflow_status=workflow_status,
        owner_user_id=owner_user_id,
        contributor_id=contributor_id,
        submitted_by_user_id=submitted_by_user_id,
        search=search,
        skip=skip,
        limit=limit,
    )


@router.get("/cooperative-requests/{request_id}", response_model=CooperativeRequestOut)
def get_cooperative_request(
    request_id: int,
    service: CooperativeRequestService = Depends(get_cooperative_request_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Retrieve a single cooperative request with rich workflow details.

    Response content typically includes
    -----------------------------------
    - core request fields
    - requester summary
    - linked domain reference
    - request-type-specific details
    - workflow metadata
    - current step
    - next step
    - action history
    - documents
    - progress metrics

    Returns
    -------
    CooperativeRequestOut
        Rich request detail payload.
    """
    _ = current_user
    return service.get_request(request_id)


@router.get(
    "/cooperative-requests/{request_id}/approval-details",
    response_model=CooperativeRequestApprovalDetailsOut,
)
def get_cooperative_request_approval_details(
    request_id: int,
    service: CooperativeRequestService = Depends(get_cooperative_request_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Retrieve focused approval details for a cooperative request.

    Why this endpoint exists
    ------------------------
    Some UI screens need only workflow-centric information instead of the full
    request detail payload. This endpoint provides a narrower response focused
    on:
    - approval history
    - current step
    - next step
    - progress metrics
    - request/workflow statuses

    Returns
    -------
    CooperativeRequestApprovalDetailsOut
        Approval detail payload.
    """
    _ = current_user
    return service.get_approval_details(request_id)


@router.get(
    "/cooperative-requests/{request_id}/eligible-actors",
    response_model=CooperativeEligibleActorsResponse,
)
def get_current_step_eligible_actors(
    request_id: int,
    service: CooperativeRequestService = Depends(get_cooperative_request_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Resolve the currently eligible actors for the active workflow step.

    Use cases
    ---------
    - forwarding/reassignment dialogs
    - approval candidate previews
    - workflow diagnostics
    - current-step assignee display

    Returns
    -------
    CooperativeEligibleActorsResponse
        Current step metadata and eligible actor list.
    """
    _ = current_user
    return service.get_eligible_actors_for_current_step(request_id)


# ============================================================================
# Generic workflow action endpoints
# ============================================================================

@router.post(
    "/cooperative-requests/{request_id}/submit",
    response_model=CooperativeRequestActionResponse,
    status_code=status.HTTP_200_OK,
)
def submit_cooperative_request(
    request_id: int,
    payload: CooperativeRequestSubmitIn,
    service: CooperativeRequestService = Depends(get_cooperative_request_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Submit a cooperative request into the generic workflow engine.

    Typical behavior downstream
    ---------------------------
    The service/repository layer handles:
    - validating request readiness
    - resolving the target flow (default or explicit)
    - creating/updating the workflow instance
    - logging the submit action
    - synchronizing request/workflow statuses

    Returns
    -------
    CooperativeRequestActionResponse
        Action result payload with updated statuses.
    """
    return service.submit_request(
        request_id=request_id,
        current_user=current_user,
        note=payload.note,
        flow_id=payload.flow_id,
    )


@router.post(
    "/cooperative-requests/{request_id}/approve",
    response_model=CooperativeRequestActionResponse,
    dependencies=[
        Depends(
            require_any_role(
                [
                    "FINANCIAL_SECRETARY",
                    "TREASURER",
                    "PRESIDENT",
                    "FINANCE_OFFICER",
                    "AUDITOR",
                    "LOAN_COMMITTEE_MEMBER",
                    "LOAN_COMMITTEE_CHAIR",
                ]
            )
        )
    ],
)
def approve_cooperative_request(
    request_id: int,
    payload: CooperativeRequestApproveIn,
    service: CooperativeRequestService = Depends(get_cooperative_request_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Approve the current workflow step for a cooperative request.

    Authorization note
    ------------------
    A coarse-grained role gate is applied here for governance, but true
    step-level eligibility is still validated deeper in the repository/workflow
    utility.

    Returns
    -------
    CooperativeRequestActionResponse
        Action result payload with updated statuses.
    """
    return service.approve_request(
        request_id=request_id,
        current_user=current_user,
        note=payload.note,
        action_params=payload.action_params,
    )


@router.post(
    "/cooperative-requests/{request_id}/reject",
    response_model=CooperativeRequestActionResponse,
    dependencies=[
        Depends(
            require_any_role(
                [
                    "FINANCIAL_SECRETARY",
                    "TREASURER",
                    "PRESIDENT",
                    "FINANCE_OFFICER",
                    "AUDITOR",
                    "LOAN_COMMITTEE_MEMBER",
                    "LOAN_COMMITTEE_CHAIR",
                ]
            )
        )
    ],
)
def reject_cooperative_request(
    request_id: int,
    payload: CooperativeRequestRejectIn,
    service: CooperativeRequestService = Depends(get_cooperative_request_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Reject the current workflow step for a cooperative request.

    Rejection note
    --------------
    A rejection note is required for traceability and auditability.

    Returns
    -------
    CooperativeRequestActionResponse
        Action result payload with updated statuses.
    """
    return service.reject_request(
        request_id=request_id,
        current_user=current_user,
        note=payload.note,
        action_params=payload.action_params,
    )


@router.post(
    "/cooperative-requests/{request_id}/return",
    response_model=CooperativeRequestActionResponse,
    dependencies=[
        Depends(
            require_any_role(
                [
                    "FINANCIAL_SECRETARY",
                    "TREASURER",
                    "PRESIDENT",
                    "FINANCE_OFFICER",
                    "AUDITOR",
                    "LOAN_COMMITTEE_MEMBER",
                    "LOAN_COMMITTEE_CHAIR",
                ]
            )
        )
    ],
)
def return_cooperative_request_for_correction(
    request_id: int,
    payload: CooperativeRequestReturnIn,
    service: CooperativeRequestService = Depends(get_cooperative_request_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Return a cooperative request for correction.

    Typical use cases
    -----------------
    - missing attachments
    - incorrect values
    - unsupported justification
    - domain-side issues requiring revision before resubmission

    Returns
    -------
    CooperativeRequestActionResponse
        Action result payload with updated statuses.
    """
    return service.return_request_for_correction(
        request_id=request_id,
        current_user=current_user,
        note=payload.note,
        action_params=payload.action_params,
    )


@router.post(
    "/cooperative-requests/{request_id}/comment",
    response_model=CooperativeRequestActionResponse,
)
def comment_on_cooperative_request(
    request_id: int,
    payload: CooperativeRequestCommentIn,
    service: CooperativeRequestService = Depends(get_cooperative_request_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Add a non-terminal workflow comment to a request.

    Why this endpoint exists
    ------------------------
    It allows workflow participants to leave review notes or clarification
    comments without changing the request's approval state.

    Returns
    -------
    CooperativeRequestActionResponse
        Action result payload.
    """
    return service.comment_on_request(
        request_id=request_id,
        current_user=current_user,
        note=payload.note,
    )


@router.post(
    "/cooperative-requests/{request_id}/forward",
    response_model=CooperativeRequestActionResponse,
    dependencies=[
        Depends(
            require_any_role(
                [
                    "FINANCIAL_SECRETARY",
                    "TREASURER",
                    "PRESIDENT",
                    "FINANCE_OFFICER",
                    "AUDITOR",
                    "LOAN_COMMITTEE_MEMBER",
                    "LOAN_COMMITTEE_CHAIR",
                ]
            )
        )
    ],
)
def forward_cooperative_request(
    request_id: int,
    payload: CooperativeRequestForwardIn,
    service: CooperativeRequestService = Depends(get_cooperative_request_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Forward / reassign a cooperative request at the current workflow step.

    Business intent
    ---------------
    This is used when the currently actionable step should be directed to a
    different eligible actor.

    Validation handled downstream
    -----------------------------
    - request must be actionable
    - exactly one target must be provided
    - target must be eligible for the current step

    Returns
    -------
    CooperativeRequestActionResponse
        Action result payload.
    """
    return service.forward_request(
        request_id=request_id,
        current_user=current_user,
        target_user_id=payload.target_user_id,
        target_contributor_id=payload.target_contributor_id,
        note=payload.note,
    )


# ============================================================================
# Document attachment endpoint
# ============================================================================

@router.post(
    "/cooperative-requests/{request_id}/documents",
    response_model=CooperativeRequestOut,
    status_code=status.HTTP_201_CREATED,
)
def attach_document_to_cooperative_request(
    request_id: int,
    payload: CooperativeRequestAttachDocumentIn,
    service: CooperativeRequestService = Depends(get_cooperative_request_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Attach a document metadata record to a cooperative request.

    Important note
    --------------
    This endpoint assumes the physical upload/storage step has already happened.
    It stores the resulting document metadata against the request.

    Response shape
    --------------
    After creating the document metadata, the route returns the refreshed full
    request detail so the client can immediately update its UI.

    Returns
    -------
    CooperativeRequestOut
        Updated request detail including the newly attached document.
    """
    service.attach_document(
        request_id=request_id,
        document_type=payload.document.document_type,
        file_url=payload.document.file_url,
        uploaded_by_user_id=current_user.id,
        file_name=payload.document.file_name,
        mime_type=payload.document.mime_type,
    )

    # Return the refreshed request detail so the caller gets the updated
    # document list immediately after attachment.
    return service.get_request(request_id)


# ============================================================================
# Optional cancellation endpoint
# ============================================================================

@router.post(
    "/cooperative-requests/{request_id}/cancel",
    response_model=CooperativeRequestActionResponse,
)
def cancel_cooperative_request(
    request_id: int,
    payload: CooperativeRequestCancelIn,
    service: CooperativeRequestService = Depends(get_cooperative_request_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Cancel a cooperative request.

    Current implementation note
    ---------------------------
    The generic request repository/service implemented so far does not yet
    expose a dedicated cancel method. This endpoint is included now as the
    natural generic route contract, but the actual cancellation logic should be
    added in the repository/service if you want it active.

    Recommended implementation later
    --------------------------------
    - validate cancellable states
    - mark request as CANCELLED
    - mark workflow as CANCELLED when present
    - record an action log entry
    - optionally propagate domain-side cancellation callback

    For now, this route intentionally raises `NotImplementedError` behavior at
    the application level by using a clear HTTPException pattern once wired in.

    Returns
    -------
    CooperativeRequestActionResponse
        Intended action result payload once implemented.
    """
    # Since cancel_request is not yet implemented in the current service/repository,
    # this endpoint is left as a contract placeholder. Replace this call once
    # you add `cancel_request(...)` to the service/repository.
    raise NotImplementedError(
        "cancel_request(...) is not yet implemented in CooperativeRequestService."
    )


# ============================================================================
# Aggregation / dashboard endpoints
# ============================================================================

@router.get(
    "/cooperative-requests/aggregations/pending",
    response_model=CooperativePendingRequestsAggregationOut,
    dependencies=[
        Depends(
            require_any_role(
                [
                    "FINANCIAL_SECRETARY",
                    "TREASURER",
                    "PRESIDENT",
                    "FINANCE_OFFICER",
                    "AUDITOR",
                ]
            )
        )
    ],
)
def get_pending_requests_aggregation(
    program_id: Optional[int] = Query(default=None, gt=0),
    service: CooperativeRequestService = Depends(get_cooperative_request_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Retrieve aggregation data for pending/in-review requests.

    Intended consumers
    ------------------
    - approver dashboards
    - cooperative admin pages
    - review queue analytics

    Returns
    -------
    CooperativePendingRequestsAggregationOut
        Aggregation grouped by request type, request status, and workflow status.
    """
    _ = current_user
    return service.get_pending_requests_aggregation(program_id=program_id)


@router.get(
    "/cooperative-requests/aggregations/owned",
    response_model=CooperativeOwnedRequestsAggregationOut,
)
def get_owned_requests_aggregation(
    owner_user_id: Optional[int] = Query(default=None, gt=0),
    contributor_id: Optional[int] = Query(default=None, gt=0),
    program_id: Optional[int] = Query(default=None, gt=0),
    service: CooperativeRequestService = Depends(get_cooperative_request_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Retrieve aggregation data for requests owned by a user or contributor.

    Typical use cases
    -----------------
    - "My Requests" summary cards
    - contributor portal overviews
    - personal workflow dashboards

    Returns
    -------
    CooperativeOwnedRequestsAggregationOut
        Aggregation grouped by request type and request status.
    """
    _ = current_user
    return service.get_owned_requests_aggregation(
        owner_user_id=owner_user_id,
        contributor_id=contributor_id,
        program_id=program_id,
    )


@router.get(
    "/cooperative-requests/aggregations/completed",
    response_model=CooperativeCompletedRequestsAggregationOut,
    dependencies=[
        Depends(
            require_any_role(
                [
                    "FINANCIAL_SECRETARY",
                    "TREASURER",
                    "PRESIDENT",
                    "FINANCE_OFFICER",
                    "AUDITOR",
                ]
            )
        )
    ],
)
def get_completed_requests_aggregation(
    program_id: Optional[int] = Query(default=None, gt=0),
    service: CooperativeRequestService = Depends(get_cooperative_request_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Retrieve aggregation data for completed/approved requests.

    Intended consumers
    ------------------
    - reporting dashboards
    - management overview pages
    - process-performance snapshots

    Returns
    -------
    CooperativeCompletedRequestsAggregationOut
        Aggregation grouped by request type.
    """
    _ = current_user
    return service.get_completed_requests_aggregation(program_id=program_id)


@router.get(
    "/cooperative-requests/dashboard/status-counts",
    response_model=CooperativeDashboardStatusCountsOut,
)
def get_dashboard_status_counts(
    owner_user_id: Optional[int] = Query(default=None, gt=0),
    contributor_id: Optional[int] = Query(default=None, gt=0),
    program_id: Optional[int] = Query(default=None, gt=0),
    service: CooperativeRequestService = Depends(get_cooperative_request_service),
    current_user: User = Depends(get_current_active_user),
):
    """
    Retrieve compact dashboard status counts.

    Typical labels
    --------------
    - Requests To Approve
    - My Draft Requests
    - Returned For Correction
    - Completed Requests

    Returns
    -------
    CooperativeDashboardStatusCountsOut
        Compact dashboard count payload.
    """
    _ = current_user
    return service.get_dashboard_status_counts(
        owner_user_id=owner_user_id,
        contributor_id=contributor_id,
        program_id=program_id,
    )