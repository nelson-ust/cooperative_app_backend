# #schemas/cooperative_request_schemas.py
# from __future__ import annotations

# """
# schemas/cooperative_request_schemas.py

# Pydantic schemas for the Cooperative Request / Workflow Module.

# Purpose
# -------
# This module defines all request and response schemas required to support the
# generic cooperative request and approval workflow engine.

# Covered models
# --------------
# - CooperativeRequest
# - CooperativeRequestApprovalFlow
# - CooperativeRequestApprovalStep
# - CooperativeRequestApprovalStepAssignee
# - CooperativeRequestWorkflow
# - CooperativeRequestActionLog
# - CooperativeRequestDocument

# Covered capabilities
# --------------------
# - generic request creation
# - workflow initialization
# - approval flow lookup by request type or custom flow
# - current step handling
# - assignee resolution
# - submit / approve / reject / return / comment / assign actions
# - request document upload / attachment
# - action logging
# - workflow progress endpoints

# Design notes
# ------------
# - ORM read schemas use `from_attributes=True`.
# - Action payloads are intentionally explicit so the route/service layers can
#   enforce business rules cleanly.
# - Multipart helper schemas are included for document upload endpoints where the
#   frontend sends `payload_json` as a form field.
# - These schemas do not implement authorization logic; that belongs in the
#   service layer.
# """

# import json
# from datetime import datetime
# from typing import Any, Dict, List, Optional

# from fastapi import Form, HTTPException
# from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# from app.models.all_models import (
#     CooperativeApprovalAction,
#     CooperativeApprovalFlowScope,
#     CooperativeApprovalStepRole,
#     CooperativeApprovalWorkflowStatus,
#     CooperativeRequestStatus,
#     CooperativeRequestType,
# )


# # ============================================================================
# # SHARED HELPERS
# # ============================================================================


# def _clean_optional_string(value: Optional[str]) -> Optional[str]:
#     """
#     Normalize optional strings.

#     Args:
#         value: Optional input string.

#     Returns:
#         Stripped string or None.
#     """
#     if value is None:
#         return None
#     cleaned = value.strip()
#     return cleaned or None


# # ============================================================================
# # SHARED BASE SCHEMAS
# # ============================================================================


# class RequestBaseSchema(BaseModel):
#     """
#     Base input schema for cooperative request creation/update-like payloads.
#     """

#     program_id: int = Field(..., gt=0, description="Cooperative program ID.")
#     request_type: CooperativeRequestType = Field(
#         ...,
#         description="Business request type.",
#     )
#     title: Optional[str] = Field(
#         None,
#         max_length=255,
#         description="Optional request title.",
#     )
#     description: Optional[str] = Field(
#         None,
#         max_length=5000,
#         description="Optional request description.",
#     )
#     contributor_id: Optional[int] = Field(
#         None,
#         gt=0,
#         description="Optional contributor owner of the request.",
#     )
#     owner_user_id: Optional[int] = Field(
#         None,
#         gt=0,
#         description="Optional internal owner user ID.",
#     )

#     @field_validator("title", "description")
#     @classmethod
#     def clean_text(cls, value: Optional[str]) -> Optional[str]:
#         """
#         Strip optional text fields.
#         """
#         return _clean_optional_string(value)


# # ============================================================================
# # REQUEST CREATE / READ SCHEMAS
# # ============================================================================


# class CooperativeRequestCreateIn(RequestBaseSchema):
#     """
#     Payload for generic request creation.

#     Supports either:
#     - default flow resolution by request type
#     - explicit custom flow selection
#     - immediate workflow initialization if desired
#     """

#     flow_id: Optional[int] = Field(
#         None,
#         gt=0,
#         description="Optional custom approval flow ID to initialize with.",
#     )
#     initialize_workflow: bool = Field(
#         default=True,
#         description="Whether workflow should be initialized immediately after request creation.",
#     )
#     auto_submit: bool = Field(
#         default=False,
#         description="Whether the request should be submitted immediately after creation.",
#     )


# class CooperativeRequestCreateResponse(BaseModel):
#     """
#     Response for generic request creation.
#     """

#     message: str
#     request: "CooperativeRequestRead"
#     workflow: Optional["CooperativeRequestWorkflowRead"] = None


# class CooperativeRequestRead(BaseModel):
#     """
#     ORM-compatible read schema for CooperativeRequest.
#     """

#     model_config = ConfigDict(from_attributes=True)

#     id: int
#     is_active: bool
#     date_created: datetime
#     date_updated: Optional[datetime] = None
#     date_deleted: Optional[datetime] = None

#     program_id: int
#     request_no: str
#     request_type: CooperativeRequestType
#     status: CooperativeRequestStatus

#     title: Optional[str] = None
#     description: Optional[str] = None

#     contributor_id: Optional[int] = None
#     owner_user_id: Optional[int] = None
#     submitted_by_user_id: Optional[int] = None

#     submitted_at: Optional[datetime] = None
#     completed_at: Optional[datetime] = None
#     cancelled_at: Optional[datetime] = None


# class CooperativeRequestListResponse(BaseModel):
#     """
#     Paginated request list response.
#     """

#     total: int = Field(..., ge=0)
#     items: List[CooperativeRequestRead] = Field(default_factory=list)


# # ============================================================================
# # APPROVAL FLOW / STEP SCHEMAS
# # ============================================================================


# class CooperativeRequestApprovalFlowCreateIn(BaseModel):
#     """
#     Payload for approval flow creation.
#     """

#     program_id: int = Field(..., gt=0)
#     name: str = Field(..., min_length=2, max_length=255)
#     version: int = Field(default=1, ge=1)
#     is_default: bool = Field(default=False)
#     scope: CooperativeApprovalFlowScope
#     request_type: Optional[CooperativeRequestType] = Field(
#         None,
#         description="Required when scope is REQUEST_TYPE in many business cases.",
#     )

#     @field_validator("name")
#     @classmethod
#     def clean_name(cls, value: str) -> str:
#         """
#         Normalize flow name.
#         """
#         cleaned = value.strip()
#         if not cleaned:
#             raise ValueError("Flow name cannot be empty.")
#         return cleaned


# class CooperativeRequestApprovalStepAssigneeCreateIn(BaseModel):
#     """
#     Payload for creating or attaching a step assignee.
#     """

