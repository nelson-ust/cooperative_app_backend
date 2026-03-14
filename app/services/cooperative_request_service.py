# #services/cooperative_request_service.py
# from __future__ import annotations

# """
# services/cooperative_request_service.py

# Service layer for the Cooperative Request / Workflow Module.

# Purpose
# -------
# This service owns the business logic for the generic cooperative request and
# approval workflow engine.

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
# - request documents upload / attachment orchestration
# - action logging
# - workflow progress endpoints

# Design principles
# -----------------
# - Repository handles persistence only.
# - Service handles:
#   - validation
#   - orchestration
#   - workflow state transitions
#   - action semantics
#   - assignee resolution
#   - request number generation
#   - transaction boundaries
#   - audit logging coordination

# Important notes
# ---------------
# - This module does not send emails directly.
# - This module does not upload files to S3 directly; it exposes a hook for
#   document attachment persistence after the file layer has stored a file.
# - Authorization decisions can be enforced by the route layer and/or enhanced
#   here later, but this implementation includes actor validity checks and
#   assignee-related guardrails.
# """

# import json
# from datetime import datetime
# from typing import Any, Dict, List, Optional, Sequence, Tuple

# from fastapi import HTTPException, status

# from app.models.all_models import (
#     ActionEnum,
#     CooperativeApprovalAction,
#     CooperativeApprovalFlowScope,
#     CooperativeApprovalStepRole,
#     CooperativeApprovalWorkflowStatus,
#     CooperativeRequestStatus,
#     CooperativeRequestType,
# )
# from app.repositories.cooperative_request_repository import (
#     CooperativeRequestRepository,
# )
# from app.schemas.cooperative_request_schemas import (
#     CooperativeRequestActionLogListResponse,
#     CooperativeRequestActionLogRead,
#     CooperativeRequestActionResponse,
#     CooperativeRequestApproveIn,
#     CooperativeRequestApprovalFlowLookupIn,
#     CooperativeRequestApprovalFlowLookupResponse,
#     CooperativeRequestApprovalFlowRead,
#     CooperativeRequestApprovalStepRead,
#     CooperativeRequestAssignIn,
#     CooperativeRequestCommentIn,
#     CooperativeRequestCreateIn,
#     CooperativeRequestCreateResponse,
#     CooperativeRequestCurrentStepResponse,
#     CooperativeRequestDetailResponse,
#     CooperativeRequestDocumentAttachResponse,
#     CooperativeRequestDocumentCreateIn,
#     CooperativeRequestDocumentListResponse,
#     CooperativeRequestDocumentRead,
#     CooperativeRequestListFilterIn,
#     CooperativeRequestListResponse,
#     CooperativeRequestRead,
#     CooperativeRequestRejectIn,
#     CooperativeRequestReturnIn,
#     CooperativeRequestSubmitIn,
#     CooperativeRequestWorkflowInitializeIn,
#     CooperativeRequestWorkflowInitializeResponse,
#     CooperativeRequestWorkflowRead,
#     CooperativeResolvedAssigneeRead,
#     CooperativeStepAssigneeResolutionResponse,
#     CooperativeWorkflowProgressResponse,
#     CooperativeWorkflowStepProgressRead,
# )


# class CooperativeRequestService:
#     """
#     Application service for cooperative request and workflow orchestration.
#     """

#     def __init__(self, repository: CooperativeRequestRepository) -> None:
#         """
#         Initialize the service.

#         Args:
#             repository: Request repository bound to the active database session.
#         """
#         self.repository = repository

#     # =========================================================================
#     # INTERNAL HELPERS
#     # =========================================================================

#     @staticmethod
#     def _utcnow() -> datetime:
#         """
#         Return the current UTC timestamp.
#         """
#         return datetime.utcnow()

#     @staticmethod
#     def _clean(value: Optional[str]) -> Optional[str]:
#         """
#         Normalize an optional string.

#         Args:
#             value: Optional string value.

#         Returns:
#             Trimmed string or None.
#         """
#         if value is None:
#             return None
#         cleaned = value.strip()
#         return cleaned or None

#     @staticmethod
#     def _serialize_for_audit(payload: Dict[str, Any]) -> str:
#         """
#         Serialize a payload for audit logging.

#         Args:
#             payload: Dictionary payload.

#         Returns:
#             JSON string.
#         """
#         return json.dumps(payload, default=str)

#     def _require_user(self, user_id: int):
#         """
#         Ensure a user exists.

#         Args:
#             user_id: User primary key.

#         Returns:
#             User ORM instance.

#         Raises:
#             HTTPException: If user does not exist.
#         """
#         user = self.repository.get_user_by_id(user_id)
#         if user is None:
#             raise HTTPException(status_code=404, detail="User not found.")
#         return user

#     def _require_contributor(self, contributor_id: int):
#         """
#         Ensure a contributor exists.

#         Args:
#             contributor_id: Contributor primary key.

#         Returns:
#             Contributor ORM instance.

#         Raises:
#             HTTPException: If contributor does not exist.
#         """
#         contributor = self.repository.get_contributor_by_id(contributor_id, with_user=True)
#         if contributor is None:
#             raise HTTPException(status_code=404, detail="Contributor not found.")
#         return contributor

#     def _require_request(self, request_id: int):
#         """
#         Ensure a request exists.

#         Args:
#             request_id: Request primary key.

#         Returns:
#             Request ORM instance.

#         Raises:
#             HTTPException: If request does not exist.
#         """
#         request = self.repository.get_request_by_id(request_id, with_related=True)
#         if request is None:
#             raise HTTPException(status_code=404, detail="Request not found.")
#         return request

#     def _require_workflow_for_request(self, request_id: int):
#         """
#         Ensure a workflow exists for the request.

#         Args:
#             request_id: Request primary key.

#         Returns:
#             Workflow ORM instance.

#         Raises:
#             HTTPException: If workflow does not exist.
#         """
#         workflow = self.repository.get_workflow_by_request_id(request_id, with_related=True)
#         if workflow is None:
#             raise HTTPException(
#                 status_code=404,
#                 detail="Workflow not initialized for this request.",
#             )
#         return workflow

#     def _require_step(self, step_id: int):
#         """
#         Ensure an approval step exists.

#         Args:
#             step_id: Step primary key.

#         Returns:
#             Step ORM instance.

#         Raises:
#             HTTPException: If step does not exist.
#         """
#         step = self.repository.get_step_by_id(step_id, with_assignees=True)
#         if step is None:
#             raise HTTPException(status_code=404, detail="Approval step not found.")
#         return step

#     def _generate_request_no(
#         self,
#         *,
#         request_type: CooperativeRequestType,
#     ) -> str:
#         """
#         Generate a request number.

#         Format
#         ------
#         COOP-{REQUEST_TYPE}-{YYYYMMDDHHMMSSffffff}

#         Args:
#             request_type: Request type enum.

#         Returns:
#             Generated request number.
#         """
#         timestamp = self._utcnow().strftime("%Y%m%d%H%M%S%f")
#         return f"COOP-{request_type.value}-{timestamp}"

#     def _ensure_request_is_mutable_for_submission(
#         self,
#         request_status: CooperativeRequestStatus,
#     ) -> None:
#         """
#         Ensure a request can be submitted.

#         Args:
#             request_status: Current request status.

#         Raises:
#             HTTPException: If status is not submittable.
#         """
#         allowed = {
#             CooperativeRequestStatus.DRAFT,
#             CooperativeRequestStatus.RETURNED_FOR_CORRECTION,
#         }
#         if request_status not in allowed:
#             raise HTTPException(
#                 status_code=400,
#                 detail=f"Request in status {request_status.value} cannot be submitted.",
#             )

#     def _ensure_request_is_actionable(
#         self,
#         request_status: CooperativeRequestStatus,
#     ) -> None:
#         """
#         Ensure a request is in an actionable review state.

#         Args:
#             request_status: Current request status.

#         Raises:
#             HTTPException: If request cannot accept workflow actions.
#         """
#         allowed = {
#             CooperativeRequestStatus.SUBMITTED,
#             CooperativeRequestStatus.PENDING_APPROVAL,
#             CooperativeRequestStatus.PARTIALLY_APPROVED,
#         }
#         if request_status not in allowed:
#             raise HTTPException(
#                 status_code=400,
#                 detail=f"Request in status {request_status.value} cannot accept this action.",
#             )

#     def _resolve_flow_for_request(
#         self,
#         *,
#         program_id: int,
#         request_type: CooperativeRequestType,
#         flow_id: Optional[int] = None,
#     ):
#         """
#         Resolve an approval flow for a request.

#         Resolution order
#         ----------------
#         1. Explicit custom flow by `flow_id`
#         2. Default flow for request type

#         Args:
#             program_id: Cooperative program ID.
#             request_type: Request type.
#             flow_id: Optional explicit flow ID.

#         Returns:
#             Approval flow ORM instance or None.

#         Raises:
#             HTTPException: If an explicit flow is invalid.
#         """
#         if flow_id is not None:
#             flow = self.repository.get_flow_by_id(flow_id, with_steps=True)
#             if flow is None:
#                 raise HTTPException(status_code=404, detail="Approval flow not found.")
#             if flow.program_id != program_id:
#                 raise HTTPException(
#                     status_code=400,
#                     detail="Approval flow does not belong to the supplied program.",
#                 )
#             return flow