#     user_id: Optional[int] = Field(None, gt=0)
#     contributor_id: Optional[int] = Field(None, gt=0)

#     @model_validator(mode="after")
#     def validate_actor_xor(self) -> "CooperativeRequestApprovalStepAssigneeCreateIn":
#         """
#         Exactly one of user_id or contributor_id must be supplied.
#         """
#         supplied = int(self.user_id is not None) + int(self.contributor_id is not None)
#         if supplied != 1:
#             raise ValueError("Exactly one of user_id or contributor_id must be provided.")
#         return self


# class CooperativeRequestApprovalStepCreateIn(BaseModel):
#     """
#     Payload for approval flow step creation.
#     """

#     step_order: int = Field(..., ge=1)
#     name: str = Field(..., min_length=2, max_length=255)
#     role: CooperativeApprovalStepRole
#     min_approvals: int = Field(default=1, ge=1)
#     require_all: bool = Field(default=False)
#     is_final: bool = Field(default=False)
#     is_optional: bool = Field(default=False)
#     condition_json: Optional[Dict[str, Any]] = Field(
#         None,
#         description="Optional conditional routing metadata.",
#     )
#     assignees: List[CooperativeRequestApprovalStepAssigneeCreateIn] = Field(
#         default_factory=list,
#         description="Optional explicit assignees for the step.",
#     )

#     @field_validator("name")
#     @classmethod
#     def clean_name(cls, value: str) -> str:
#         """
#         Normalize step name.
#         """
#         cleaned = value.strip()
#         if not cleaned:
#             raise ValueError("Step name cannot be empty.")
#         return cleaned


# class CooperativeRequestApprovalFlowWithStepsCreateIn(
#     CooperativeRequestApprovalFlowCreateIn
# ):
#     """
#     Payload for approval flow creation together with its steps.
#     """

#     steps: List[CooperativeRequestApprovalStepCreateIn] = Field(
#         ...,
#         min_length=1,
#         description="Approval steps belonging to the flow.",
#     )


# class CooperativeRequestApprovalStepAssigneeRead(BaseModel):
#     """
#     ORM-compatible read schema for CooperativeRequestApprovalStepAssignee.
#     """

#     model_config = ConfigDict(from_attributes=True)

#     id: int
#     step_id: int
#     user_id: Optional[int] = None
#     contributor_id: Optional[int] = None


# class CooperativeRequestApprovalStepRead(BaseModel):
#     """
#     ORM-compatible read schema for CooperativeRequestApprovalStep.
#     """

#     model_config = ConfigDict(from_attributes=True)

#     id: int
#     flow_id: int
#     step_order: int
#     name: str
#     role: CooperativeApprovalStepRole
#     min_approvals: int
#     require_all: bool
#     is_final: bool
#     is_optional: bool
#     condition_json: Optional[Dict[str, Any]] = None
#     assignees: List[CooperativeRequestApprovalStepAssigneeRead] = Field(
#         default_factory=list
#     )


# class CooperativeRequestApprovalFlowRead(BaseModel):
#     """
#     ORM-compatible read schema for CooperativeRequestApprovalFlow.
#     """

#     model_config = ConfigDict(from_attributes=True)

#     id: int
#     is_active: bool
#     date_created: datetime
#     date_updated: Optional[datetime] = None
#     date_deleted: Optional[datetime] = None

#     program_id: int
#     name: str
#     version: int
#     is_default: bool
#     scope: CooperativeApprovalFlowScope
#     request_type: Optional[CooperativeRequestType] = None
#     steps: List[CooperativeRequestApprovalStepRead] = Field(default_factory=list)


# class CooperativeRequestApprovalFlowLookupIn(BaseModel):
#     """
#     Payload for resolving an approval flow.

#     Use cases:
#     - lookup default flow by request type
#     - fetch a custom flow by flow_id
#     """

#     program_id: int = Field(..., gt=0)
#     request_type: Optional[CooperativeRequestType] = None
#     flow_id: Optional[int] = Field(None, gt=0)

#     @model_validator(mode="after")
#     def validate_lookup_shape(self) -> "CooperativeRequestApprovalFlowLookupIn":
#         """
#         Require at least one of request_type or flow_id.
#         """
#         if self.request_type is None and self.flow_id is None:
#             raise ValueError("Either request_type or flow_id must be provided.")
#         return self


# class CooperativeRequestApprovalFlowLookupResponse(BaseModel):
#     """
#     Response for approval flow lookup.
#     """

#     message: str
#     flow: CooperativeRequestApprovalFlowRead


# # ============================================================================
# # WORKFLOW INITIALIZATION / READ SCHEMAS
# # ============================================================================


# class CooperativeRequestWorkflowInitializeIn(BaseModel):
#     """
#     Payload for workflow initialization for an existing request.
#     """

#     program_id: int = Field(..., gt=0)
#     request_id: int = Field(..., gt=0)
#     flow_id: Optional[int] = Field(
#         None,
#         gt=0,
#         description="Optional custom flow ID. If omitted, resolve by request type/default.",
#     )


# class CooperativeRequestWorkflowRead(BaseModel):
#     """
#     ORM-compatible read schema for CooperativeRequestWorkflow.
#     """

#     model_config = ConfigDict(from_attributes=True)

#     id: int
#     is_active: bool
#     date_created: datetime
#     date_updated: Optional[datetime] = None
#     date_deleted: Optional[datetime] = None

#     program_id: int
#     request_id: int
#     flow_id: Optional[int] = None
#     current_step_id: Optional[int] = None
#     status: CooperativeApprovalWorkflowStatus
#     submitted_at: Optional[datetime] = None
#     completed_at: Optional[datetime] = None


# class CooperativeRequestWorkflowInitializeResponse(BaseModel):
#     """
#     Response for workflow initialization.
#     """

#     message: str
#     request: CooperativeRequestRead
#     workflow: CooperativeRequestWorkflowRead
#     flow: Optional[CooperativeRequestApprovalFlowRead] = None
#     current_step: Optional[CooperativeRequestApprovalStepRead] = None


# class CooperativeRequestCurrentStepResponse(BaseModel):
#     """
#     Response showing current workflow step details.
#     """