#         return self.repository.find_default_flow_for_request_type(
#             program_id=program_id,
#             request_type=request_type,
#         )

#     def _resolve_step_assignees(
#         self,
#         step_id: int,
#     ) -> List[CooperativeResolvedAssigneeRead]:
#         """
#         Resolve assignees for a workflow step.

#         Resolution strategy
#         -------------------
#         1. Explicit step assignees from CooperativeRequestApprovalStepAssignee
#         2. If no explicit assignees exist, attempt a role-based fallback using
#            the step role against internal users by matching role code

#         Args:
#             step_id: Step primary key.

#         Returns:
#             List of resolved assignee read models.
#         """
#         step = self._require_step(step_id)

#         resolved: List[CooperativeResolvedAssigneeRead] = []
#         explicit_assignees = self.repository.list_step_assignees(step_id)

#         if explicit_assignees:
#             for assignee in explicit_assignees:
#                 if assignee.user is not None:
#                     display_name = " ".join(
#                         filter(
#                             None,
#                             [
#                                 assignee.user.first_name,
#                                 assignee.user.last_name,
#                                 assignee.user.other_names,
#                             ],
#                         )
#                     ).strip() or None

#                     resolved.append(
#                         CooperativeResolvedAssigneeRead(
#                             assignee_type="USER",
#                             user_id=assignee.user_id,
#                             contributor_id=None,
#                             display_name=display_name,
#                             email=assignee.user.email,
#                             role_code=None,
#                             source="STEP_ASSIGNEE",
#                         )
#                     )
#                 elif assignee.contributor is not None:
#                     contributor_user = assignee.contributor.user
#                     display_name = None
#                     email = None
#                     if contributor_user is not None:
#                         display_name = " ".join(
#                             filter(
#                                 None,
#                                 [
#                                     contributor_user.first_name,
#                                     contributor_user.last_name,
#                                     contributor_user.other_names,
#                                 ],
#                             )
#                         ).strip() or None
#                         email = contributor_user.email

#                     resolved.append(
#                         CooperativeResolvedAssigneeRead(
#                             assignee_type="CONTRIBUTOR",
#                             user_id=None,
#                             contributor_id=assignee.contributor_id,
#                             display_name=display_name or assignee.contributor.membership_no,
#                             email=email,
#                             role_code=None,
#                             source="STEP_ASSIGNEE",
#                         )
#                     )
#             return resolved

#         # Role-based fallback.
#         role_code = step.role.value
#         users = self.repository.get_users_with_role_code(role_code)
#         for user in users:
#             display_name = " ".join(
#                 filter(None, [user.first_name, user.last_name, user.other_names])
#             ).strip() or None

#             resolved.append(
#                 CooperativeResolvedAssigneeRead(
#                     assignee_type="USER",
#                     user_id=user.id,
#                     contributor_id=None,
#                     display_name=display_name,
#                     email=user.email,
#                     role_code=role_code,
#                     source="ROLE_LOOKUP",
#                 )
#             )

#         return resolved

#     def _actor_matches_step_assignees(
#         self,
#         *,
#         step_id: int,
#         acted_by_user_id: Optional[int] = None,
#         acted_by_contributor_id: Optional[int] = None,
#     ) -> bool:
#         """
#         Check whether an actor is resolved as an assignee of a step.

#         Args:
#             step_id: Step primary key.
#             acted_by_user_id: Optional acting user ID.
#             acted_by_contributor_id: Optional acting contributor ID.

#         Returns:
#             True if the actor matches the resolved assignee list.
#         """
#         resolved_assignees = self._resolve_step_assignees(step_id)

#         for assignee in resolved_assignees:
#             if acted_by_user_id is not None and assignee.user_id == acted_by_user_id:
#                 return True
#             if (
#                 acted_by_contributor_id is not None
#                 and assignee.contributor_id == acted_by_contributor_id
#             ):
#                 return True

#         return False

#     def _coerce_actor(
#         self,
#         *,
#         acted_by_user_id: Optional[int] = None,
#         acted_by_contributor_id: Optional[int] = None,
#     ) -> Tuple[Optional[int], Optional[int]]:
#         """
#         Validate actor shape and existence.

#         Args:
#             acted_by_user_id: Optional acting user ID.
#             acted_by_contributor_id: Optional acting contributor ID.

#         Returns:
#             Tuple of validated (acted_by_user_id, acted_by_contributor_id).

#         Raises:
#             HTTPException: If actor specification is invalid.
#         """
#         supplied = int(acted_by_user_id is not None) + int(acted_by_contributor_id is not None)
#         if supplied == 0:
#             raise HTTPException(
#                 status_code=400,
#                 detail="An acting user or contributor must be supplied.",
#             )
#         if supplied > 1:
#             raise HTTPException(
#                 status_code=400,
#                 detail="Only one actor is allowed per action.",
#             )

#         if acted_by_user_id is not None:
#             self._require_user(acted_by_user_id)

#         if acted_by_contributor_id is not None:
#             self._require_contributor(acted_by_contributor_id)

#         return acted_by_user_id, acted_by_contributor_id

#     def _step_is_complete_for_request(
#         self,
#         *,
#         request_id: int,
#         step,
#     ) -> bool:
#         """
#         Determine whether a workflow step is complete for a request.

#         Current rule
#         ------------
#         - Count APPROVE logs for the step
#         - Step is complete when approval count >= min_approvals

#         Args:
#             request_id: Request primary key.
#             step: Approval step ORM instance.

#         Returns:
#             True if step completion rule is satisfied.
#         """
#         approval_count = self.repository.count_approvals_for_step(
#             request_id=request_id,
#             step_id=step.id,
#         )
#         return approval_count >= step.min_approvals

#     def _transition_to_next_step_or_complete(
#         self,
#         *,
#         request,
#         workflow,
#         current_step,
#     ) -> Tuple[Any, Any, Optional[Any]]:
#         """
#         Move the workflow to the next step or mark it complete.

#         Args:
#             request: CooperativeRequest ORM instance.
#             workflow: CooperativeRequestWorkflow ORM instance.
#             current_step: Current CooperativeRequestApprovalStep ORM instance.

#         Returns:
#             Tuple of (updated_request, updated_workflow, next_step_or_none).
#         """
#         next_step = None
#         if workflow.flow_id is not None and current_step is not None:
#             next_step = self.repository.get_next_step_in_flow(
#                 flow_id=workflow.flow_id,
#                 current_step_order=current_step.step_order,
#             )

#         if next_step is not None:
#             self.repository.update_workflow(
#                 workflow,
#                 current_step_id=next_step.id,
#                 status=CooperativeApprovalWorkflowStatus.IN_REVIEW,
#             )
#             self.repository.update_request(
#                 request,
#                 status=CooperativeRequestStatus.PARTIALLY_APPROVED,
#             )
#             return request, workflow, next_step

#         # No next step means workflow/request are completed/approved.
#         now = self._utcnow()
#         self.repository.update_workflow(
#             workflow,
#             current_step_id=None,
#             status=CooperativeApprovalWorkflowStatus.APPROVED,
#             completed_at=now,
#         )
#         self.repository.update_request(
#             request,
#             status=CooperativeRequestStatus.APPROVED,
#             completed_at=now,
#         )
#         return request, workflow, None

#     # =========================================================================
#     # REQUEST CRUD / READ
#     # =========================================================================

#     def create_request(
#         self,
#         payload: CooperativeRequestCreateIn,
#         *,
#         acting_user_id: Optional[int] = None,
#     ) -> CooperativeRequestCreateResponse:
#         """
#         Create a generic cooperative request and optionally initialize workflow.

#         Args:
#             payload: Request creation payload.
#             acting_user_id: Optional authenticated user creating the request.

#         Returns:
#             Request creation response.
#         """
#         try:
#             if payload.owner_user_id is not None:
#                 self._require_user(payload.owner_user_id)
#             if payload.contributor_id is not None:
#                 self._require_contributor(payload.contributor_id)
#             if acting_user_id is not None:
#                 self._require_user(acting_user_id)

#             request_no = self._generate_request_no(request_type=payload.request_type)

#             request_status = CooperativeRequestStatus.DRAFT
#             created_request = self.repository.create_request(
#                 program_id=payload.program_id,
#                 request_no=request_no,
#                 request_type=payload.request_type,
#                 status=request_status,
#                 title=self._clean(payload.title),
#                 description=self._clean(payload.description),
#                 contributor_id=payload.contributor_id,
#                 owner_user_id=payload.owner_user_id,
#                 submitted_by_user_id=acting_user_id if payload.auto_submit else None,
#                 submitted_at=self._utcnow() if payload.auto_submit else None,
#             )

#             workflow_read: Optional[CooperativeRequestWorkflowRead] = None

#             if payload.initialize_workflow:
#                 init_result = self.initialize_workflow(
#                     CooperativeRequestWorkflowInitializeIn(
#                         program_id=payload.program_id,
#                         request_id=created_request.id,
#                         flow_id=payload.flow_id,
#                     ),
#                     acting_user_id=acting_user_id,
#                     auto_commit=False,
#                 )
#                 workflow_read = init_result.workflow

#             if payload.auto_submit:
#                 submit_result = self.submit_request(
#                     created_request.id,
#                     payload=None,
#                     acted_by_user_id=acting_user_id,
#                     auto_commit=False,
#                 )
#                 workflow_read = submit_result.workflow

#             self.repository.create_audit_log(
#                 user_id=acting_user_id,
#                 action=ActionEnum.CREATE,
#                 model="CooperativeRequest",
#                 model_id=created_request.id,
#                 changes=self._serialize_for_audit(
#                     {
#                         "request_no": created_request.request_no,
#                         "request_type": created_request.request_type.value,
#                         "status": created_request.status.value,
#                         "flow_id": payload.flow_id,
#                         "initialize_workflow": payload.initialize_workflow,
#                         "auto_submit": payload.auto_submit,
#                     }
#                 ),
#             )

#             self.repository.commit()

#             fresh = self.repository.get_request_by_id(created_request.id, with_related=True)
#             fresh_workflow = self.repository.get_workflow_by_request_id(
#                 created_request.id,
#                 with_related=True,
#             )

#             return CooperativeRequestCreateResponse(
#                 message="Request created successfully.",
#                 request=CooperativeRequestRead.model_validate(fresh),
#                 workflow=(
#                     CooperativeRequestWorkflowRead.model_validate(fresh_workflow)
#                     if fresh_workflow is not None
#                     else None
#                 ),
#             )

#         except HTTPException:
#             self.repository.rollback()
#             raise
#         except Exception as exc:
#             self.repository.rollback()
#             raise HTTPException(
#                 status_code=500,
#                 detail=f"Failed to create request: {exc}",
#             ) from exc

#     def get_request_detail(
#         self,
#         request_id: int,
#     ) -> CooperativeRequestDetailResponse:
#         """
#         Return rich request detail including workflow, documents, and logs.

#         Args:
#             request_id: Request primary key.

#         Returns:
#             Detailed request response.
#         """
#         bundle = self.repository.get_request_detail_bundle(request_id)
#         request = bundle["request"]
#         if request is None:
#             raise HTTPException(status_code=404, detail="Request not found.")

#         workflow = bundle["workflow"]
#         flow = bundle["flow"]
#         current_step = bundle["current_step"]
#         documents = bundle["documents"]
#         action_logs = bundle["action_logs"]
#         resolved_assignees = (
#             self._resolve_step_assignees(current_step.id) if current_step is not None else []
#         )

#         return CooperativeRequestDetailResponse(
#             request=CooperativeRequestRead.model_validate(request),
#             workflow=(
#                 CooperativeRequestWorkflowRead.model_validate(workflow)
#                 if workflow is not None
#                 else None
#             ),
#             flow=(
#                 CooperativeRequestApprovalFlowRead.model_validate(flow)
#                 if flow is not None
#                 else None
#             ),
#             current_step=(
#                 CooperativeRequestApprovalStepRead.model_validate(current_step)
#                 if current_step is not None
#                 else None
#             ),
#             resolved_assignees=resolved_assignees,
#             documents=[
#                 CooperativeRequestDocumentRead.model_validate(item) for item in documents
#             ],
#             action_logs=[
#                 CooperativeRequestActionLogRead.model_validate(item)
#                 for item in action_logs
#             ],
#         )

#     def list_requests(
#         self,
#         payload: CooperativeRequestListFilterIn,
#     ) -> CooperativeRequestListResponse:
#         """
#         List requests using structured filters.

#         Args:
#             payload: Request list filters.

#         Returns:
#             Paginated request list response.
#         """
#         total, rows = self.repository.list_requests(
#             program_id=payload.program_id,
#             request_type=payload.request_type,
#             status=payload.status,
#             contributor_id=payload.contributor_id,
#             owner_user_id=payload.owner_user_id,
#             submitted_by_user_id=payload.submitted_by_user_id,
#             request_no=payload.request_no,
#             search=payload.search,
#             skip=payload.skip,
#             limit=payload.limit,
#         )
#         return CooperativeRequestListResponse(
#             total=total,
#             items=[CooperativeRequestRead.model_validate(row) for row in rows],
#         )

#     # =========================================================================
#     # FLOW LOOKUP / WORKFLOW INITIALIZATION
#     # =========================================================================

#     def lookup_flow(
#         self,
#         payload: CooperativeRequestApprovalFlowLookupIn,
#     ) -> CooperativeRequestApprovalFlowLookupResponse:
#         """
#         Resolve an approval flow by explicit flow ID or request type.

#         Args:
#             payload: Flow lookup payload.

#         Returns:
#             Flow lookup response.
#         """
#         flow = None
#         if payload.flow_id is not None:
#             flow = self.repository.get_flow_by_id(payload.flow_id, with_steps=True)
#         elif payload.request_type is not None:
#             flow = self.repository.find_default_flow_for_request_type(
#                 program_id=payload.program_id,
#                 request_type=payload.request_type,
#             )

#         if flow is None:
#             raise HTTPException(status_code=404, detail="Approval flow not found.")

#         return CooperativeRequestApprovalFlowLookupResponse(
#             message="Approval flow resolved successfully.",
#             flow=CooperativeRequestApprovalFlowRead.model_validate(flow),
#         )

#     def initialize_workflow(
#         self,
#         payload: CooperativeRequestWorkflowInitializeIn,
#         *,
#         acting_user_id: Optional[int] = None,
#         auto_commit: bool = True,
#     ) -> CooperativeRequestWorkflowInitializeResponse:
#         """
#         Initialize workflow for an existing request.

#         Resolution
#         ----------
#         - If `flow_id` is supplied, use that custom flow.
#         - Otherwise resolve flow by request type.

#         Current-step rule
#         -----------------
#         - If a flow has steps, the first step becomes current_step.
#         - If no steps exist, workflow remains without a current step.

#         Args:
#             payload: Workflow initialization payload.
#             acting_user_id: Optional acting user ID.
#             auto_commit: Whether to commit at the end.

#         Returns:
#             Workflow initialization response.
#         """
#         try:
#             request = self._require_request(payload.request_id)

#             if request.program_id != payload.program_id:
#                 raise HTTPException(
#                     status_code=400,
#                     detail="Request does not belong to the supplied program.",
#                 )

#             existing_workflow = self.repository.get_workflow_by_request_id(
#                 payload.request_id,
#                 with_related=True,
#             )
#             if existing_workflow is not None:
#                 raise HTTPException(
#                     status_code=409,
#                     detail="Workflow already initialized for this request.",
#                 )

#             flow = self._resolve_flow_for_request(
#                 program_id=request.program_id,
#                 request_type=request.request_type,
#                 flow_id=payload.flow_id,
#             )

#             current_step = None
#             if flow is not None:
#                 current_step = self.repository.get_first_step_for_flow(flow.id)

#             workflow = self.repository.create_workflow(
#                 program_id=request.program_id,
#                 request_id=request.id,
#                 flow_id=flow.id if flow is not None else None,
#                 current_step_id=current_step.id if current_step is not None else None,
#                 status=CooperativeApprovalWorkflowStatus.DRAFT,
#             )

#             self.repository.create_audit_log(
#                 user_id=acting_user_id,
#                 action=ActionEnum.CREATE,
#                 model="CooperativeRequestWorkflow",
#                 model_id=workflow.id,
#                 changes=self._serialize_for_audit(
#                     {
#                         "request_id": request.id,
#                         "flow_id": flow.id if flow is not None else None,
#                         "current_step_id": current_step.id if current_step is not None else None,
#                         "status": workflow.status.value,
#                     }
#                 ),
#             )

#             if auto_commit:
#                 self.repository.commit()

#             fresh_request = self.repository.get_request_by_id(request.id, with_related=True)
#             fresh_workflow = self.repository.get_workflow_by_request_id(
#                 request.id,
#                 with_related=True,
#             )

#             return CooperativeRequestWorkflowInitializeResponse(
#                 message="Workflow initialized successfully.",
#                 request=CooperativeRequestRead.model_validate(fresh_request),
#                 workflow=CooperativeRequestWorkflowRead.model_validate(fresh_workflow),
#                 flow=(
#                     CooperativeRequestApprovalFlowRead.model_validate(flow)
#                     if flow is not None
#                     else None
#                 ),
#                 current_step=(
#                     CooperativeRequestApprovalStepRead.model_validate(current_step)
#                     if current_step is not None
#                     else None
#                 ),
#             )

#         except HTTPException:
#             if auto_commit:
#                 self.repository.rollback()
#             raise
#         except Exception as exc:
#             if auto_commit:
#                 self.repository.rollback()
#             raise HTTPException(
#                 status_code=500,
#                 detail=f"Failed to initialize workflow: {exc}",
#             ) from exc

#     def get_current_step(
#         self,
#         request_id: int,
#     ) -> CooperativeRequestCurrentStepResponse:
#         """
#         Return the current workflow step and resolved assignees for a request.

#         Args:
#             request_id: Request primary key.