#     request: CooperativeRequestRead
#     workflow: Optional[CooperativeRequestWorkflowRead] = None
#     current_step: Optional[CooperativeRequestApprovalStepRead] = None
#     resolved_assignees: List["CooperativeResolvedAssigneeRead"] = Field(
#         default_factory=list
#     )


# # ============================================================================
# # ASSIGNEE RESOLUTION SCHEMAS
# # ============================================================================


# class CooperativeResolvedAssigneeRead(BaseModel):
#     """
#     Resolved assignee information for a workflow step.

#     This schema is not tied to a single ORM model. It is used by workflow
#     progress/current-step endpoints after assignee resolution logic runs.
#     """

#     assignee_type: str = Field(
#         ...,
#         description="Either 'USER' or 'CONTRIBUTOR'.",
#     )
#     user_id: Optional[int] = None
#     contributor_id: Optional[int] = None
#     display_name: Optional[str] = None
#     email: Optional[str] = None
#     role_code: Optional[str] = None
#     source: Optional[str] = Field(
#         None,
#         description="How this assignee was resolved, e.g. STEP_ASSIGNEE, ROLE_LOOKUP, CUSTOM.",
#     )


# class CooperativeStepAssigneeResolutionResponse(BaseModel):
#     """
#     Response for explicit assignee resolution for a step.
#     """

#     step: CooperativeRequestApprovalStepRead
#     resolved_assignees: List[CooperativeResolvedAssigneeRead] = Field(
#         default_factory=list
#     )


# # ============================================================================
# # REQUEST ACTION SCHEMAS
# # ============================================================================


# class CooperativeRequestActionBaseIn(BaseModel):
#     """
#     Base payload for workflow/request actions.
#     """

#     note: Optional[str] = Field(
#         None,
#         max_length=5000,
#         description="Optional action note/comment.",
#     )

#     @field_validator("note")
#     @classmethod
#     def clean_note(cls, value: Optional[str]) -> Optional[str]:
#         """
#         Normalize note content.
#         """
#         return _clean_optional_string(value)


# class CooperativeRequestSubmitIn(CooperativeRequestActionBaseIn):
#     """
#     Payload for request submission.
#     """

#     flow_id: Optional[int] = Field(
#         None,
#         gt=0,
#         description="Optional custom flow to use during submit.",
#     )


# class CooperativeRequestApproveIn(CooperativeRequestActionBaseIn):
#     """
#     Payload for approval action.
#     """

#     pass


# class CooperativeRequestRejectIn(CooperativeRequestActionBaseIn):
#     """
#     Payload for rejection action.
#     """

#     reason: str = Field(
#         ...,
#         min_length=3,
#         max_length=5000,
#         description="Reason for rejection.",
#     )

#     @field_validator("reason")
#     @classmethod
#     def clean_reason(cls, value: str) -> str:
#         """
#         Normalize rejection reason.
#         """
#         cleaned = value.strip()
#         if not cleaned:
#             raise ValueError("Reason cannot be empty.")
#         return cleaned


# class CooperativeRequestReturnIn(CooperativeRequestActionBaseIn):
#     """
#     Payload for returning a request for correction.
#     """

#     reason: str = Field(
#         ...,
#         min_length=3,
#         max_length=5000,
#         description="Reason for returning the request.",
#     )

#     @field_validator("reason")
#     @classmethod
#     def clean_reason(cls, value: str) -> str:
#         """
#         Normalize return reason.
#         """
#         cleaned = value.strip()
#         if not cleaned:
#             raise ValueError("Reason cannot be empty.")
#         return cleaned


# class CooperativeRequestCommentIn(CooperativeRequestActionBaseIn):
#     """
#     Payload for comment action.
#     """

#     comment: str = Field(
#         ...,
#         min_length=1,
#         max_length=5000,
#         description="Comment content.",
#     )

#     @field_validator("comment")
#     @classmethod
#     def clean_comment(cls, value: str) -> str:
#         """
#         Normalize comment value.
#         """
#         cleaned = value.strip()
#         if not cleaned:
#             raise ValueError("Comment cannot be empty.")
#         return cleaned


# class CooperativeRequestAssignIn(CooperativeRequestActionBaseIn):
#     """
#     Payload for assignment / reassignment action.
#     """

#     assignees: List[CooperativeRequestApprovalStepAssigneeCreateIn] = Field(
#         ...,
#         min_length=1,
#         description="Actors to assign to the current or target step.",
#     )
#     step_id: Optional[int] = Field(
#         None,
#         gt=0,
#         description="Optional explicit step to assign against.",
#     )


# class CooperativeRequestActionResponse(BaseModel):
#     """
#     Generic response for request workflow actions.
#     """

#     message: str
#     action: CooperativeApprovalAction
#     request: CooperativeRequestRead
#     workflow: Optional[CooperativeRequestWorkflowRead] = None
#     current_step: Optional[CooperativeRequestApprovalStepRead] = None


# # ============================================================================
# # ACTION LOG SCHEMAS
# # ============================================================================


# class CooperativeRequestActionLogRead(BaseModel):
#     """
#     ORM-compatible read schema for CooperativeRequestActionLog.
#     """

#     model_config = ConfigDict(from_attributes=True)

#     id: int
#     is_active: bool
#     date_created: datetime
#     date_updated: Optional[datetime] = None
#     date_deleted: Optional[datetime] = None

#     request_id: int
#     workflow_id: Optional[int] = None
#     step_id: Optional[int] = None

#     action: CooperativeApprovalAction
#     note: Optional[str] = None

#     from_status: Optional[CooperativeRequestStatus] = None
#     to_status: Optional[CooperativeRequestStatus] = None

#     acted_by_user_id: Optional[int] = None
#     acted_by_contributor_id: Optional[int] = None
#     acted_at: datetime


# class CooperativeRequestActionLogListResponse(BaseModel):
#     """
#     Response containing request action logs.
#     """

#     total: int = Field(..., ge=0)
#     items: List[CooperativeRequestActionLogRead] = Field(default_factory=list)


# # ============================================================================
# # REQUEST DOCUMENT SCHEMAS
# # ============================================================================


# class CooperativeRequestDocumentCreateIn(BaseModel):
#     """
#     Payload for attaching a request document record.
#     """