#         Returns:
#             Current step response.
#         """
#         request = self._require_request(request_id)
#         workflow = self.repository.get_workflow_by_request_id(request_id, with_related=True)
#         current_step = workflow.current_step if workflow is not None else None
#         resolved_assignees = (
#             self._resolve_step_assignees(current_step.id) if current_step is not None else []
#         )

#         return CooperativeRequestCurrentStepResponse(
#             request=CooperativeRequestRead.model_validate(request),
#             workflow=(
#                 CooperativeRequestWorkflowRead.model_validate(workflow)
#                 if workflow is not None
#                 else None
#             ),
#             current_step=(
#                 CooperativeRequestApprovalStepRead.model_validate(current_step)
#                 if current_step is not None
#                 else None
#             ),
#             resolved_assignees=resolved_assignees,
#         )

#     def resolve_step_assignees(
#         self,
#         step_id: int,
#     ) -> CooperativeStepAssigneeResolutionResponse:
#         """
#         Resolve assignees for a specific workflow step.

#         Args:
#             step_id: Step primary key.

#         Returns:
#             Assignee resolution response.
#         """
#         step = self._require_step(step_id)
#         return CooperativeStepAssigneeResolutionResponse(
#             step=CooperativeRequestApprovalStepRead.model_validate(step),
#             resolved_assignees=self._resolve_step_assignees(step_id),
#         )

#     # =========================================================================
#     # ACTIONS: SUBMIT / APPROVE / REJECT / RETURN / COMMENT / ASSIGN
#     # =========================================================================

#     def submit_request(
#         self,
#         request_id: int,
#         payload: Optional[CooperativeRequestSubmitIn],
#         *,
#         acted_by_user_id: Optional[int] = None,
#         acted_by_contributor_id: Optional[int] = None,
#         auto_commit: bool = True,
#     ) -> CooperativeRequestActionResponse:
#         """
#         Submit a request into workflow review.

#         Behavior
#         --------
#         - Request must be DRAFT or RETURNED_FOR_CORRECTION
#         - Workflow is created if absent
#         - Workflow status becomes SUBMITTED or IN_REVIEW
#         - Request status becomes SUBMITTED or PENDING_APPROVAL
#         - Current step remains first step if workflow has one

#         Args:
#             request_id: Request primary key.
#             payload: Optional submit payload.
#             acted_by_user_id: Optional acting user.
#             acted_by_contributor_id: Optional acting contributor.
#             auto_commit: Whether to commit the transaction.

#         Returns:
#             Request action response.
#         """
#         acted_by_user_id, acted_by_contributor_id = self._coerce_actor(
#             acted_by_user_id=acted_by_user_id,
#             acted_by_contributor_id=acted_by_contributor_id,
#         )

#         try:
#             request = self._require_request(request_id)
#             self._ensure_request_is_mutable_for_submission(request.status)

#             workflow = self.repository.get_workflow_by_request_id(request_id, with_related=True)
#             if workflow is None:
#                 init_result = self.initialize_workflow(
#                     CooperativeRequestWorkflowInitializeIn(
#                         program_id=request.program_id,
#                         request_id=request.id,
#                         flow_id=payload.flow_id if payload is not None else None,
#                     ),
#                     acting_user_id=acted_by_user_id,
#                     auto_commit=False,
#                 )
#                 workflow = self.repository.get_workflow_by_request_id(
#                     request.id,
#                     with_related=True,
#                 )

#             current_step = workflow.current_step if workflow is not None else None
#             now = self._utcnow()

#             if current_step is not None:
#                 new_request_status = CooperativeRequestStatus.PENDING_APPROVAL
#                 new_workflow_status = CooperativeApprovalWorkflowStatus.IN_REVIEW
#             else:
#                 # No steps means the workflow can be considered submitted but without review steps.
#                 new_request_status = CooperativeRequestStatus.SUBMITTED
#                 new_workflow_status = CooperativeApprovalWorkflowStatus.SUBMITTED

#             previous_status = request.status
#             self.repository.update_request(
#                 request,
#                 status=new_request_status,
#                 submitted_by_user_id=acted_by_user_id,
#                 submitted_at=now,
#             )
#             self.repository.update_workflow(
#                 workflow,
#                 status=new_workflow_status,
#                 submitted_at=now,
#             )

#             self.repository.create_request_action_log(
#                 request_id=request.id,
#                 workflow_id=workflow.id if workflow else None,
#                 step_id=current_step.id if current_step else None,
#                 action=CooperativeApprovalAction.SUBMIT,
#                 note=payload.note if payload else None,
#                 from_status=previous_status,
#                 to_status=new_request_status,
#                 acted_by_user_id=acted_by_user_id,
#                 acted_by_contributor_id=acted_by_contributor_id,
#             )

#             self.repository.create_audit_log(
#                 user_id=acted_by_user_id,
#                 action=ActionEnum.UPDATE,
#                 model="CooperativeRequest",
#                 model_id=request.id,
#                 changes=self._serialize_for_audit(
#                     {
#                         "action": "SUBMIT",
#                         "from_status": previous_status.value if previous_status else None,
#                         "to_status": new_request_status.value,
#                         "workflow_status": new_workflow_status.value,
#                     }
#                 ),
#             )

#             if auto_commit:
#                 self.repository.commit()

#             fresh_request = self.repository.get_request_by_id(request.id, with_related=True)
#             fresh_workflow = self.repository.get_workflow_by_request_id(
#                 request.id,
#                 with_related=True,
#             )
#             fresh_step = fresh_workflow.current_step if fresh_workflow is not None else None

#             return CooperativeRequestActionResponse(
#                 message="Request submitted successfully.",
#                 action=CooperativeApprovalAction.SUBMIT,
#                 request=CooperativeRequestRead.model_validate(fresh_request),
#                 workflow=(
#                     CooperativeRequestWorkflowRead.model_validate(fresh_workflow)
#                     if fresh_workflow is not None
#                     else None
#                 ),
#                 current_step=(
#                     CooperativeRequestApprovalStepRead.model_validate(fresh_step)
#                     if fresh_step is not None
#                     else None
#                 ),
#             )

#         except HTTPException:
#             if auto_commit:
#                 self.repository.rollback()
#             raise
#         except Exception as exc:
#             if auto_commit:
#                 self.repository.rollback()
#             raise HTTPException(
#                 status_code=500,
#                 detail=f"Failed to submit request: {exc}",
#             ) from exc

#     def approve_request(
#         self,
#         request_id: int,
#         payload: Optional[CooperativeRequestApproveIn],
#         *,
#         acted_by_user_id: Optional[int] = None,
#         acted_by_contributor_id: Optional[int] = None,
#     ) -> CooperativeRequestActionResponse:
#         """
#         Approve the current workflow step for a request.

#         Guardrails
#         ----------
#         - Request must be actionable
#         - Workflow must exist
#         - Current step must exist
#         - Actor must match resolved assignees
#         - Actor cannot approve the same step twice

#         Step completion rule
#         --------------------
#         - When approvals for the current step reach `min_approvals`,
#           workflow advances to the next step or completes.

#         Args:
#             request_id: Request primary key.
#             payload: Optional approve payload.
#             acted_by_user_id: Optional acting user.
#             acted_by_contributor_id: Optional acting contributor.

#         Returns:
#             Request action response.
#         """
#         acted_by_user_id, acted_by_contributor_id = self._coerce_actor(
#             acted_by_user_id=acted_by_user_id,
#             acted_by_contributor_id=acted_by_contributor_id,
#         )

#         try:
#             request = self._require_request(request_id)
#             self._ensure_request_is_actionable(request.status)

#             workflow = self._require_workflow_for_request(request_id)
#             current_step = workflow.current_step
#             if current_step is None:
#                 raise HTTPException(
#                     status_code=400,
#                     detail="Workflow does not have a current step to approve.",
#                 )

#             if not self._actor_matches_step_assignees(
#                 step_id=current_step.id,
#                 acted_by_user_id=acted_by_user_id,
#                 acted_by_contributor_id=acted_by_contributor_id,
#             ):
#                 raise HTTPException(
#                     status_code=status.HTTP_403_FORBIDDEN,
#                     detail="Actor is not assigned to the current workflow step.",
#                 )

#             if self.repository.has_actor_approved_step(
#                 request_id=request.id,
#                 step_id=current_step.id,
#                 acted_by_user_id=acted_by_user_id,
#                 acted_by_contributor_id=acted_by_contributor_id,
#             ):
#                 raise HTTPException(
#                     status_code=409,
#                     detail="Actor has already approved the current step.",
#                 )

#             previous_status = request.status

#             self.repository.create_request_action_log(
#                 request_id=request.id,
#                 workflow_id=workflow.id,
#                 step_id=current_step.id,
#                 action=CooperativeApprovalAction.APPROVE,
#                 note=payload.note if payload else None,
#                 from_status=previous_status,
#                 to_status=previous_status,
#                 acted_by_user_id=acted_by_user_id,
#                 acted_by_contributor_id=acted_by_contributor_id,
#             )

#             current_step_completed = self._step_is_complete_for_request(
#                 request_id=request.id,
#                 step=current_step,
#             )