#     request_id: int = Field(..., gt=0)
#     document_type: str = Field(..., min_length=2, max_length=100)
#     file_name: Optional[str] = Field(None, max_length=255)
#     file_url: str = Field(..., min_length=3)
#     mime_type: Optional[str] = Field(None, max_length=100)

#     @field_validator("document_type", "file_name", "mime_type")
#     @classmethod
#     def clean_text(cls, value: Optional[str]) -> Optional[str]:
#         """
#         Normalize document metadata text.
#         """
#         return _clean_optional_string(value)

#     @field_validator("file_url")
#     @classmethod
#     def clean_file_url(cls, value: str) -> str:
#         """
#         Normalize file URL/reference.
#         """
#         cleaned = value.strip()
#         if not cleaned:
#             raise ValueError("file_url cannot be empty.")
#         return cleaned


# class CooperativeRequestDocumentRead(BaseModel):
#     """
#     ORM-compatible read schema for CooperativeRequestDocument.
#     """

#     model_config = ConfigDict(from_attributes=True)

#     id: int
#     is_active: bool
#     date_created: datetime
#     date_updated: Optional[datetime] = None
#     date_deleted: Optional[datetime] = None

#     request_id: int
#     document_type: str
#     file_name: Optional[str] = None
#     file_url: str
#     mime_type: Optional[str] = None
#     uploaded_by_user_id: Optional[int] = None


# class CooperativeRequestDocumentListResponse(BaseModel):
#     """
#     Response containing request documents.
#     """

#     total: int = Field(..., ge=0)
#     items: List[CooperativeRequestDocumentRead] = Field(default_factory=list)


# class CooperativeRequestDocumentAttachResponse(BaseModel):
#     """
#     Response for request document attachment.
#     """

#     message: str
#     document: CooperativeRequestDocumentRead


# class CooperativeRequestDocumentMultipartForm(BaseModel):
#     """
#     Multipart helper schema for request document upload endpoints.

#     Expected multipart field
#     ------------------------
#     payload_json -> JSON matching a document-attach payload, usually containing:
#     - request_id
#     - document_type
#     - optional metadata

#     The actual uploaded file is expected in a separate file form field and is
#     handled by the route/service layers.
#     """

#     payload_json: str

#     @classmethod
#     def as_form(cls, payload_json: str = Form(...)) -> "CooperativeRequestDocumentMultipartForm":
#         """
#         FastAPI form parser helper.
#         """
#         return cls(payload_json=payload_json)

#     def parse_payload(self) -> "CooperativeRequestDocumentAttachIn":
#         """
#         Parse multipart payload_json into a document attach payload.

#         Raises:
#             HTTPException: If payload_json is invalid.
#         """
#         try:
#             data = json.loads(self.payload_json)
#         except json.JSONDecodeError as exc:
#             raise HTTPException(
#                 status_code=400,
#                 detail=f"Invalid payload_json: {exc}",
#             ) from exc

#         try:
#             return CooperativeRequestDocumentAttachIn(**data)
#         except Exception as exc:
#             raise HTTPException(
#                 status_code=422,
#                 detail=str(exc),
#             ) from exc


# class CooperativeRequestDocumentAttachIn(BaseModel):
#     """
#     Payload for document attach workflows where the file is uploaded separately.
#     """

#     request_id: int = Field(..., gt=0)
#     document_type: str = Field(..., min_length=2, max_length=100)
#     file_name: Optional[str] = Field(None, max_length=255)
#     mime_type: Optional[str] = Field(None, max_length=100)

#     @field_validator("document_type", "file_name", "mime_type")
#     @classmethod
#     def clean_text(cls, value: Optional[str]) -> Optional[str]:
#         """
#         Normalize document metadata.
#         """
#         return _clean_optional_string(value)


# # ============================================================================
# # WORKFLOW PROGRESS SCHEMAS
# # ============================================================================


# class CooperativeWorkflowStepProgressRead(BaseModel):
#     """
#     Progress information for one step in a workflow.
#     """

#     step_id: int
#     step_order: int
#     step_name: str
#     role: CooperativeApprovalStepRole
#     is_current: bool = False
#     is_completed: bool = False
#     is_pending: bool = False
#     is_skipped: bool = False
#     is_final: bool = False
#     min_approvals: int = 1
#     require_all: bool = False
#     acted_count: int = 0
#     resolved_assignees: List[CooperativeResolvedAssigneeRead] = Field(
#         default_factory=list
#     )


# class CooperativeWorkflowProgressResponse(BaseModel):
#     """
#     Workflow progress response for frontend progress tracking.
#     """

#     request: CooperativeRequestRead
#     workflow: Optional[CooperativeRequestWorkflowRead] = None
#     flow: Optional[CooperativeRequestApprovalFlowRead] = None
#     current_step: Optional[CooperativeRequestApprovalStepRead] = None
#     steps: List[CooperativeWorkflowStepProgressRead] = Field(default_factory=list)
#     progress_percent: float = Field(
#         0.0,
#         ge=0.0,
#         le=100.0,
#         description="Approximate workflow completion percentage.",
#     )


# # ============================================================================
# # FILTER / LOOKUP SCHEMAS
# # ============================================================================


# class CooperativeRequestListFilterIn(BaseModel):
#     """
#     Optional structured filter schema for advanced request list endpoints.
#     """

#     program_id: Optional[int] = Field(None, gt=0)
#     request_type: Optional[CooperativeRequestType] = None
#     status: Optional[CooperativeRequestStatus] = None
#     contributor_id: Optional[int] = Field(None, gt=0)
#     owner_user_id: Optional[int] = Field(None, gt=0)
#     submitted_by_user_id: Optional[int] = Field(None, gt=0)
#     request_no: Optional[str] = None
#     search: Optional[str] = None
#     skip: int = Field(default=0, ge=0)
#     limit: int = Field(default=100, ge=1, le=500)

#     @field_validator("request_no", "search")
#     @classmethod
#     def clean_text(cls, value: Optional[str]) -> Optional[str]:
#         """
#         Normalize optional filter text.
#         """
#         return _clean_optional_string(value)


# # ============================================================================
# # RICH DETAIL RESPONSE
# # ============================================================================


# class CooperativeRequestDetailResponse(BaseModel):
#     """
#     Rich request detail response for request detail pages.
#     """