#             next_step = current_step
#             if current_step_completed:
#                 request, workflow, next_step = self._transition_to_next_step_or_complete(
#                     request=request,
#                     workflow=workflow,
#                     current_step=current_step,
#                 )

#             self.repository.create_audit_log(
#                 user_id=acted_by_user_id,
#                 action=ActionEnum.APPROVE,
#                 model="CooperativeRequest",
#                 model_id=request.id,
#                 changes=self._serialize_for_audit(
#                     {
#                         "action": "APPROVE",
#                         "step_id": current_step.id,
#                         "step_completed": current_step_completed,
#                         "request_status": request.status.value,
#                         "workflow_status": workflow.status.value,
#                         "next_step_id": next_step.id if next_step is not None else None,
#                     }
#                 ),
#             )

#             self.repository.commit()

#             fresh_request = self.repository.get_request_by_id(request.id, with_related=True)
#             fresh_workflow = self.repository.get_workflow_by_request_id(
#                 request.id,
#                 with_related=True,
#             )
#             fresh_step = fresh_workflow.current_step if fresh_workflow is not None else None

#             return CooperativeRequestActionResponse(
#                 message="Request step approved successfully.",
#                 action=CooperativeApprovalAction.APPROVE,
#                 request=CooperativeRequestRead.model_validate(fresh_request),
#                 workflow=(
#                     CooperativeRequestWorkflowRead.model_validate(fresh_workflow)
#                     if fresh_workflow is not None
#                     else None
#                 ),
#                 current_step=(
#                     CooperativeRequestApprovalStepRead.model_validate(fresh_step)
#                     if fresh_step is not None
#                     else None
#                 ),
#             )

#         except HTTPException:
#             self.repository.rollback()
#             raise
#         except Exception as exc:
#             self.repository.rollback()
#             raise HTTPException(
#                 status_code=500,
#                 detail=f"Failed to approve request: {exc}",
#             ) from exc

#     def reject_request(
#         self,
#         request_id: int,
#         payload: CooperativeRequestRejectIn,
#         *,
#         acted_by_user_id: Optional[int] = None,
#         acted_by_contributor_id: Optional[int] = None,
#     ) -> CooperativeRequestActionResponse:
#         """
#         Reject a request from the current workflow step.

#         Effects
#         -------
#         - Request status -> REJECTED
#         - Workflow status -> REJECTED
#         - Current step cleared
#         - Action log entry created

#         Args:
#             request_id: Request primary key.
#             payload: Reject payload.
#             acted_by_user_id: Optional acting user.
#             acted_by_contributor_id: Optional acting contributor.

#         Returns:
#             Request action response.
#         """
#         acted_by_user_id, acted_by_contributor_id = self._coerce_actor(
#             acted_by_user_id=acted_by_user_id,
#             acted_by_contributor_id=acted_by_contributor_id,
#         )

#         try:
#             request = self._require_request(request_id)
#             self._ensure_request_is_actionable(request.status)

#             workflow = self._require_workflow_for_request(request_id)
#             current_step = workflow.current_step

#             if current_step is not None and not self._actor_matches_step_assignees(
#                 step_id=current_step.id,
#                 acted_by_user_id=acted_by_user_id,
#                 acted_by_contributor_id=acted_by_contributor_id,
#             ):
#                 raise HTTPException(
#                     status_code=status.HTTP_403_FORBIDDEN,
#                     detail="Actor is not assigned to the current workflow step.",
#                 )

#             previous_status = request.status
#             now = self._utcnow()

#             self.repository.update_request(
#                 request,
#                 status=CooperativeRequestStatus.REJECTED,
#                 completed_at=now,
#             )
#             self.repository.update_workflow(
#                 workflow,
#                 current_step_id=None,
#                 status=CooperativeApprovalWorkflowStatus.REJECTED,
#                 completed_at=now,
#             )

#             self.repository.create_request_action_log(
#                 request_id=request.id,
#                 workflow_id=workflow.id,
#                 step_id=current_step.id if current_step else None,
#                 action=CooperativeApprovalAction.REJECT,
#                 note=payload.reason if payload.reason else payload.note,
#                 from_status=previous_status,
#                 to_status=CooperativeRequestStatus.REJECTED,
#                 acted_by_user_id=acted_by_user_id,
#                 acted_by_contributor_id=acted_by_contributor_id,
#             )

#             self.repository.create_audit_log(
#                 user_id=acted_by_user_id,
#                 action=ActionEnum.REJECT,
#                 model="CooperativeRequest",
#                 model_id=request.id,
#                 changes=self._serialize_for_audit(
#                     {
#                         "action": "REJECT",
#                         "reason": payload.reason,
#                         "from_status": previous_status.value if previous_status else None,
#                         "to_status": CooperativeRequestStatus.REJECTED.value,
#                     }
#                 ),
#             )

#             self.repository.commit()

#             fresh_request = self.repository.get_request_by_id(request.id, with_related=True)
#             fresh_workflow = self.repository.get_workflow_by_request_id(
#                 request.id,
#                 with_related=True,
#             )

#             return CooperativeRequestActionResponse(
#                 message="Request rejected successfully.",
#                 action=CooperativeApprovalAction.REJECT,
#                 request=CooperativeRequestRead.model_validate(fresh_request),
#                 workflow=(
#                     CooperativeRequestWorkflowRead.model_validate(fresh_workflow)
#                     if fresh_workflow is not None
#                     else None
#                 ),
#                 current_step=None,
#             )

#         except HTTPException:
#             self.repository.rollback()
#             raise
#         except Exception as exc:
#             self.repository.rollback()
#             raise HTTPException(
#                 status_code=500,
#                 detail=f"Failed to reject request: {exc}",
#             ) from exc

#     def return_request(
#         self,
#         request_id: int,
#         payload: CooperativeRequestReturnIn,
#         *,
#         acted_by_user_id: Optional[int] = None,
#         acted_by_contributor_id: Optional[int] = None,
#     ) -> CooperativeRequestActionResponse:
#         """
#         Return a request for correction.

#         Effects
#         -------
#         - Request status -> RETURNED_FOR_CORRECTION
#         - Workflow status -> RETURNED
#         - Current step retained for visibility unless business logic later
#           decides to reset it

#         Args:
#             request_id: Request primary key.
#             payload: Return payload.
#             acted_by_user_id: Optional acting user.
#             acted_by_contributor_id: Optional acting contributor.

#         Returns:
#             Request action response.
#         """
#         acted_by_user_id, acted_by_contributor_id = self._coerce_actor(
#             acted_by_user_id=acted_by_user_id,
#             acted_by_contributor_id=acted_by_contributor_id,
#         )

#         try:
#             request = self._require_request(request_id)
#             self._ensure_request_is_actionable(request.status)

#             workflow = self._require_workflow_for_request(request_id)
#             current_step = workflow.current_step

#             if current_step is not None and not self._actor_matches_step_assignees(
#                 step_id=current_step.id,
#                 acted_by_user_id=acted_by_user_id,
#                 acted_by_contributor_id=acted_by_contributor_id,
#             ):
#                 raise HTTPException(
#                     status_code=status.HTTP_403_FORBIDDEN,
#                     detail="Actor is not assigned to the current workflow step.",
#                 )

#             previous_status = request.status

#             self.repository.update_request(
#                 request,
#                 status=CooperativeRequestStatus.RETURNED_FOR_CORRECTION,
#             )
#             self.repository.update_workflow(
#                 workflow,
#                 status=CooperativeApprovalWorkflowStatus.RETURNED,
#             )

#             self.repository.create_request_action_log(
#                 request_id=request.id,
#                 workflow_id=workflow.id,
#                 step_id=current_step.id if current_step else None,
#                 action=CooperativeApprovalAction.RETURN,
#                 note=payload.reason if payload.reason else payload.note,
#                 from_status=previous_status,
#                 to_status=CooperativeRequestStatus.RETURNED_FOR_CORRECTION,
#                 acted_by_user_id=acted_by_user_id,
#                 acted_by_contributor_id=acted_by_contributor_id,
#             )

#             self.repository.create_audit_log(
#                 user_id=acted_by_user_id,
#                 action=ActionEnum.UPDATE,
#                 model="CooperativeRequest",
#                 model_id=request.id,
#                 changes=self._serialize_for_audit(
#                     {
#                         "action": "RETURN",
#                         "reason": payload.reason,
#                         "from_status": previous_status.value if previous_status else None,
#                         "to_status": CooperativeRequestStatus.RETURNED_FOR_CORRECTION.value,
#                     }
#                 ),
#             )

#             self.repository.commit()

#             fresh_request = self.repository.get_request_by_id(request.id, with_related=True)
#             fresh_workflow = self.repository.get_workflow_by_request_id(
#                 request.id,
#                 with_related=True,
#             )
#             fresh_step = fresh_workflow.current_step if fresh_workflow is not None else None