#     request: CooperativeRequestRead
#     workflow: Optional[CooperativeRequestWorkflowRead] = None
#     flow: Optional[CooperativeRequestApprovalFlowRead] = None
#     current_step: Optional[CooperativeRequestApprovalStepRead] = None
#     resolved_assignees: List[CooperativeResolvedAssigneeRead] = Field(
#         default_factory=list
#     )
#     documents: List[CooperativeRequestDocumentRead] = Field(default_factory=list)
#     action_logs: List[CooperativeRequestActionLogRead] = Field(default_factory=list)


# # ============================================================================
# # FORWARD REF REBUILD
# # ============================================================================

# CooperativeRequestCreateResponse.model_rebuild()
# CooperativeRequestWorkflowInitializeResponse.model_rebuild()
# CooperativeRequestCurrentStepResponse.model_rebuild()
# CooperativeStepAssigneeResolutionResponse.model_rebuild()
# CooperativeRequestActionResponse.model_rebuild()
# CooperativeWorkflowProgressResponse.model_rebuild()
# CooperativeRequestDetailResponse.model_rebuild()


from __future__ import annotations

"""
schemas/cooperative_request_schemas.py

Pydantic schemas for the generic Cooperative Request and Approval Workflow module.

Purpose
-------
This module provides reusable request/response contracts for all cooperative
request types powered by the shared approval engine, including:

- LOAN
- WITHDRAWAL
- EXPENSE
- CONTRIBUTION_ADJUSTMENT

The goal is to make request approval handling generic, so the same API surface
can work across multiple cooperative domains while still exposing enough
workflow detail for UI rendering, dashboard aggregation, audit history, and
step-level actions.

Why this file exists
--------------------
The standalone cooperative database design already defines a generic request and
workflow subsystem through:

- CooperativeRequest
- CooperativeRequestApprovalFlow
- CooperativeRequestApprovalStep
- CooperativeRequestApprovalStepAssignee
- CooperativeRequestWorkflow
- CooperativeRequestActionLog
- CooperativeRequestDocument

This schema file turns those database concepts into clean API contracts for:

1. Reading requests
2. Reading workflow/approval progress
3. Performing actions such as:
   - submit
   - approve
   - reject
   - return for correction
   - comment
   - forward / reassign
4. Listing pending / owned / completed requests
5. Returning aggregation summaries by request type and status

Design principles
-----------------
1. Keep the schema generic across all CooperativeRequestTypes.
2. Separate read models from action-input models.
3. Keep nested read structures UI-friendly.
4. Preserve compatibility with rich approval-detail builders similar to the
   uploaded request guide and vendor approval detail patterns.
5. Allow optional domain-specific details to be attached dynamically without
   forcing every request type into a single rigid shape.

Implementation note
-------------------
These schemas are intentionally repository/service friendly:
- They do not hardcode route behavior.
- They do not assume a specific request type.
- They allow the repository/service layer to inject domain-specific payloads
  into `request_details`.

Current step / next step / history design
-----------------------------------------
The uploaded guide includes structures for approval history, current status,
next step, and request aggregation. This file keeps those concepts, but renames
and reshapes them to match the cooperative workflow tables and actor model,
where the acting party may be either a User or a CooperativeContributor.
"""

from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.all_models import (
    CooperativeApprovalAction,
    CooperativeApprovalStepRole,
    CooperativeApprovalWorkflowStatus,
    CooperativeRequestStatus,
    CooperativeRequestType,
)


# ============================================================================
# SHARED ACTOR / PARTICIPANT MODELS
# ============================================================================


class CooperativeActorRef(BaseModel):
    """
    Lightweight reference to an actor participating in the workflow.

    Why this model exists
    ---------------------
    The cooperative workflow allows action ownership and assignments through:
    - user_id
    - contributor_id

    This shared actor reference lets the API describe either kind of actor in a
    consistent way without forcing the consumer to inspect multiple fields at
    unrelated locations.

    Expected use cases
    ------------------
    - request owner
    - requester / contributor
    - assignee
    - approver
    - next eligible actor
    """

    actor_type: str = Field(
        ...,
        description="Type discriminator for the actor, e.g. 'USER' or 'CONTRIBUTOR'.",
    )
    user_id: Optional[int] = Field(
        default=None,
        description="User id when the actor is a User-based workflow participant.",
    )
    contributor_id: Optional[int] = Field(
        default=None,
        description="Contributor id when the actor is a contributor-based participant.",
    )
    display_name: Optional[str] = Field(
        default=None,
        description="Human-readable name for UI display.",
    )
    email: Optional[str] = Field(
        default=None,
        description="Optional email address when available.",
    )

    @field_validator("actor_type")
    @classmethod
    def normalize_actor_type(cls, value: str) -> str:
        """
        Normalize the actor type string to uppercase.

        This keeps API output consistent even if the service layer builds the
        model from different internal sources.
        """
        return value.upper().strip()


class CooperativeRequesterSummary(BaseModel):
    """
    Summary of the originator/request owner details.

    This is useful for dashboards and request detail pages where the frontend
    needs the request initiator identity without loading the full related user
    or contributor record.
    """

    owner_user_id: Optional[int] = None
    contributor_id: Optional[int] = None
    display_name: Optional[str] = None
    email: Optional[str] = None


# ============================================================================
# DOCUMENT / ATTACHMENT MODELS
# ============================================================================