#             return CooperativeRequestActionResponse(
#                 message="Request returned for correction successfully.",
#                 action=CooperativeApprovalAction.RETURN,
#                 request=CooperativeRequestRead.model_validate(fresh_request),
#                 workflow=(
#                     CooperativeRequestWorkflowRead.model_validate(fresh_workflow)
#                     if fresh_workflow is not None
#                     else None
#                 ),
#                 current_step=(
#                     CooperativeRequestApprovalStepRead.model_validate(fresh_step)
#                     if fresh_step is not None
#                     else None
#                 ),
#             )

#         except HTTPException:
#             self.repository.rollback()
#             raise
#         except Exception as exc:
#             self.repository.rollback()
#             raise HTTPException(
#                 status_code=500,
#                 detail=f"Failed to return request: {exc}",
#             ) from exc

#     def comment_on_request(
#         self,
#         request_id: int,
#         payload: CooperativeRequestCommentIn,
#         *,
#         acted_by_user_id: Optional[int] = None,
#         acted_by_contributor_id: Optional[int] = None,
#     ) -> CooperativeRequestActionResponse:
#         """
#         Record a comment action for a request/workflow.

#         Effects
#         -------
#         - Only action log is created
#         - Request/workflow status remain unchanged

#         Args:
#             request_id: Request primary key.
#             payload: Comment payload.
#             acted_by_user_id: Optional acting user.
#             acted_by_contributor_id: Optional acting contributor.

#         Returns:
#             Request action response.
#         """
#         acted_by_user_id, acted_by_contributor_id = self._coerce_actor(
#             acted_by_user_id=acted_by_user_id,
#             acted_by_contributor_id=acted_by_contributor_id,
#         )

#         try:
#             request = self._require_request(request_id)
#             workflow = self.repository.get_workflow_by_request_id(request_id, with_related=True)
#             current_step = workflow.current_step if workflow is not None else None

#             self.repository.create_request_action_log(
#                 request_id=request.id,
#                 workflow_id=workflow.id if workflow is not None else None,
#                 step_id=current_step.id if current_step is not None else None,
#                 action=CooperativeApprovalAction.COMMENT,
#                 note=payload.comment if payload.comment else payload.note,
#                 from_status=request.status,
#                 to_status=request.status,
#                 acted_by_user_id=acted_by_user_id,
#                 acted_by_contributor_id=acted_by_contributor_id,
#             )

#             self.repository.create_audit_log(
#                 user_id=acted_by_user_id,
#                 action=ActionEnum.UPDATE,
#                 model="CooperativeRequestActionLog",
#                 model_id=request.id,
#                 changes=self._serialize_for_audit(
#                     {
#                         "action": "COMMENT",
#                         "request_id": request.id,
#                     }
#                 ),
#             )

#             self.repository.commit()

#             fresh_request = self.repository.get_request_by_id(request.id, with_related=True)
#             fresh_workflow = self.repository.get_workflow_by_request_id(
#                 request.id,
#                 with_related=True,
#             )
#             fresh_step = fresh_workflow.current_step if fresh_workflow is not None else None

#             return CooperativeRequestActionResponse(
#                 message="Comment added successfully.",
#                 action=CooperativeApprovalAction.COMMENT,
#                 request=CooperativeRequestRead.model_validate(fresh_request),
#                 workflow=(
#                     CooperativeRequestWorkflowRead.model_validate(fresh_workflow)
#                     if fresh_workflow is not None
#                     else None
#                 ),
#                 current_step=(
#                     CooperativeRequestApprovalStepRead.model_validate(fresh_step)
#                     if fresh_step is not None
#                     else None
#                 ),
#             )

#         except HTTPException:
#             self.repository.rollback()
#             raise
#         except Exception as exc:
#             self.repository.rollback()
#             raise HTTPException(
#                 status_code=500,
#                 detail=f"Failed to comment on request: {exc}",
#             ) from exc

#     def assign_request_step(
#         self,
#         request_id: int,
#         payload: CooperativeRequestAssignIn,
#         *,
#         acted_by_user_id: Optional[int] = None,
#         acted_by_contributor_id: Optional[int] = None,
#     ) -> CooperativeRequestActionResponse:
#         """
#         Assign or reassign assignees for the current step or a target step.

#         Behavior
#         --------
#         - If payload.step_id is provided, assign that step
#         - Otherwise assign the current workflow step
#         - Existing explicit assignees are replaced

#         Args:
#             request_id: Request primary key.
#             payload: Assignment payload.
#             acted_by_user_id: Optional acting user.
#             acted_by_contributor_id: Optional acting contributor.

#         Returns:
#             Request action response.
#         """
#         acted_by_user_id, acted_by_contributor_id = self._coerce_actor(
#             acted_by_user_id=acted_by_user_id,
#             acted_by_contributor_id=acted_by_contributor_id,
#         )

#         try:
#             request = self._require_request(request_id)
#             workflow = self._require_workflow_for_request(request_id)

#             step = None
#             if payload.step_id is not None:
#                 step = self._require_step(payload.step_id)
#                 if workflow.flow_id is not None and step.flow_id != workflow.flow_id:
#                     raise HTTPException(
#                         status_code=400,
#                         detail="Specified step does not belong to the request workflow flow.",
#                     )
#             else:
#                 step = workflow.current_step

#             if step is None:
#                 raise HTTPException(
#                     status_code=400,
#                     detail="No target step available for assignment.",
#                 )

#             assignee_payload = [
#                 {
#                     "user_id": assignee.user_id,
#                     "contributor_id": assignee.contributor_id,
#                 }
#                 for assignee in payload.assignees
#             ]
#             self.repository.replace_step_assignees(step_id=step.id, assignees=assignee_payload)

#             self.repository.create_request_action_log(
#                 request_id=request.id,
#                 workflow_id=workflow.id,
#                 step_id=step.id,
#                 action=CooperativeApprovalAction.ASSIGN,
#                 note=payload.note,
#                 from_status=request.status,
#                 to_status=request.status,
#                 acted_by_user_id=acted_by_user_id,
#                 acted_by_contributor_id=acted_by_contributor_id,
#             )

#             self.repository.create_audit_log(
#                 user_id=acted_by_user_id,
#                 action=ActionEnum.UPDATE,
#                 model="CooperativeRequestApprovalStepAssignee",
#                 model_id=step.id,
#                 changes=self._serialize_for_audit(
#                     {
#                         "action": "ASSIGN",
#                         "step_id": step.id,
#                         "assignee_count": len(payload.assignees),
#                     }
#                 ),
#             )

#             self.repository.commit()

#             fresh_request = self.repository.get_request_by_id(request.id, with_related=True)
#             fresh_workflow = self.repository.get_workflow_by_request_id(
#                 request.id,
#                 with_related=True,
#             )
#             fresh_step = (
#                 self.repository.get_step_by_id(step.id, with_assignees=True)
#                 if step is not None
#                 else None
#             )

#             return CooperativeRequestActionResponse(
#                 message="Step assignees updated successfully.",
#                 action=CooperativeApprovalAction.ASSIGN,
#                 request=CooperativeRequestRead.model_validate(fresh_request),
#                 workflow=(
#                     CooperativeRequestWorkflowRead.model_validate(fresh_workflow)
#                     if fresh_workflow is not None
#                     else None
#                 ),
#                 current_step=(
#                     CooperativeRequestApprovalStepRead.model_validate(fresh_step)
#                     if fresh_step is not None
#                     else None
#                 ),
#             )

#         except HTTPException:
#             self.repository.rollback()
#             raise
#         except Exception as exc:
#             self.repository.rollback()
#             raise HTTPException(
#                 status_code=500,
#                 detail=f"Failed to assign request step: {exc}",
#             ) from exc

#     # =========================================================================
#     # DOCUMENT ATTACHMENT
#     # =========================================================================

#     def attach_request_document(
#         self,
#         payload: CooperativeRequestDocumentCreateIn,
#         *,
#         uploaded_by_user_id: Optional[int] = None,
#     ) -> CooperativeRequestDocumentAttachResponse:
#         """
#         Persist a request document attachment record.

#         Note
#         ----
#         This method assumes the actual file upload/storage has already happened
#         and `file_url` is the stored object reference or accessible URL.

#         Args:
#             payload: Request document create payload.
#             uploaded_by_user_id: Optional uploader user ID.

#         Returns:
#             Document attachment response.
#         """
#         try:
#             request = self._require_request(payload.request_id)

#             if uploaded_by_user_id is not None:
#                 self._require_user(uploaded_by_user_id)

#             document = self.repository.create_request_document(
#                 request_id=request.id,
#                 document_type=payload.document_type,
#                 file_name=self._clean(payload.file_name),
#                 file_url=payload.file_url,
#                 mime_type=self._clean(payload.mime_type),
#                 uploaded_by_user_id=uploaded_by_user_id,
#             )

#             self.repository.create_audit_log(
#                 user_id=uploaded_by_user_id,
#                 action=ActionEnum.CREATE,
#                 model="CooperativeRequestDocument",
#                 model_id=document.id,
#                 changes=self._serialize_for_audit(
#                     {
#                         "request_id": request.id,
#                         "document_type": document.document_type,
#                         "file_name": document.file_name,
#                     }
#                 ),
#             )

#             self.repository.commit()