class CooperativeRequestDocumentOut(BaseModel):
    """
    Read model for documents attached to a cooperative request.

    These documents are generic across request types and may include:
    - invoices
    - quotations
    - supporting forms
    - uploaded evidence
    - scanned approvals
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    request_id: int
    document_type: str
    file_name: Optional[str] = None
    file_url: str
    mime_type: Optional[str] = None
    uploaded_by_user_id: Optional[int] = None
    date_created: datetime


class CooperativeRequestDocumentCreateIn(BaseModel):
    """
    Input model for attaching a document metadata record to a request.

    Note
    ----
    This schema assumes file upload/storage is handled elsewhere, and this
    payload stores the resulting file URL and metadata in the request document
    table.
    """

    document_type: str = Field(
        ...,
        min_length=1,
        max_length=100,
        description="Logical document type, e.g. INVOICE, QUOTE, EVIDENCE.",
    )
    file_name: Optional[str] = Field(
        default=None,
        max_length=255,
        description="Original or display file name.",
    )
    file_url: str = Field(
        ...,
        min_length=1,
        description="Resolved document URL after upload/storage.",
    )
    mime_type: Optional[str] = Field(
        default=None,
        max_length=100,
        description="MIME type of the uploaded file when known.",
    )


# ============================================================================
# WORKFLOW STEP / ASSIGNMENT MODELS
# ============================================================================


class CooperativeStepAssigneeOut(BaseModel):
    """
    Read model for a configured assignee on an approval step.

    This reflects static assignees configured on the flow definition, not
    necessarily who has already acted on a live request.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    step_id: int
    user_id: Optional[int] = None
    contributor_id: Optional[int] = None


class CooperativeApprovalStepSummaryOut(BaseModel):
    """
    Compact read model for an approval step in a flow definition.

    This structure is used in request detail and approval detail payloads to
    show workflow structure without exposing the entire ORM object.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    flow_id: int
    step_order: int
    name: str
    role: CooperativeApprovalStepRole
    min_approvals: int
    require_all: bool
    is_final: bool
    is_optional: bool
    condition_json: Optional[Dict[str, Any]] = None
    assignees: List[CooperativeStepAssigneeOut] = Field(default_factory=list)


class CooperativeCurrentStepOut(BaseModel):
    """
    Current live workflow step details for a request.

    Why this is separate from the static step summary
    -------------------------------------------------
    The flow definition tells you what a step *is*.
    This model tells you what step is *currently active* for a particular
    request instance and who is currently assigned / eligible.
    """

    step_id: Optional[int] = None
    step_name: Optional[str] = None
    step_order: Optional[int] = None
    role: Optional[CooperativeApprovalStepRole] = None
    assigned_to: List[CooperativeActorRef] = Field(
        default_factory=list,
        description="Actors explicitly assigned or resolved for the current step.",
    )


class CooperativeNextStepOut(BaseModel):
    """
    Next workflow step details for a request.

    This is useful for:
    - approval detail pages
    - dashboard previews
    - forward/reassign screens
    - reviewer guidance
    """

    step_id: Optional[int] = None
    step_name: Optional[str] = None
    step_order: Optional[int] = None
    role: Optional[CooperativeApprovalStepRole] = None
    eligible_actors: List[CooperativeActorRef] = Field(
        default_factory=list,
        description="Actors eligible to act at the next step.",
    )


class CooperativeEligibleActorsResponse(BaseModel):
    """
    Response model for next-step candidate resolution.

    This is the cooperative equivalent of an "eligible approvers" endpoint.
    """

    step_id: Optional[int] = None
    step_name: Optional[str] = None
    step_order: Optional[int] = None
    role: Optional[CooperativeApprovalStepRole] = None
    eligible_actors: List[CooperativeActorRef] = Field(default_factory=list)


# ============================================================================
# ACTION HISTORY / APPROVAL LOG MODELS
# ============================================================================


class CooperativeRequestActionHistoryEntryOut(BaseModel):
    """
    Read model for a single workflow action log entry.

    Backed by
    ---------
    `CooperativeRequestActionLog`

    This gives clients a chronological audit trail of request activity.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    request_id: int
    workflow_id: Optional[int] = None
    step_id: Optional[int] = None
    action: CooperativeApprovalAction
    note: Optional[str] = None
    from_status: Optional[CooperativeRequestStatus] = None
    to_status: Optional[CooperativeRequestStatus] = None
    acted_by_user_id: Optional[int] = None
    acted_by_contributor_id: Optional[int] = None
    acted_at: datetime

    # Optional denormalized / computed fields that the repository may inject.
    step_name: Optional[str] = None
    actor_display_name: Optional[str] = None
    actor_type: Optional[str] = None
    action_label: Optional[str] = None


# ============================================================================
# FLOW / WORKFLOW SUMMARY MODELS
# ============================================================================


class CooperativeApprovalFlowSummaryOut(BaseModel):
    """
    Summary of the approval flow attached to a request workflow.

    This model is useful when request detail pages need visibility into:
    - which flow was selected
    - whether it is default/custom
    - what request type it applies to
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    program_id: int
    name: str
    version: int
    is_default: bool
    scope: str
    request_type: Optional[CooperativeRequestType] = None
    steps: List[CooperativeApprovalStepSummaryOut] = Field(default_factory=list)


class CooperativeRequestWorkflowOut(BaseModel):
    """
    Read model for the live workflow instance linked to a request.

    Backed by
    ---------
    `CooperativeRequestWorkflow`
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    program_id: int
    request_id: int
    flow_id: Optional[int] = None
    current_step_id: Optional[int] = None
    status: CooperativeApprovalWorkflowStatus
    submitted_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None

    flow: Optional[CooperativeApprovalFlowSummaryOut] = None
    current_step: Optional[CooperativeApprovalStepSummaryOut] = None


# ============================================================================
# GENERIC REQUEST DETAILS / DOMAIN PAYLOAD CONTAINERS
# ============================================================================


class CooperativeRequestDomainRefOut(BaseModel):
    """
    Generic domain linkage summary for a cooperative request.

    Why this model exists
    ---------------------
    A generic CooperativeRequest may be linked to one of several domain objects:
    - CooperativeLoan
    - CooperativeWithdrawalRequest
    - CooperativeExpense
    - future cooperative request types

    This model gives the API consumer a normalized way to see the linked domain
    object without hard-coding every domain table into the main request schema.
    """

    request_type: CooperativeRequestType
    domain_table: Optional[str] = None
    domain_id: Optional[int] = None
    domain_status: Optional[str] = None
    domain_reference: Optional[str] = None


class CooperativeRequestDetailsPayloadOut(BaseModel):
    """
    Flexible container for request-type-specific details.

    Repository/service code can populate this with request-type-specific fields
    while keeping the outer request schema generic.

    Example
    -------
    For LOAN requests:
        {
            "amount_requested": 500000,
            "tenure_months": 6,
            "borrower_type": "CONTRIBUTOR"
        }

    For WITHDRAWAL requests:
        {
            "withdrawal_type": "PARTIAL",
            "requested_amount": 120000
        }

    For EXPENSE requests:
        {
            "expense_date": "...",
            "amount": 75000,
            "vendor_name": "..."
        }
    """

    data: Dict[str, Any] = Field(
        default_factory=dict,
        description="Domain-specific request details resolved by the service layer.",
    )