#             fresh = self.repository.get_request_document_by_id(document.id)
#             return CooperativeRequestDocumentAttachResponse(
#                 message="Request document attached successfully.",
#                 document=CooperativeRequestDocumentRead.model_validate(fresh),
#             )

#         except HTTPException:
#             self.repository.rollback()
#             raise
#         except Exception as exc:
#             self.repository.rollback()
#             raise HTTPException(
#                 status_code=500,
#                 detail=f"Failed to attach request document: {exc}",
#             ) from exc

#     def list_request_documents(
#         self,
#         *,
#         request_id: int,
#         skip: int = 0,
#         limit: int = 200,
#     ) -> CooperativeRequestDocumentListResponse:
#         """
#         List documents attached to a request.

#         Args:
#             request_id: Request primary key.
#             skip: Pagination offset.
#             limit: Pagination limit.

#         Returns:
#             Request document list response.
#         """
#         self._require_request(request_id)
#         total, rows = self.repository.list_request_documents(
#             request_id=request_id,
#             skip=skip,
#             limit=limit,
#         )
#         return CooperativeRequestDocumentListResponse(
#             total=total,
#             items=[CooperativeRequestDocumentRead.model_validate(row) for row in rows],
#         )

#     def list_request_action_logs(
#         self,
#         *,
#         request_id: int,
#         skip: int = 0,
#         limit: int = 200,
#     ) -> CooperativeRequestActionLogListResponse:
#         """
#         List request action logs.

#         Args:
#             request_id: Request primary key.
#             skip: Pagination offset.
#             limit: Pagination limit.

#         Returns:
#             Action log list response.
#         """
#         self._require_request(request_id)
#         total, rows = self.repository.list_request_action_logs(
#             request_id=request_id,
#             skip=skip,
#             limit=limit,
#         )
#         return CooperativeRequestActionLogListResponse(
#             total=total,
#             items=[CooperativeRequestActionLogRead.model_validate(row) for row in rows],
#         )

#     # =========================================================================
#     # WORKFLOW PROGRESS
#     # =========================================================================

#     def get_workflow_progress(
#         self,
#         request_id: int,
#     ) -> CooperativeWorkflowProgressResponse:
#         """
#         Build workflow progress data for frontend progress views.

#         Progress logic
#         --------------
#         - Completed steps: approval count >= min_approvals
#         - Current step: matches workflow.current_step_id
#         - Pending steps: not completed and not current
#         - Percent: completed_steps / total_steps * 100

#         Args:
#             request_id: Request primary key.

#         Returns:
#             Workflow progress response.
#         """
#         data = self.repository.build_workflow_progress_data(request_id)
#         request = data["request"]
#         if request is None:
#             raise HTTPException(status_code=404, detail="Request not found.")

#         workflow = data["workflow"]
#         flow = data["flow"]
#         current_step = data["current_step"]
#         steps = data["steps"]
#         approval_counts_by_step = data["approval_counts_by_step"]

#         progress_steps: List[CooperativeWorkflowStepProgressRead] = []

#         completed_steps_count = 0
#         total_steps = len(steps)

#         for step in steps:
#             acted_count = approval_counts_by_step.get(step.id, 0)
#             is_completed = acted_count >= step.min_approvals
#             is_current = current_step is not None and step.id == current_step.id
#             is_pending = not is_completed and not is_current

#             if is_completed:
#                 completed_steps_count += 1

#             progress_steps.append(
#                 CooperativeWorkflowStepProgressRead(
#                     step_id=step.id,
#                     step_order=step.step_order,
#                     step_name=step.name,
#                     role=step.role,
#                     is_current=is_current,
#                     is_completed=is_completed,
#                     is_pending=is_pending,
#                     is_skipped=False,
#                     is_final=step.is_final,
#                     min_approvals=step.min_approvals,
#                     require_all=step.require_all,
#                     acted_count=acted_count,
#                     resolved_assignees=self._resolve_step_assignees(step.id),
#                 )
#             )

#         progress_percent = 0.0
#         if total_steps > 0:
#             progress_percent = round((completed_steps_count / total_steps) * 100, 2)

#         return CooperativeWorkflowProgressResponse(
#             request=CooperativeRequestRead.model_validate(request),
#             workflow=(
#                 CooperativeRequestWorkflowRead.model_validate(workflow)
#                 if workflow is not None
#                 else None
#             ),
#             flow=(
#                 CooperativeRequestApprovalFlowRead.model_validate(flow)
#                 if flow is not None
#                 else None
#             ),
#             current_step=(
#                 CooperativeRequestApprovalStepRead.model_validate(current_step)
#                 if current_step is not None
#                 else None
#             ),
#             steps=progress_steps,
#             progress_percent=progress_percent,
#         )


from __future__ import annotations

"""
services/cooperative_request_service.py

Application service layer for the generic Cooperative Request workflow module.

Purpose
-------
This service provides the application-facing orchestration boundary for the
generic cooperative approval engine built around:

- CooperativeRequest
- CooperativeRequestWorkflow
- CooperativeRequestApprovalFlow
- CooperativeRequestApprovalStep
- CooperativeRequestActionLog
- CooperativeRequestDocument

Why this layer exists
---------------------
Even though most workflow-heavy logic currently lives in the repository and the
shared cooperative workflow utility, this service is still important because it:

1. Keeps API routes thin and readable.
2. Gives the application a stable interface even if repository internals change.
3. Creates a clean place for future orchestration such as:
   - notifications
   - audit enrichment
   - caching
   - authorization-aware application rules
   - cross-module callbacks
   - background jobs
4. Prevents route handlers from depending directly on repository construction
   or low-level persistence details.

Current design style
--------------------
This service is intentionally thin for now. Most methods delegate directly to
the repository, but they do so through well-named methods that preserve a clean
application boundary.

Relationship with domain repositories
-------------------------------------
This service is request-centric, not domain-centric.

That means it is best used for:
- generic request inboxes
- generic approval/review actions
- approval dashboards
- workflow detail pages
- request aggregations

Domain-specific services/repositories such as:
- cooperative_loan_service.py
- cooperative_withdrawal_service.py
- cooperative_expense_service.py

should still own domain business operations like:
- loan computations
- schedule generation
- disbursement
- expense posting
- withdrawal payment processing

This service can interact with those later if you choose to add richer
cross-module orchestration.
"""

from typing import Any, Dict, Optional

from app.models.all_models import (
    CooperativeApprovalWorkflowStatus,
    CooperativeRequestStatus,
    CooperativeRequestType,
    User,
)
from app.repositories.cooperative_request_repository import CooperativeRequestRepository