# ============================================================================
# MAIN REQUEST READ MODELS
# ============================================================================


class CooperativeRequestListItemOut(BaseModel):
    """
    Lightweight list-item schema for request dashboards and tabular views.

    This is designed for:
    - inbox views
    - my requests
    - pending approvals
    - search results
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    program_id: int
    request_no: str
    request_type: CooperativeRequestType
    status: CooperativeRequestStatus
    title: Optional[str] = None
    description: Optional[str] = None

    contributor_id: Optional[int] = None
    owner_user_id: Optional[int] = None
    submitted_by_user_id: Optional[int] = None

    submitted_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    cancelled_at: Optional[datetime] = None
    date_created: datetime
    date_updated: Optional[datetime] = None

    requester: Optional[CooperativeRequesterSummary] = None
    current_step_name: Optional[str] = None
    workflow_status: Optional[CooperativeApprovalWorkflowStatus] = None
    request_url: Optional[str] = None


class CooperativeRequestOut(BaseModel):
    """
    Rich read model for a single cooperative request.

    This is the main detail schema for generic request endpoints.
    It combines:
    - core request data
    - workflow data
    - action history
    - attachments
    - current/next step summaries
    - flexible domain-specific details
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    program_id: int
    request_no: str
    request_type: CooperativeRequestType
    status: CooperativeRequestStatus
    title: Optional[str] = None
    description: Optional[str] = None

    contributor_id: Optional[int] = None
    owner_user_id: Optional[int] = None
    submitted_by_user_id: Optional[int] = None

    submitted_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    cancelled_at: Optional[datetime] = None
    is_active: bool
    date_created: datetime
    date_updated: Optional[datetime] = None

    requester: Optional[CooperativeRequesterSummary] = None
    domain_ref: Optional[CooperativeRequestDomainRefOut] = None
    request_details: Optional[CooperativeRequestDetailsPayloadOut] = None

    workflow: Optional[CooperativeRequestWorkflowOut] = None
    current_step: Optional[CooperativeCurrentStepOut] = None
    next_step: Optional[CooperativeNextStepOut] = None

    action_history: List[CooperativeRequestActionHistoryEntryOut] = Field(default_factory=list)
    documents: List[CooperativeRequestDocumentOut] = Field(default_factory=list)

    progress_percentage: float = Field(
        default=0.0,
        description="Progress percentage across configured workflow steps.",
    )
    step_count: int = Field(
        default=0,
        description="Total number of configured steps in the selected flow.",
    )
    completed_steps: int = Field(
        default=0,
        description="Number of logically completed steps.",
    )
    is_completed: bool = Field(
        default=False,
        description="Whether the workflow/request is effectively completed.",
    )


class CooperativeRequestApprovalDetailsOut(BaseModel):
    """
    Focused approval-details schema for workflow-heavy UIs.

    This closely mirrors the type of payload expected from a generic approval
    details builder and is intentionally narrower than `CooperativeRequestOut`.
    """

    request_id: int
    request_no: str
    request_type: CooperativeRequestType
    request_status: CooperativeRequestStatus
    workflow_status: Optional[CooperativeApprovalWorkflowStatus] = None
    submitted_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None

    step_count: int
    completed_steps: int
    progress_percentage: float
    is_completed: bool

    approval_history: List[CooperativeRequestActionHistoryEntryOut] = Field(default_factory=list)
    current_step: Optional[CooperativeCurrentStepOut] = None
    next_step: Optional[CooperativeNextStepOut] = None


# ============================================================================
# ACTION INPUT MODELS
# ============================================================================


class CooperativeRequestSubmitIn(BaseModel):
    """
    Payload for submitting a draft request into workflow.

    `flow_id` is optional because the repository/service may resolve the default
    flow by request type.
    """

    note: Optional[str] = Field(
        default=None,
        description="Optional note recorded alongside submission.",
    )
    flow_id: Optional[int] = Field(
        default=None,
        gt=0,
        description="Optional explicit approval flow id to use instead of default resolution.",
    )


class CooperativeRequestApproveIn(BaseModel):
    """
    Payload for approving the current workflow step.

    `action_params` supports request-type-specific additional parameters without
    breaking the generic approval endpoint contract.
    """

    note: Optional[str] = Field(
        default=None,
        description="Optional approval note/comment.",
    )
    action_params: Dict[str, Any] = Field(
        default_factory=dict,
        description=(
            "Optional free-form parameters required by request-type-specific "
            "approval side effects."
        ),
    )


class CooperativeRequestRejectIn(BaseModel):
    """
    Payload for rejecting the current workflow step.

    Rejection reason/note is required for traceability.
    """

    note: str = Field(
        ...,
        min_length=1,
        description="Reason for rejecting the request.",
    )
    action_params: Dict[str, Any] = Field(
        default_factory=dict,
        description="Optional request-type-specific parameters for rejection handling.",
    )


class CooperativeRequestReturnIn(BaseModel):
    """
    Payload for returning a request for correction.
    """

    note: str = Field(
        ...,
        min_length=1,
        description="Explanation of what must be corrected before resubmission.",
    )
    action_params: Dict[str, Any] = Field(
        default_factory=dict,
        description="Optional request-type-specific parameters for return handling.",
    )


class CooperativeRequestCommentIn(BaseModel):
    """
    Payload for adding a non-terminal workflow comment.
    """

    note: str = Field(
        ...,
        min_length=1,
        description="Comment to be recorded in workflow history.",
    )


class CooperativeRequestForwardIn(BaseModel):
    """
    Payload for forwarding / reassigning the current step.

    Why this exists
    ---------------
    Some workflows require manual forwarding to another eligible user or
    contributor instead of using only static step assignments.

    The repository/service layer should validate that:
    - the target actor is eligible
    - the request is currently actionable
    - the forward action is allowed in the current business state
    """

    note: Optional[str] = Field(
        default=None,
        description="Optional note explaining why the request is being forwarded.",
    )
    target_user_id: Optional[int] = Field(
        default=None,
        gt=0,
        description="Target user id when forwarding to a User actor.",
    )
    target_contributor_id: Optional[int] = Field(
        default=None,
        gt=0,
        description="Target contributor id when forwarding to a Contributor actor.",
    )

    @field_validator("target_contributor_id")
    @classmethod
    def validate_xor_target(cls, value, info):
        """
        Ensure at least one forwarding target is provided.

        Full XOR validation is finalized in the service/repository, but this
        catches the common empty-target case early.
        """
        target_user_id = info.data.get("target_user_id")
        if not target_user_id and not value:
            raise ValueError("Either target_user_id or target_contributor_id must be provided.")
        return value


class CooperativeRequestCancelIn(BaseModel):
    """
    Payload for cancelling a request.

    This is useful for draft or otherwise cancellable requests.
    """

    note: Optional[str] = Field(
        default=None,
        description="Optional cancellation reason/note.",
    )


class CooperativeRequestAttachDocumentIn(BaseModel):
    """
    Payload for attaching a document to an existing request.
    """

    document: CooperativeRequestDocumentCreateIn


class CooperativeRequestActionResponse(BaseModel):
    """
    Generic response model for workflow actions.

    This keeps write endpoints simple and predictable when the API does not need
    to return the full request detail object after every action.
    """

    detail: str = Field(
        ...,
        description="Human-readable action result message.",
    )
    request_id: int = Field(
        ...,
        description="Affected cooperative request id.",
    )
    request_status: CooperativeRequestStatus = Field(
        ...,
        description="Current request status after the action.",
    )
    workflow_status: Optional[CooperativeApprovalWorkflowStatus] = Field(
        default=None,
        description="Current workflow status after the action, when available.",
    )


# ============================================================================
# FILTER / LIST INPUT MODELS
# ============================================================================


class CooperativeRequestListFilterIn(BaseModel):
    """
    Generic filter model for request search/list endpoints.

    Suitable for:
    - POST-based search endpoints
    - internal service calls
    - dashboard widgets
    """

    program_id: Optional[int] = Field(default=None, gt=0)
    request_type: Optional[CooperativeRequestType] = None
    status: Optional[CooperativeRequestStatus] = None
    workflow_status: Optional[CooperativeApprovalWorkflowStatus] = None
    owner_user_id: Optional[int] = Field(default=None, gt=0)
    contributor_id: Optional[int] = Field(default=None, gt=0)
    submitted_by_user_id: Optional[int] = Field(default=None, gt=0)

    created_from: Optional[datetime] = None
    created_to: Optional[datetime] = None
    submitted_from: Optional[datetime] = None
    submitted_to: Optional[datetime] = None

    search: Optional[str] = Field(
        default=None,
        description="Free-text search over request number, title, description, etc.",
    )

    skip: int = Field(default=0, ge=0)
    limit: int = Field(default=100, ge=1, le=500)


# ============================================================================
# AGGREGATION / DASHBOARD MODELS
# ============================================================================


class CooperativeRequestTypeAggregationItem(BaseModel):
    """
    Aggregation entry grouped by request type.
    """

    request_type: CooperativeRequestType
    count: int = Field(..., ge=0)


class CooperativeRequestStatusAggregationItem(BaseModel):
    """
    Aggregation entry grouped by request status.
    """

    status: CooperativeRequestStatus
    count: int = Field(..., ge=0)


class CooperativeWorkflowStatusAggregationItem(BaseModel):
    """
    Aggregation entry grouped by workflow status.
    """

    workflow_status: CooperativeApprovalWorkflowStatus
    count: int = Field(..., ge=0)


class CooperativePendingRequestsAggregationOut(BaseModel):
    """
    Aggregated response for pending/in-review requests.

    Useful for approver dashboards and cooperative admin overview screens.
    """

    total_pending_requests: int = Field(..., ge=0)
    request_type_aggregation: List[CooperativeRequestTypeAggregationItem] = Field(default_factory=list)
    status_aggregation: List[CooperativeRequestStatusAggregationItem] = Field(default_factory=list)
    workflow_status_aggregation: List[CooperativeWorkflowStatusAggregationItem] = Field(default_factory=list)


class CooperativeOwnedRequestsAggregationOut(BaseModel):
    """
    Aggregated response for requests created/owned by a user or contributor.
    """

    total_requests: int = Field(..., ge=0)
    request_type_aggregation: List[CooperativeRequestTypeAggregationItem] = Field(default_factory=list)
    status_aggregation: List[CooperativeRequestStatusAggregationItem] = Field(default_factory=list)


class CooperativeCompletedRequestsAggregationOut(BaseModel):
    """
    Aggregated response for completed/approved cooperative requests.
    """

    total_completed_requests: int = Field(..., ge=0)
    request_type_aggregation: List[CooperativeRequestTypeAggregationItem] = Field(default_factory=list)


class CooperativeDashboardStatusCountItem(BaseModel):
    """
    Generic dashboard count row.

    Example labels
    --------------
    - Requests To Approve
    - My Draft Requests
    - Returned For Correction
    - Completed Requests
    """

    label: str
    count: int = Field(..., ge=0)


class CooperativeDashboardStatusCountsOut(BaseModel):
    """
    Generic dashboard-count response.

    This is intentionally flexible and can be reused for home/dashboard widgets.
    """

    items: List[CooperativeDashboardStatusCountItem] = Field(default_factory=list)


# ============================================================================
# OPTIONAL BULK ACTION MODELS
# ============================================================================


class CooperativeBulkRequestIdsIn(BaseModel):
    """
    Generic bulk-input model carrying a non-empty list of request ids.

    This becomes useful when you later add:
    - bulk approval
    - bulk rejection
    - bulk comment tagging
    - bulk export / dashboard actions
    """

    request_ids: List[int] = Field(
        ...,
        min_length=1,
        description="Non-empty list of cooperative request ids.",
    )


class CooperativeBulkActionResponse(BaseModel):
    """
    Generic response for bulk actions.

    Designed to summarize partial success/failure safely.
    """

    detail: str
    processed_count: int = Field(..., ge=0)
    success_ids: List[int] = Field(default_factory=list)
    failed_items: List[Dict[str, Any]] = Field(default_factory=list)