class CooperativeRequestService:
    """
    Application service for the generic Cooperative Request workflow module.

    Main responsibilities
    ---------------------
    - expose a clean service API over the repository
    - keep route handlers simple
    - preserve a stable application contract for generic workflow operations
    - provide a future extension point for cross-cutting concerns

    Current behavior
    ----------------
    At present, the service is intentionally thin and delegates most work to
    the repository. This is acceptable because the repository is already the
    main request/workflow orchestration layer.

    Future extension points
    -----------------------
    This service is the right place to later add:
    - notification dispatch after approval/rejection/return
    - request SLA tracking
    - inbox badge refresh hooks
    - websocket push events
    - approval analytics
    - domain callback dispatch after final approval
    """

    def __init__(self, repository: CooperativeRequestRepository):
        """
        Initialize the service with its repository dependency.

        Parameters
        ----------
        repository:
            The generic request repository responsible for workflow-heavy
            request operations.
        """
        self.repository = repository

    # =========================================================================
    # Basic retrieval / listing
    # =========================================================================

    def get_request(self, request_id: int) -> Dict[str, Any]:
        """
        Retrieve a rich request-detail payload by request id.

        What this returns
        -----------------
        The repository builds a detailed request payload containing:
        - core request data
        - requester summary
        - linked domain reference
        - domain-specific details
        - workflow data
        - current step
        - next step
        - action history
        - documents
        - progress metrics

        Parameters
        ----------
        request_id:
            Target cooperative request id.

        Returns
        -------
        dict
            A rich request-detail payload ready for serialization into the
            outward response schema.
        """
        return self.repository.get_request_detail(request_id)

    def list_requests(
        self,
        *,
        program_id: Optional[int] = None,
        request_type: Optional[CooperativeRequestType] = None,
        request_status: Optional[CooperativeRequestStatus] = None,
        workflow_status: Optional[CooperativeApprovalWorkflowStatus] = None,
        owner_user_id: Optional[int] = None,
        contributor_id: Optional[int] = None,
        submitted_by_user_id: Optional[int] = None,
        search: Optional[str] = None,
        skip: int = 0,
        limit: int = 100,
    ):
        """
        List cooperative requests with optional filters.

        Supported filters
        -----------------
        - program_id
        - request_type
        - request_status
        - workflow_status
        - owner_user_id
        - contributor_id
        - submitted_by_user_id
        - search

        Parameters
        ----------
        program_id:
            Optional program filter.
        request_type:
            Optional request type filter.
        request_status:
            Optional business status filter.
        workflow_status:
            Optional workflow status filter.
        owner_user_id:
            Optional owner user filter.
        contributor_id:
            Optional contributor filter.
        submitted_by_user_id:
            Optional submitter filter.
        search:
            Optional free-text search term.
        skip:
            Pagination offset.
        limit:
            Pagination size.

        Returns
        -------
        list[CooperativeRequest]
            ORM-backed request rows with eager-loaded relationships.
        """
        return self.repository.list_requests(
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

    def get_approval_details(self, request_id: int) -> Dict[str, Any]:
        """
        Retrieve focused approval-details payload for a request.

        Typical content
        ---------------
        - request status
        - workflow status
        - approval history
        - current step
        - next step
        - progress metrics

        Parameters
        ----------
        request_id:
            Target cooperative request id.

        Returns
        -------
        dict
            Approval-detail payload suitable for workflow-specific UIs.
        """
        return self.repository.get_approval_details(request_id)

    def get_eligible_actors_for_current_step(self, request_id: int) -> Dict[str, Any]:
        """
        Resolve the actors currently eligible for the active workflow step.

        Why this method exists
        ----------------------
        It supports UI features such as:
        - reassignment / forwarding dialogs
        - approval candidate previews
        - current-step participant display

        Parameters
        ----------
        request_id:
            Target cooperative request id.

        Returns
        -------
        dict
            Candidate payload with current step metadata and actor list.
        """
        return self.repository.get_eligible_actors_for_current_step(request_id)

    # =========================================================================
    # Generic workflow actions
    # =========================================================================

    def submit_request(
        self,
        *,
        request_id: int,
        current_user: User,
        note: Optional[str] = None,
        flow_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Submit a cooperative request into the generic approval workflow.

        Repository responsibilities
        ---------------------------
        The repository handles:
        - request loading
        - domain resolution
        - flow resolution
        - workflow submission
        - status synchronization

        Parameters
        ----------
        request_id:
            Target request id.
        current_user:
            Authenticated actor submitting the request.
        note:
            Optional submission note.
        flow_id:
            Optional explicit approval flow id.

        Returns
        -------
        dict
            Action-result payload containing request/workflow status.
        """
        return self.repository.submit_request(
            request_id=request_id,
            current_user=current_user,
            note=note,
            flow_id=flow_id,
        )

    def approve_request(
        self,
        *,
        request_id: int,
        current_user: User,
        note: Optional[str] = None,
        action_params: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Approve the current workflow step for a request.

        Why `action_params` exists
        --------------------------
        Approval is generic at the request layer, but some request types may
        still need extra contextual data for domain-side effects. This field
        provides a forward-compatible way to carry such parameters.

        Parameters
        ----------
        request_id:
            Target request id.
        current_user:
            Authenticated actor approving the current step.
        note:
            Optional approval note.
        action_params:
            Optional free-form domain/context parameters.

        Returns
        -------
        dict
            Action-result payload.
        """
        return self.repository.approve_request(
            request_id=request_id,
            current_user=current_user,
            note=note,
            action_params=action_params,
        )

    def reject_request(
        self,
        *,
        request_id: int,
        current_user: User,
        note: str,
        action_params: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Reject the current workflow step for a request.

        Parameters
        ----------
        request_id:
            Target request id.
        current_user:
            Authenticated actor rejecting the request.
        note:
            Required rejection reason.
        action_params:
            Optional request-type-specific parameters.

        Returns
        -------
        dict
            Action-result payload.
        """
        return self.repository.reject_request(
            request_id=request_id,
            current_user=current_user,
            note=note,
            action_params=action_params,
        )

    def return_request_for_correction(
        self,
        *,
        request_id: int,
        current_user: User,
        note: str,
        action_params: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Return a request for correction.

        This is typically used when:
        - the request is not acceptable in its current state
        - the owner must revise data or documents
        - the request should be editable and resubmitted later

        Parameters
        ----------
        request_id:
            Target request id.
        current_user:
            Authenticated actor returning the request.
        note:
            Required explanation of needed corrections.
        action_params:
            Optional domain/context parameters.

        Returns
        -------
        dict
            Action-result payload.
        """
        return self.repository.return_request_for_correction(
            request_id=request_id,
            current_user=current_user,
            note=note,
            action_params=action_params,
        )

    def comment_on_request(
        self,
        *,
        request_id: int,
        current_user: User,
        note: str,
    ) -> Dict[str, Any]:
        """
        Add a non-terminal workflow comment to a request.

        Use cases
        ---------
        - reviewer notes
        - clarification comments
        - non-state-changing audit remarks

        Parameters
        ----------
        request_id:
            Target request id.
        current_user:
            Authenticated actor adding the comment.
        note:
            Comment body.

        Returns
        -------
        dict
            Action-result payload.
        """
        return self.repository.comment_on_request(
            request_id=request_id,
            current_user=current_user,
            note=note,
        )

    # =========================================================================
    # Forward / reassignment
    # =========================================================================

    def forward_request(
        self,
        *,
        request_id: int,
        current_user: User,
        target_user_id: Optional[int] = None,
        target_contributor_id: Optional[int] = None,
        note: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Forward / reassign a request at its current workflow step.

        Why this method exists
        ----------------------
        Some cooperative approval flows require the ability to manually direct
        an active step to another eligible actor instead of depending only on
        static step configuration.

        Validation handled by repository
        --------------------------------
        - request must be actionable
        - exactly one target must be provided
        - target must be eligible for the current step

        Parameters
        ----------
        request_id:
            Target request id.
        current_user:
            Authenticated actor performing the forwarding.
        target_user_id:
            Destination user id, when forwarding to a User actor.
        target_contributor_id:
            Destination contributor id, when forwarding to a Contributor actor.
        note:
            Optional explanation for reassignment.

        Returns
        -------
        dict
            Action-result payload.
        """
        return self.repository.forward_request(
            request_id=request_id,
            current_user=current_user,
            target_user_id=target_user_id,
            target_contributor_id=target_contributor_id,
            note=note,
        )

    # =========================================================================
    # Document operations
    # =========================================================================

    def attach_document(
        self,
        *,
        request_id: int,
        document_type: str,
        file_url: str,
        uploaded_by_user_id: Optional[int],
        file_name: Optional[str] = None,
        mime_type: Optional[str] = None,
    ):
        """
        Attach a document metadata record to a request.

        Important note
        --------------
        This method assumes physical upload/storage has already occurred and
        `file_url` points to the resolved stored document location.

        Parameters
        ----------
        request_id:
            Target request id.
        document_type:
            Logical document type.
        file_url:
            Stored file URL.
        uploaded_by_user_id:
            Actor uploading/attaching the document.
        file_name:
            Optional display/original file name.
        mime_type:
            Optional MIME type.

        Returns
        -------
        CooperativeRequestDocument
            The created document metadata record.
        """
        return self.repository.attach_document(
            request_id=request_id,
            document_type=document_type,
            file_url=file_url,
            uploaded_by_user_id=uploaded_by_user_id,
            file_name=file_name,
            mime_type=mime_type,
        )

    # =========================================================================
    # Aggregation / dashboard operations
    # =========================================================================

    def get_pending_requests_aggregation(
        self,
        *,
        program_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Return aggregation data for pending/in-review requests.

        Useful for:
        - approver dashboards
        - cooperative admin views
        - request monitoring pages

        Parameters
        ----------
        program_id:
            Optional program scope.

        Returns
        -------
        dict
            Aggregation payload grouped by request type, status, and workflow
            status.
        """
        return self.repository.get_pending_requests_aggregation(
            program_id=program_id
        )

    def get_owned_requests_aggregation(
        self,
        *,
        owner_user_id: Optional[int] = None,
        contributor_id: Optional[int] = None,
        program_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Return aggregation data for requests owned by a user or contributor.

        This is useful for:
        - "My Requests" dashboards
        - user self-service summary widgets
        - contributor portal overview pages

        Parameters
        ----------
        owner_user_id:
            Optional owner-user scope.
        contributor_id:
            Optional contributor scope.
        program_id:
            Optional program scope.

        Returns
        -------
        dict
            Aggregation payload grouped by request type and status.
        """
        return self.repository.get_owned_requests_aggregation(
            owner_user_id=owner_user_id,
            contributor_id=contributor_id,
            program_id=program_id,
        )

    def get_completed_requests_aggregation(
        self,
        *,
        program_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Return aggregation data for completed/approved requests.

        Parameters
        ----------
        program_id:
            Optional program scope.

        Returns
        -------
        dict
            Aggregation payload grouped by request type.
        """
        return self.repository.get_completed_requests_aggregation(
            program_id=program_id
        )

    def get_dashboard_status_counts(
        self,
        *,
        owner_user_id: Optional[int] = None,
        contributor_id: Optional[int] = None,
        program_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Return compact dashboard status counts.

        Typical labels produced
        -----------------------
        - Requests To Approve
        - My Draft Requests
        - Returned For Correction
        - Completed Requests

        Parameters
        ----------
        owner_user_id:
            Optional owner-user scope.
        contributor_id:
            Optional contributor scope.
        program_id:
            Optional program scope.

        Returns
        -------
        dict
            Dashboard count payload.
        """
        return self.repository.get_dashboard_status_counts(
            owner_user_id=owner_user_id,
            contributor_id=contributor_id,
            program_id=program_id,
        )
