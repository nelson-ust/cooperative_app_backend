# #repositories/cooperative_request_repository.py
# from __future__ import annotations

# """
# repositories/cooperative_request_repository.py

# Persistence repository for the Cooperative Request / Workflow Module.

# Purpose
# -------
# This repository centralizes all database-facing operations required for the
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
# - request documents upload / attachment persistence
# - action logging
# - workflow progress support queries
# - audit logging support

# Repository boundaries
# ---------------------
# This repository is intentionally limited to:
# - ORM reads
# - ORM writes
# - relationship-aware queries
# - aggregate helpers
# - workflow state persistence
# - action log persistence
# - document persistence

# This repository does NOT:
# - send emails
# - upload files to S3
# - make authorization decisions
# - enforce HTTP semantics
# - contain high-level workflow policy decisions

# Those responsibilities belong in the service and route layers.
# """

# import datetime
# from typing import Any, Dict, List, Optional, Sequence, Tuple

# from sqlalchemy import and_, func, or_, select
# from sqlalchemy.orm import Session, selectinload

# from app.models.all_models import (
#     ActionEnum,
#     AuditLog,
#     CooperativeApprovalAction,
#     CooperativeApprovalFlowScope,
#     CooperativeApprovalWorkflowStatus,
#     CooperativeContributor,
#     CooperativeRequest,
#     CooperativeRequestActionLog,
#     CooperativeRequestApprovalFlow,
#     CooperativeRequestApprovalStep,
#     CooperativeRequestApprovalStepAssignee,
#     CooperativeRequestDocument,
#     CooperativeRequestStatus,
#     CooperativeRequestType,
#     CooperativeRequestWorkflow,
#     Role,
#     User,
#     UserRoleAssociation,
# )


# class CooperativeRequestRepository:
#     """
#     Repository for cooperative request and workflow persistence.

#     Transaction design
#     ------------------
#     Repository methods generally flush and refresh ORM objects so they are
#     immediately available to the service layer, but do not commit by default.
#     The service layer should own transaction boundaries.
#     """

#     def __init__(self, db: Session) -> None:
#         """
#         Initialize the repository.

#         Args:
#             db: Active SQLAlchemy ORM session.
#         """
#         self.db = db

#     # =========================================================================
#     # INTERNAL HELPERS
#     # =========================================================================

#     @staticmethod
#     def _utcnow() -> datetime.datetime:
#         """
#         Return current UTC datetime.
#         """
#         return datetime.datetime.utcnow()

#     # =========================================================================
#     # PROGRAM / USER / CONTRIBUTOR HELPERS
#     # =========================================================================

#     def get_user_by_id(
#         self,
#         user_id: int,
#         *,
#         with_roles: bool = True,
#         with_contributor_profile: bool = True,
#     ) -> Optional[User]:
#         """
#         Fetch a user by ID.

#         Args:
#             user_id: User primary key.
#             with_roles: Whether to eager-load role links.
#             with_contributor_profile: Whether to eager-load contributor profile.

#         Returns:
#             User or None.
#         """
#         stmt = select(User)

#         options = []
#         if with_roles:
#             options.append(selectinload(User.role_links).selectinload(UserRoleAssociation.role))
#         if with_contributor_profile:
#             options.append(selectinload(User.contributor_profile))

#         if options:
#             stmt = stmt.options(*options)

#         stmt = stmt.where(User.id == user_id)
#         return self.db.execute(stmt).scalar_one_or_none()

#     def get_contributor_by_id(
#         self,
#         contributor_id: int,
#         *,
#         with_user: bool = True,
#     ) -> Optional[CooperativeContributor]:
#         """
#         Fetch a contributor by ID.

#         Args:
#             contributor_id: Contributor primary key.
#             with_user: Whether to eager-load linked user.

#         Returns:
#             Contributor or None.
#         """
#         stmt = select(CooperativeContributor)
#         if with_user:
#             stmt = stmt.options(selectinload(CooperativeContributor.user))
#         stmt = stmt.where(CooperativeContributor.id == contributor_id)
#         return self.db.execute(stmt).scalar_one_or_none()

#     def get_users_with_role_code(
#         self,
#         role_code: str,
#     ) -> List[User]:
#         """
#         Fetch users assigned to a given role code.

#         Args:
#             role_code: Role code such as FINANCIAL_SECRETARY.

#         Returns:
#             Matching users.
#         """
#         stmt = (
#             select(User)
#             .join(UserRoleAssociation, UserRoleAssociation.user_id == User.id)
#             .join(Role, Role.id == UserRoleAssociation.role_id)
#             .options(
#                 selectinload(User.role_links).selectinload(UserRoleAssociation.role),
#                 selectinload(User.contributor_profile),
#             )
#             .where(Role.code == role_code.strip().upper())
#             .order_by(User.id.asc())
#         )
#         return list(self.db.execute(stmt).scalars().unique().all())

#     # =========================================================================
#     # REQUEST CRUD / LOOKUP
#     # =========================================================================

#     def get_request_by_id(
#         self,
#         request_id: int,
#         *,
#         with_related: bool = True,
#     ) -> Optional[CooperativeRequest]:
#         """
#         Fetch a cooperative request by ID.

#         Args:
#             request_id: Request primary key.
#             with_related: Whether to eager-load related data.

#         Returns:
#             CooperativeRequest or None.
#         """
#         stmt = select(CooperativeRequest)

#         if with_related:
#             stmt = stmt.options(
#                 selectinload(CooperativeRequest.program),
#                 selectinload(CooperativeRequest.contributor).selectinload(CooperativeContributor.user),
#                 selectinload(CooperativeRequest.owner_user),
#                 selectinload(CooperativeRequest.submitted_by_user),
#                 selectinload(CooperativeRequest.workflow).selectinload(CooperativeRequestWorkflow.flow),
#                 selectinload(CooperativeRequest.workflow).selectinload(CooperativeRequestWorkflow.current_step),
#                 selectinload(CooperativeRequest.action_logs),
#                 selectinload(CooperativeRequest.documents),
#             )

#         stmt = stmt.where(CooperativeRequest.id == request_id)
#         return self.db.execute(stmt).scalar_one_or_none()

#     def get_request_by_request_no(
#         self,
#         request_no: str,
#         *,
#         with_related: bool = True,
#     ) -> Optional[CooperativeRequest]:
#         """
#         Fetch a cooperative request by request number.

#         Args:
#             request_no: Unique request number.
#             with_related: Whether to eager-load related data.

#         Returns:
#             CooperativeRequest or None.
#         """
#         stmt = select(CooperativeRequest)

#         if with_related:
#             stmt = stmt.options(
#                 selectinload(CooperativeRequest.program),
#                 selectinload(CooperativeRequest.contributor).selectinload(CooperativeContributor.user),
#                 selectinload(CooperativeRequest.owner_user),
#                 selectinload(CooperativeRequest.submitted_by_user),
#                 selectinload(CooperativeRequest.workflow).selectinload(CooperativeRequestWorkflow.flow),
#                 selectinload(CooperativeRequest.workflow).selectinload(CooperativeRequestWorkflow.current_step),
#                 selectinload(CooperativeRequest.action_logs),
#                 selectinload(CooperativeRequest.documents),
#             )

#         stmt = stmt.where(CooperativeRequest.request_no == request_no.strip())
#         return self.db.execute(stmt).scalar_one_or_none()

#     def list_requests(
#         self,
#         *,
#         program_id: Optional[int] = None,
#         request_type: Optional[CooperativeRequestType] = None,
#         status: Optional[CooperativeRequestStatus] = None,
#         contributor_id: Optional[int] = None,
#         owner_user_id: Optional[int] = None,
#         submitted_by_user_id: Optional[int] = None,
#         request_no: Optional[str] = None,
#         search: Optional[str] = None,
#         skip: int = 0,
#         limit: int = 100,
#     ) -> Tuple[int, List[CooperativeRequest]]:
#         """
#         List cooperative requests with optional filters.

#         Args:
#             program_id: Optional program filter.
#             request_type: Optional request type filter.
#             status: Optional request status filter.
#             contributor_id: Optional contributor filter.
#             owner_user_id: Optional owner filter.
#             submitted_by_user_id: Optional submitter filter.
#             request_no: Optional exact request number filter.
#             search: Optional text search across title/description.
#             skip: Pagination offset.
#             limit: Pagination limit.

#         Returns:
#             Tuple of (total_count, rows).
#         """
#         filters = []

#         if program_id is not None:
#             filters.append(CooperativeRequest.program_id == program_id)
#         if request_type is not None:
#             filters.append(CooperativeRequest.request_type == request_type)
#         if status is not None:
#             filters.append(CooperativeRequest.status == status)
#         if contributor_id is not None:
#             filters.append(CooperativeRequest.contributor_id == contributor_id)
#         if owner_user_id is not None:
#             filters.append(CooperativeRequest.owner_user_id == owner_user_id)
#         if submitted_by_user_id is not None:
#             filters.append(CooperativeRequest.submitted_by_user_id == submitted_by_user_id)
#         if request_no:
#             filters.append(CooperativeRequest.request_no == request_no.strip())
#         if search:
#             pattern = f"%{search.strip()}%"
#             filters.append(
#                 or_(
#                     CooperativeRequest.title.ilike(pattern),
#                     CooperativeRequest.description.ilike(pattern),
#                 )
#             )

#         count_stmt = select(func.count(CooperativeRequest.id))
#         if filters:
#             count_stmt = count_stmt.where(*filters)

#         total = self.db.execute(count_stmt).scalar_one()

#         stmt = (
#             select(CooperativeRequest)
#             .options(
#                 selectinload(CooperativeRequest.program),
#                 selectinload(CooperativeRequest.contributor).selectinload(CooperativeContributor.user),
#                 selectinload(CooperativeRequest.owner_user),
#                 selectinload(CooperativeRequest.submitted_by_user),
#                 selectinload(CooperativeRequest.workflow).selectinload(CooperativeRequestWorkflow.flow),
#                 selectinload(CooperativeRequest.workflow).selectinload(CooperativeRequestWorkflow.current_step),
#             )
#             .order_by(CooperativeRequest.id.desc())
#             .offset(skip)
#             .limit(limit)
#         )

#         if filters:
#             stmt = stmt.where(*filters)

#         rows = list(self.db.execute(stmt).scalars().unique().all())
#         return total, rows

#     def create_request(
#         self,
#         *,
#         program_id: int,
#         request_no: str,
#         request_type: CooperativeRequestType,
#         status: CooperativeRequestStatus = CooperativeRequestStatus.DRAFT,
#         title: Optional[str] = None,
#         description: Optional[str] = None,
#         contributor_id: Optional[int] = None,
#         owner_user_id: Optional[int] = None,
#         submitted_by_user_id: Optional[int] = None,
#         submitted_at: Optional[datetime.datetime] = None,
#         completed_at: Optional[datetime.datetime] = None,
#         cancelled_at: Optional[datetime.datetime] = None,
#     ) -> CooperativeRequest:
#         """
#         Create a cooperative request row.

#         Args:
#             program_id: Cooperative program ID.
#             request_no: Unique request number.
#             request_type: Business request type.
#             status: Initial request status.
#             title: Optional request title.
#             description: Optional request description.
#             contributor_id: Optional contributor owner.
#             owner_user_id: Optional internal owner user.
#             submitted_by_user_id: Optional submitter user.
#             submitted_at: Optional submission timestamp.
#             completed_at: Optional completion timestamp.
#             cancelled_at: Optional cancellation timestamp.

#         Returns:
#             Newly created request row.
#         """
#         row = CooperativeRequest(
#             program_id=program_id,
#             request_no=request_no.strip(),
#             request_type=request_type,
#             status=status,
#             title=title,
#             description=description,
#             contributor_id=contributor_id,
#             owner_user_id=owner_user_id,
#             submitted_by_user_id=submitted_by_user_id,
#             submitted_at=submitted_at,
#             completed_at=completed_at,
#             cancelled_at=cancelled_at,
#         )
#         self.db.add(row)
#         self.db.flush()
#         self.db.refresh(row)
#         return row

#     def update_request(
#         self,
#         request: CooperativeRequest,
#         *,
#         status: Optional[CooperativeRequestStatus] = None,
#         title: Optional[str] = None,
#         description: Optional[str] = None,
#         contributor_id: Optional[int] = None,
#         owner_user_id: Optional[int] = None,
#         submitted_by_user_id: Optional[int] = None,
#         submitted_at: Optional[datetime.datetime] = None,
#         completed_at: Optional[datetime.datetime] = None,
#         cancelled_at: Optional[datetime.datetime] = None,
#     ) -> CooperativeRequest:
#         """
#         Update mutable request fields.

#         Args:
#             request: Existing request ORM instance.
#             status: Optional new status.
#             title: Optional new title.
#             description: Optional new description.
#             contributor_id: Optional new contributor owner.
#             owner_user_id: Optional new owner user.
#             submitted_by_user_id: Optional new submitter.
#             submitted_at: Optional submission timestamp.
#             completed_at: Optional completion timestamp.
#             cancelled_at: Optional cancellation timestamp.

#         Returns:
#             Updated request row.
#         """
#         if status is not None:
#             request.status = status
#         if title is not None:
#             request.title = title
#         if description is not None:
#             request.description = description
#         if contributor_id is not None:
#             request.contributor_id = contributor_id
#         if owner_user_id is not None:
#             request.owner_user_id = owner_user_id
#         if submitted_by_user_id is not None:
#             request.submitted_by_user_id = submitted_by_user_id
#         if submitted_at is not None:
#             request.submitted_at = submitted_at
#         if completed_at is not None:
#             request.completed_at = completed_at
#         if cancelled_at is not None:
#             request.cancelled_at = cancelled_at

#         self.db.flush()
#         self.db.refresh(request)
#         return request

#     # =========================================================================
#     # APPROVAL FLOW LOOKUP / CRUD
#     # =========================================================================

#     def get_flow_by_id(
#         self,
#         flow_id: int,
#         *,
#         with_steps: bool = True,
#     ) -> Optional[CooperativeRequestApprovalFlow]:
#         """
#         Fetch an approval flow by ID.

#         Args:
#             flow_id: Flow primary key.
#             with_steps: Whether to eager-load steps and assignees.

#         Returns:
#             Approval flow or None.
#         """
#         stmt = select(CooperativeRequestApprovalFlow)

#         if with_steps:
#             stmt = stmt.options(
#                 selectinload(CooperativeRequestApprovalFlow.steps).selectinload(
#                     CooperativeRequestApprovalStep.assignees
#                 )
#             )

#         stmt = stmt.where(CooperativeRequestApprovalFlow.id == flow_id)
#         return self.db.execute(stmt).scalar_one_or_none()

#     def list_flows(
#         self,
#         *,
#         program_id: Optional[int] = None,
#         scope: Optional[CooperativeApprovalFlowScope] = None,
#         request_type: Optional[CooperativeRequestType] = None,
#         is_default: Optional[bool] = None,
#         skip: int = 0,
#         limit: int = 100,
#     ) -> Tuple[int, List[CooperativeRequestApprovalFlow]]:
#         """
#         List approval flows with optional filters.

#         Args:
#             program_id: Optional program filter.
#             scope: Optional flow scope filter.
#             request_type: Optional request type filter.
#             is_default: Optional default-flow filter.
#             skip: Pagination offset.
#             limit: Pagination limit.

#         Returns:
#             Tuple of (total_count, rows).
#         """
#         filters = []

#         if program_id is not None:
#             filters.append(CooperativeRequestApprovalFlow.program_id == program_id)
#         if scope is not None:
#             filters.append(CooperativeRequestApprovalFlow.scope == scope)
#         if request_type is not None:
#             filters.append(CooperativeRequestApprovalFlow.request_type == request_type)
#         if is_default is not None:
#             filters.append(CooperativeRequestApprovalFlow.is_default.is_(is_default))

#         count_stmt = select(func.count(CooperativeRequestApprovalFlow.id))
#         if filters:
#             count_stmt = count_stmt.where(*filters)

#         total = self.db.execute(count_stmt).scalar_one()

#         stmt = (
#             select(CooperativeRequestApprovalFlow)
#             .options(
#                 selectinload(CooperativeRequestApprovalFlow.steps).selectinload(
#                     CooperativeRequestApprovalStep.assignees
#                 )
#             )
#             .order_by(
#                 CooperativeRequestApprovalFlow.program_id.asc(),
#                 CooperativeRequestApprovalFlow.name.asc(),
#                 CooperativeRequestApprovalFlow.version.desc(),
#             )
#             .offset(skip)
#             .limit(limit)
#         )

#         if filters:
#             stmt = stmt.where(*filters)

#         rows = list(self.db.execute(stmt).scalars().unique().all())
#         return total, rows

#     def find_default_flow_for_request_type(
#         self,
#         *,
#         program_id: int,
#         request_type: CooperativeRequestType,
#     ) -> Optional[CooperativeRequestApprovalFlow]:
#         """
#         Find the default approval flow for a request type.

#         Preference order:
#         1. default flow with matching request_type
#         2. most recent matching request_type flow if no default exists

#         Args:
#             program_id: Cooperative program ID.
#             request_type: Request type.

#         Returns:
#             Matching flow or None.
#         """
#         stmt = (
#             select(CooperativeRequestApprovalFlow)
#             .options(
#                 selectinload(CooperativeRequestApprovalFlow.steps).selectinload(
#                     CooperativeRequestApprovalStep.assignees
#                 )
#             )
#             .where(
#                 CooperativeRequestApprovalFlow.program_id == program_id,
#                 CooperativeRequestApprovalFlow.request_type == request_type,
#                 CooperativeRequestApprovalFlow.scope == CooperativeApprovalFlowScope.REQUEST_TYPE,
#             )
#             .order_by(
#                 CooperativeRequestApprovalFlow.is_default.desc(),
#                 CooperativeRequestApprovalFlow.version.desc(),
#                 CooperativeRequestApprovalFlow.id.desc(),
#             )
#         )
#         return self.db.execute(stmt).scalars().unique().first()

#     def create_flow(
#         self,
#         *,
#         program_id: int,
#         name: str,
#         version: int = 1,
#         is_default: bool = False,
#         scope: CooperativeApprovalFlowScope,
#         request_type: Optional[CooperativeRequestType] = None,
#     ) -> CooperativeRequestApprovalFlow:
#         """
#         Create an approval flow.

#         Args:
#             program_id: Cooperative program ID.
#             name: Flow name.
#             version: Flow version.
#             is_default: Whether flow is default.
#             scope: Flow scope.
#             request_type: Optional request type for scoped flows.

#         Returns:
#             Newly created flow.
#         """
#         row = CooperativeRequestApprovalFlow(
#             program_id=program_id,
#             name=name.strip(),
#             version=version,
#             is_default=is_default,
#             scope=scope,
#             request_type=request_type,
#         )
#         self.db.add(row)
#         self.db.flush()
#         self.db.refresh(row)
#         return row

#     def create_flow_step(
#         self,
#         *,
#         flow_id: int,
#         step_order: int,
#         name: str,
#         role: Any,
#         min_approvals: int = 1,
#         require_all: bool = False,
#         is_final: bool = False,
#         is_optional: bool = False,
#         condition_json: Optional[dict] = None,
#     ) -> CooperativeRequestApprovalStep:
#         """
#         Create an approval step.

#         Args:
#             flow_id: Parent flow ID.
#             step_order: Step order.
#             name: Step name.
#             role: Approval step role enum value.
#             min_approvals: Minimum approvals required.
#             require_all: Whether all assignees must approve.
#             is_final: Whether this is the final step.
#             is_optional: Whether step is optional.
#             condition_json: Optional conditional metadata.

#         Returns:
#             Newly created step.
#         """
#         row = CooperativeRequestApprovalStep(
#             flow_id=flow_id,
#             step_order=step_order,
#             name=name.strip(),
#             role=role,
#             min_approvals=min_approvals,
#             require_all=require_all,
#             is_final=is_final,
#             is_optional=is_optional,
#             condition_json=condition_json,
#         )
#         self.db.add(row)
#         self.db.flush()
#         self.db.refresh(row)
#         return row

#     def create_step_assignee(
#         self,
#         *,
#         step_id: int,
#         user_id: Optional[int] = None,
#         contributor_id: Optional[int] = None,
#     ) -> CooperativeRequestApprovalStepAssignee:
#         """
#         Create a step assignee row.

#         Args:
#             step_id: Parent step ID.
#             user_id: Optional assigned user.
#             contributor_id: Optional assigned contributor.

#         Returns:
#             Newly created assignee row.
#         """
#         row = CooperativeRequestApprovalStepAssignee(
#             step_id=step_id,
#             user_id=user_id,
#             contributor_id=contributor_id,
#         )
#         self.db.add(row)
#         self.db.flush()
#         self.db.refresh(row)
#         return row

#     def list_steps_for_flow(
#         self,
#         flow_id: int,
#     ) -> List[CooperativeRequestApprovalStep]:
#         """
#         List steps for an approval flow.

#         Args:
#             flow_id: Flow primary key.

#         Returns:
#             Ordered list of steps.
#         """
#         stmt = (
#             select(CooperativeRequestApprovalStep)
#             .options(
#                 selectinload(CooperativeRequestApprovalStep.assignees)
#             )
#             .where(CooperativeRequestApprovalStep.flow_id == flow_id)
#             .order_by(CooperativeRequestApprovalStep.step_order.asc())
#         )
#         return list(self.db.execute(stmt).scalars().unique().all())

#     def get_step_by_id(
#         self,
#         step_id: int,
#         *,
#         with_assignees: bool = True,
#     ) -> Optional[CooperativeRequestApprovalStep]:
#         """
#         Fetch a step by ID.

#         Args:
#             step_id: Step primary key.
#             with_assignees: Whether to eager-load assignees.

#         Returns:
#             Step or None.
#         """
#         stmt = select(CooperativeRequestApprovalStep)

#         if with_assignees:
#             stmt = stmt.options(
#                 selectinload(CooperativeRequestApprovalStep.assignees)
#             )

#         stmt = stmt.where(CooperativeRequestApprovalStep.id == step_id)
#         return self.db.execute(stmt).scalar_one_or_none()

#     def get_first_step_for_flow(
#         self,
#         flow_id: int,
#     ) -> Optional[CooperativeRequestApprovalStep]:
#         """
#         Fetch the first step of a flow.

#         Args:
#             flow_id: Flow primary key.

#         Returns:
#             First step or None.
#         """
#         stmt = (
#             select(CooperativeRequestApprovalStep)
#             .options(selectinload(CooperativeRequestApprovalStep.assignees))
#             .where(CooperativeRequestApprovalStep.flow_id == flow_id)
#             .order_by(CooperativeRequestApprovalStep.step_order.asc())
#             .limit(1)
#         )
#         return self.db.execute(stmt).scalar_one_or_none()

#     def get_next_step_in_flow(
#         self,
#         *,
#         flow_id: int,
#         current_step_order: int,
#     ) -> Optional[CooperativeRequestApprovalStep]:
#         """
#         Fetch the next step after the current step order.

#         Args:
#             flow_id: Flow primary key.
#             current_step_order: Current step order.

#         Returns:
#             Next step or None.
#         """
#         stmt = (
#             select(CooperativeRequestApprovalStep)
#             .options(selectinload(CooperativeRequestApprovalStep.assignees))
#             .where(
#                 CooperativeRequestApprovalStep.flow_id == flow_id,
#                 CooperativeRequestApprovalStep.step_order > current_step_order,
#             )
#             .order_by(CooperativeRequestApprovalStep.step_order.asc())
#             .limit(1)
#         )
#         return self.db.execute(stmt).scalar_one_or_none()

#     # =========================================================================
#     # WORKFLOW CRUD / LOOKUP / CURRENT STEP HANDLING
#     # =========================================================================

#     def get_workflow_by_id(
#         self,
#         workflow_id: int,
#         *,
#         with_related: bool = True,
#     ) -> Optional[CooperativeRequestWorkflow]:
#         """
#         Fetch a workflow by ID.

#         Args:
#             workflow_id: Workflow primary key.
#             with_related: Whether to eager-load related entities.

#         Returns:
#             Workflow or None.
#         """
#         stmt = select(CooperativeRequestWorkflow)

#         if with_related:
#             stmt = stmt.options(
#                 selectinload(CooperativeRequestWorkflow.request),
#                 selectinload(CooperativeRequestWorkflow.flow).selectinload(
#                     CooperativeRequestApprovalFlow.steps
#                 ).selectinload(CooperativeRequestApprovalStep.assignees),
#                 selectinload(CooperativeRequestWorkflow.current_step).selectinload(
#                     CooperativeRequestApprovalStep.assignees
#                 ),
#             )

#         stmt = stmt.where(CooperativeRequestWorkflow.id == workflow_id)
#         return self.db.execute(stmt).scalar_one_or_none()

#     def get_workflow_by_request_id(
#         self,
#         request_id: int,
#         *,
#         with_related: bool = True,
#     ) -> Optional[CooperativeRequestWorkflow]:
#         """
#         Fetch workflow by request ID.

#         Args:
#             request_id: Request primary key.
#             with_related: Whether to eager-load related entities.

#         Returns:
#             Workflow or None.
#         """
#         stmt = select(CooperativeRequestWorkflow)

#         if with_related:
#             stmt = stmt.options(
#                 selectinload(CooperativeRequestWorkflow.request),
#                 selectinload(CooperativeRequestWorkflow.flow).selectinload(
#                     CooperativeRequestApprovalFlow.steps
#                 ).selectinload(CooperativeRequestApprovalStep.assignees),
#                 selectinload(CooperativeRequestWorkflow.current_step).selectinload(
#                     CooperativeRequestApprovalStep.assignees
#                 ),
#             )

#         stmt = stmt.where(CooperativeRequestWorkflow.request_id == request_id)
#         return self.db.execute(stmt).scalar_one_or_none()

#     def create_workflow(
#         self,
#         *,
#         program_id: int,
#         request_id: int,
#         flow_id: Optional[int],
#         current_step_id: Optional[int],
#         status: CooperativeApprovalWorkflowStatus = CooperativeApprovalWorkflowStatus.DRAFT,
#         submitted_at: Optional[datetime.datetime] = None,
#         completed_at: Optional[datetime.datetime] = None,
#     ) -> CooperativeRequestWorkflow:
#         """
#         Create a workflow row.

#         Args:
#             program_id: Cooperative program ID.
#             request_id: Request primary key.
#             flow_id: Optional flow ID.
#             current_step_id: Optional current step ID.
#             status: Workflow status.
#             submitted_at: Optional submission timestamp.
#             completed_at: Optional completion timestamp.

#         Returns:
#             Newly created workflow row.
#         """
#         row = CooperativeRequestWorkflow(
#             program_id=program_id,
#             request_id=request_id,
#             flow_id=flow_id,
#             current_step_id=current_step_id,
#             status=status,
#             submitted_at=submitted_at,
#             completed_at=completed_at,
#         )
#         self.db.add(row)
#         self.db.flush()
#         self.db.refresh(row)
#         return row

#     def update_workflow(
#         self,
#         workflow: CooperativeRequestWorkflow,
#         *,
#         flow_id: Optional[int] = None,
#         current_step_id: Optional[int] = None,
#         status: Optional[CooperativeApprovalWorkflowStatus] = None,
#         submitted_at: Optional[datetime.datetime] = None,
#         completed_at: Optional[datetime.datetime] = None,
#     ) -> CooperativeRequestWorkflow:
#         """
#         Update mutable workflow fields.

#         Args:
#             workflow: Existing workflow instance.
#             flow_id: Optional new flow ID.
#             current_step_id: Optional new current step ID.
#             status: Optional new workflow status.
#             submitted_at: Optional submission timestamp.
#             completed_at: Optional completion timestamp.

#         Returns:
#             Updated workflow row.
#         """
#         if flow_id is not None:
#             workflow.flow_id = flow_id
#         if current_step_id is not None:
#             workflow.current_step_id = current_step_id
#         if status is not None:
#             workflow.status = status
#         if submitted_at is not None:
#             workflow.submitted_at = submitted_at
#         if completed_at is not None:
#             workflow.completed_at = completed_at

#         self.db.flush()
#         self.db.refresh(workflow)
#         return workflow

#     def set_workflow_current_step(
#         self,
#         workflow: CooperativeRequestWorkflow,
#         current_step_id: Optional[int],
#     ) -> CooperativeRequestWorkflow:
#         """
#         Update only the workflow current step.

#         Args:
#             workflow: Existing workflow instance.
#             current_step_id: New current step ID or None.

#         Returns:
#             Updated workflow row.
#         """
#         workflow.current_step_id = current_step_id
#         self.db.flush()
#         self.db.refresh(workflow)
#         return workflow

#     def get_current_step_for_request(
#         self,
#         request_id: int,
#     ) -> Optional[CooperativeRequestApprovalStep]:
#         """
#         Resolve the current step for a request from its workflow.

#         Args:
#             request_id: Request primary key.

#         Returns:
#             Current step or None.
#         """
#         workflow = self.get_workflow_by_request_id(request_id, with_related=False)
#         if workflow is None or workflow.current_step_id is None:
#             return None
#         return self.get_step_by_id(workflow.current_step_id, with_assignees=True)

#     # =========================================================================
#     # ASSIGNEE RESOLUTION HELPERS
#     # =========================================================================

#     def list_step_assignees(
#         self,
#         step_id: int,
#     ) -> List[CooperativeRequestApprovalStepAssignee]:
#         """
#         List explicit assignee rows for a step.

#         Args:
#             step_id: Approval step ID.

#         Returns:
#             Assignee rows.
#         """
#         stmt = (
#             select(CooperativeRequestApprovalStepAssignee)
#             .options(
#                 selectinload(CooperativeRequestApprovalStepAssignee.user),
#                 selectinload(CooperativeRequestApprovalStepAssignee.contributor).selectinload(
#                     CooperativeContributor.user
#                 ),
#             )
#             .where(CooperativeRequestApprovalStepAssignee.step_id == step_id)
#             .order_by(CooperativeRequestApprovalStepAssignee.id.asc())
#         )
#         return list(self.db.execute(stmt).scalars().unique().all())

#     def delete_step_assignees(
#         self,
#         step_id: int,
#     ) -> int:
#         """
#         Delete all explicit assignee rows for a step.

#         Args:
#             step_id: Approval step ID.

#         Returns:
#             Number of deleted rows.
#         """
#         rows = self.list_step_assignees(step_id)
#         count = len(rows)
#         for row in rows:
#             self.db.delete(row)
#         self.db.flush()
#         return count

#     def replace_step_assignees(
#         self,
#         *,
#         step_id: int,
#         assignees: Sequence[Dict[str, Optional[int]]],
#     ) -> List[CooperativeRequestApprovalStepAssignee]:
#         """
#         Replace a step's assignees.

#         Args:
#             step_id: Step primary key.
#             assignees: Sequence of actor dictionaries with `user_id` or `contributor_id`.

#         Returns:
#             Newly created assignee rows.
#         """
#         self.delete_step_assignees(step_id)

#         created: List[CooperativeRequestApprovalStepAssignee] = []
#         for item in assignees:
#             row = self.create_step_assignee(
#                 step_id=step_id,
#                 user_id=item.get("user_id"),
#                 contributor_id=item.get("contributor_id"),
#             )
#             created.append(row)

#         return created

#     # =========================================================================
#     # REQUEST ACTION LOGGING
#     # =========================================================================

#     def create_request_action_log(
#         self,
#         *,
#         request_id: int,
#         workflow_id: Optional[int],
#         step_id: Optional[int],
#         action: CooperativeApprovalAction,
#         note: Optional[str],
#         from_status: Optional[CooperativeRequestStatus],
#         to_status: Optional[CooperativeRequestStatus],
#         acted_by_user_id: Optional[int],
#         acted_by_contributor_id: Optional[int],
#         acted_at: Optional[datetime.datetime] = None,
#     ) -> CooperativeRequestActionLog:
#         """
#         Create a request action log entry.

#         Args:
#             request_id: Request primary key.
#             workflow_id: Optional workflow ID.
#             step_id: Optional step ID.
#             action: Workflow action performed.
#             note: Optional note/comment.
#             from_status: Previous request status.
#             to_status: New request status.
#             acted_by_user_id: Optional acting user.
#             acted_by_contributor_id: Optional acting contributor.
#             acted_at: Optional action timestamp.

#         Returns:
#             Newly created action log row.
#         """
#         row = CooperativeRequestActionLog(
#             request_id=request_id,
#             workflow_id=workflow_id,
#             step_id=step_id,
#             action=action,
#             note=note,
#             from_status=from_status,
#             to_status=to_status,
#             acted_by_user_id=acted_by_user_id,
#             acted_by_contributor_id=acted_by_contributor_id,
#             acted_at=acted_at or self._utcnow(),
#         )
#         self.db.add(row)
#         self.db.flush()
#         self.db.refresh(row)
#         return row

#     def list_request_action_logs(
#         self,
#         *,
#         request_id: int,
#         skip: int = 0,
#         limit: int = 200,
#     ) -> Tuple[int, List[CooperativeRequestActionLog]]:
#         """
#         List action logs for a request.

#         Args:
#             request_id: Request primary key.
#             skip: Pagination offset.
#             limit: Pagination limit.

#         Returns:
#             Tuple of (total_count, rows).
#         """
#         count_stmt = select(func.count(CooperativeRequestActionLog.id)).where(
#             CooperativeRequestActionLog.request_id == request_id
#         )
#         total = self.db.execute(count_stmt).scalar_one()

#         stmt = (
#             select(CooperativeRequestActionLog)
#             .options(
#                 selectinload(CooperativeRequestActionLog.workflow),
#                 selectinload(CooperativeRequestActionLog.step),
#                 selectinload(CooperativeRequestActionLog.acted_by_user),
#                 selectinload(CooperativeRequestActionLog.acted_by_contributor).selectinload(
#                     CooperativeContributor.user
#                 ),
#             )
#             .where(CooperativeRequestActionLog.request_id == request_id)
#             .order_by(CooperativeRequestActionLog.acted_at.asc(), CooperativeRequestActionLog.id.asc())
#             .offset(skip)
#             .limit(limit)
#         )
#         rows = list(self.db.execute(stmt).scalars().unique().all())
#         return total, rows

#     def list_step_action_logs(
#         self,
#         *,
#         request_id: int,
#         step_id: int,
#     ) -> List[CooperativeRequestActionLog]:
#         """
#         List action logs for a specific request step.

#         Args:
#             request_id: Request primary key.
#             step_id: Approval step ID.

#         Returns:
#             Matching action logs.
#         """
#         stmt = (
#             select(CooperativeRequestActionLog)
#             .options(
#                 selectinload(CooperativeRequestActionLog.acted_by_user),
#                 selectinload(CooperativeRequestActionLog.acted_by_contributor).selectinload(
#                     CooperativeContributor.user
#                 ),
#             )
#             .where(
#                 CooperativeRequestActionLog.request_id == request_id,
#                 CooperativeRequestActionLog.step_id == step_id,
#             )
#             .order_by(CooperativeRequestActionLog.acted_at.asc(), CooperativeRequestActionLog.id.asc())
#         )
#         return list(self.db.execute(stmt).scalars().unique().all())

#     def count_approvals_for_step(
#         self,
#         *,
#         request_id: int,
#         step_id: int,
#     ) -> int:
#         """
#         Count APPROVE actions for a request step.

#         Args:
#             request_id: Request primary key.
#             step_id: Approval step ID.

#         Returns:
#             Number of approval actions recorded for the step.
#         """
#         stmt = select(func.count(CooperativeRequestActionLog.id)).where(
#             CooperativeRequestActionLog.request_id == request_id,
#             CooperativeRequestActionLog.step_id == step_id,
#             CooperativeRequestActionLog.action == CooperativeApprovalAction.APPROVE,
#         )
#         return int(self.db.execute(stmt).scalar_one() or 0)

#     def has_actor_approved_step(
#         self,
#         *,
#         request_id: int,
#         step_id: int,
#         acted_by_user_id: Optional[int] = None,
#         acted_by_contributor_id: Optional[int] = None,
#     ) -> bool:
#         """
#         Check whether an actor has already approved a step.

#         Args:
#             request_id: Request primary key.
#             step_id: Approval step ID.
#             acted_by_user_id: Optional acting user.
#             acted_by_contributor_id: Optional acting contributor.

#         Returns:
#             True if the actor already approved the step, else False.
#         """
#         stmt = select(func.count(CooperativeRequestActionLog.id)).where(
#             CooperativeRequestActionLog.request_id == request_id,
#             CooperativeRequestActionLog.step_id == step_id,
#             CooperativeRequestActionLog.action == CooperativeApprovalAction.APPROVE,
#         )

#         if acted_by_user_id is not None:
#             stmt = stmt.where(CooperativeRequestActionLog.acted_by_user_id == acted_by_user_id)
#         elif acted_by_contributor_id is not None:
#             stmt = stmt.where(
#                 CooperativeRequestActionLog.acted_by_contributor_id == acted_by_contributor_id
#             )
#         else:
#             return False

#         count = self.db.execute(stmt).scalar_one()
#         return bool(count)

#     # =========================================================================
#     # DOCUMENT PERSISTENCE
#     # =========================================================================

#     def create_request_document(
#         self,
#         *,
#         request_id: int,
#         document_type: str,
#         file_name: Optional[str],
#         file_url: str,
#         mime_type: Optional[str],
#         uploaded_by_user_id: Optional[int],
#     ) -> CooperativeRequestDocument:
#         """
#         Create a request document attachment row.

#         Args:
#             request_id: Request primary key.
#             document_type: Business document type label.
#             file_name: Optional original filename.
#             file_url: Stored file URL or object reference.
#             mime_type: Optional MIME type.
#             uploaded_by_user_id: Optional uploader user ID.

#         Returns:
#             Newly created document row.
#         """
#         row = CooperativeRequestDocument(
#             request_id=request_id,
#             document_type=document_type.strip(),
#             file_name=file_name,
#             file_url=file_url.strip(),
#             mime_type=mime_type,
#             uploaded_by_user_id=uploaded_by_user_id,
#         )
#         self.db.add(row)
#         self.db.flush()
#         self.db.refresh(row)
#         return row

#     def get_request_document_by_id(
#         self,
#         document_id: int,
#     ) -> Optional[CooperativeRequestDocument]:
#         """
#         Fetch a request document by ID.

#         Args:
#             document_id: Document primary key.

#         Returns:
#             Document or None.
#         """
#         stmt = (
#             select(CooperativeRequestDocument)
#             .options(selectinload(CooperativeRequestDocument.uploaded_by_user))
#             .where(CooperativeRequestDocument.id == document_id)
#         )
#         return self.db.execute(stmt).scalar_one_or_none()

#     def list_request_documents(
#         self,
#         *,
#         request_id: int,
#         skip: int = 0,
#         limit: int = 200,
#     ) -> Tuple[int, List[CooperativeRequestDocument]]:
#         """
#         List documents attached to a request.

#         Args:
#             request_id: Request primary key.
#             skip: Pagination offset.
#             limit: Pagination limit.

#         Returns:
#             Tuple of (total_count, rows).
#         """
#         count_stmt = select(func.count(CooperativeRequestDocument.id)).where(
#             CooperativeRequestDocument.request_id == request_id
#         )
#         total = self.db.execute(count_stmt).scalar_one()

#         stmt = (
#             select(CooperativeRequestDocument)
#             .options(selectinload(CooperativeRequestDocument.uploaded_by_user))
#             .where(CooperativeRequestDocument.request_id == request_id)
#             .order_by(CooperativeRequestDocument.id.desc())
#             .offset(skip)
#             .limit(limit)
#         )
#         rows = list(self.db.execute(stmt).scalars().unique().all())
#         return total, rows

#     # =========================================================================
#     # WORKFLOW PROGRESS SUPPORT HELPERS
#     # =========================================================================

#     def get_request_detail_bundle(
#         self,
#         request_id: int,
#     ) -> Dict[str, Any]:
#         """
#         Fetch a full request detail bundle.

#         This is a convenience query for service-layer detail endpoints.

#         Args:
#             request_id: Request primary key.

#         Returns:
#             Dictionary containing request, workflow, flow, current_step,
#             action_logs, and documents.
#         """
#         request = self.get_request_by_id(request_id, with_related=True)
#         if request is None:
#             return {
#                 "request": None,
#                 "workflow": None,
#                 "flow": None,
#                 "current_step": None,
#                 "documents": [],
#                 "action_logs": [],
#             }

#         workflow = self.get_workflow_by_request_id(request_id, with_related=True)
#         flow = workflow.flow if workflow else None
#         current_step = workflow.current_step if workflow else None

#         _, documents = self.list_request_documents(request_id=request_id, skip=0, limit=1000)
#         _, action_logs = self.list_request_action_logs(request_id=request_id, skip=0, limit=1000)

#         return {
#             "request": request,
#             "workflow": workflow,
#             "flow": flow,
#             "current_step": current_step,
#             "documents": documents,
#             "action_logs": action_logs,
#         }

#     def build_workflow_progress_data(
#         self,
#         request_id: int,
#     ) -> Dict[str, Any]:
#         """
#         Build raw workflow progress data for a request.

#         This helper assembles the underlying data needed by service-layer
#         workflow progress endpoints.

#         Args:
#             request_id: Request primary key.

#         Returns:
#             Dictionary with:
#             - request
#             - workflow
#             - flow
#             - current_step
#             - steps
#             - approval_counts_by_step
#             - acted_step_ids
#         """
#         request = self.get_request_by_id(request_id, with_related=True)
#         if request is None:
#             return {
#                 "request": None,
#                 "workflow": None,
#                 "flow": None,
#                 "current_step": None,
#                 "steps": [],
#                 "approval_counts_by_step": {},
#                 "acted_step_ids": set(),
#             }

#         workflow = self.get_workflow_by_request_id(request_id, with_related=True)
#         flow = workflow.flow if workflow else None
#         current_step = workflow.current_step if workflow else None
#         steps = self.list_steps_for_flow(flow.id) if flow else []

#         logs = self.list_request_action_logs(request_id=request_id, skip=0, limit=5000)[1]

#         approval_counts_by_step: Dict[int, int] = {}
#         acted_step_ids = set()

#         for log in logs:
#             if log.step_id is not None:
#                 acted_step_ids.add(log.step_id)
#                 if log.action == CooperativeApprovalAction.APPROVE:
#                     approval_counts_by_step[log.step_id] = (
#                         approval_counts_by_step.get(log.step_id, 0) + 1
#                     )

#         return {
#             "request": request,
#             "workflow": workflow,
#             "flow": flow,
#             "current_step": current_step,
#             "steps": steps,
#             "approval_counts_by_step": approval_counts_by_step,
#             "acted_step_ids": acted_step_ids,
#         }

#     # =========================================================================
#     # AUDIT LOG SUPPORT
#     # =========================================================================

#     def create_audit_log(
#         self,
#         *,
#         user_id: Optional[int],
#         action: ActionEnum,
#         model: str,
#         model_id: int,
#         changes: Optional[str],
#     ) -> AuditLog:
#         """
#         Create an audit log record.

#         Args:
#             user_id: Optional actor user ID.
#             action: Audit action.
#             model: Model/table label.
#             model_id: Source record ID.
#             changes: Optional serialized change payload.

#         Returns:
#             Newly created audit log row.
#         """
#         row = AuditLog(
#             user_id=user_id,
#             action=action,
#             model=model,
#             model_id=model_id,
#             changes=changes,
#         )
#         self.db.add(row)
#         self.db.flush()
#         self.db.refresh(row)
#         return row

#     # =========================================================================
#     # SESSION / TRANSACTION HELPERS
#     # =========================================================================

#     def flush(self) -> None:
#         """
#         Flush pending ORM changes.
#         """
#         self.db.flush()

#     def refresh(self, instance: Any) -> None:
#         """
#         Refresh an ORM instance.

#         Args:
#             instance: ORM object to refresh.
#         """
#         self.db.refresh(instance)

#     def commit(self) -> None:
#         """
#         Commit the current transaction.
#         """
#         self.db.commit()

#     def rollback(self) -> None:
#         """
#         Roll back the current transaction.
#         """
#         self.db.rollback()






from __future__ import annotations

"""
repositories/cooperative_request_repository.py

Generic repository for Cooperative Request workflow operations.

Purpose
-------
This repository provides a single, reusable approval/review orchestration layer
for all cooperative request types backed by the shared workflow subsystem.

Supported generic request types
-------------------------------
- LOAN
- WITHDRAWAL
- EXPENSE
- CONTRIBUTION_ADJUSTMENT

Core responsibilities
---------------------
This repository is intentionally request-centric rather than domain-centric.
Its responsibilities include:

1. Retrieving and listing cooperative requests.
2. Loading linked workflow, step, action history, and documents.
3. Resolving the linked domain object for a request.
4. Building rich approval details for UI/API consumers.
5. Executing generic workflow actions:
   - submit
   - approve
   - reject
   - return for correction
   - comment
   - forward / assign
6. Resolving eligible actors for the current or next workflow step.
7. Returning aggregation summaries for pending, owned, and completed requests.

Relationship with domain-specific repositories
----------------------------------------------
This repository is NOT meant to replace domain repositories such as:
- cooperative_loan_repository.py
- cooperative_withdrawal_repository.py
- cooperative_expense_repository.py

Instead, this repository serves as the shared approval-engine access layer for
generic workflow handling.

Domain repositories remain responsible for:
- domain creation/update rules
- domain-specific validation
- post-approval business operations
- domain-side effects

This repository is best used when you want to operate directly on the generic
CooperativeRequest record and its workflow state.

Design notes
------------
- Approval-flow routing is generic.
- Actor resolution supports both users and contributors.
- Request detail payloads are generic but can include domain-specific data.
- Forwarding is modeled as reassignment to an eligible actor for the current step.
- Aggregations are query-friendly and dashboard-oriented.

Implementation note
-------------------
This file assumes your project includes:
- `utils/cooperative_workflow_utils.py`
with functions similar to:
    submit_request_to_workflow(...)
    approve_current_step(...)
    reject_current_step(...)
    return_current_step_for_correction(...)
    add_workflow_comment(...)
    assert_request_is_actionable(...)
    build_cooperative_approval_details(...)
    WorkflowActor

If your utility uses slightly different names/signatures, adjust those imports
accordingly.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import func, or_
from sqlalchemy.orm import Session, joinedload, selectinload

from app.models.all_models import (
    CooperativeApprovalAction,
    CooperativeApprovalFlowScope,
    CooperativeApprovalStepRole,
    CooperativeApprovalWorkflowStatus,
    CooperativeContributor,
    CooperativeExpense,
    CooperativeRequest,
    CooperativeRequestActionLog,
    CooperativeRequestApprovalFlow,
    CooperativeRequestApprovalStep,
    CooperativeRequestApprovalStepAssignee,
    CooperativeRequestDocument,
    CooperativeRequestStatus,
    CooperativeRequestType,
    CooperativeRequestWorkflow,
    CooperativeWithdrawalRequest,
    CooperativeLoan,
    Role,
    User,
    UserRoleAssociation,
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


def _now() -> datetime:
    """
    Return current UTC timestamp.

    Kept as a helper so time behavior remains centralized and easy to standardize
    later if you introduce a dedicated timezone utility.
    """
    return datetime.utcnow()


@dataclass
class EligibleActor:
    """
    Internal helper structure representing an actor eligible to act on a step.

    Why this helper exists
    ----------------------
    Workflow steps in the cooperative system may be assigned to:
    - a User
    - a CooperativeContributor

    This dataclass gives the repository a clean internal representation before
    the service or schema layer converts it to a response model.
    """

    actor_type: str
    user_id: Optional[int] = None
    contributor_id: Optional[int] = None
    display_name: Optional[str] = None
    email: Optional[str] = None


class CooperativeRequestRepository:
    """
    Generic repository for CooperativeRequest workflow handling.

    This repository focuses on:
    - request/workflow retrieval
    - generic step actions
    - forwarding/reassignment
    - dashboard aggregations
    - linked domain resolution
    """

    def __init__(self, db: Session):
        """
        Initialize the repository with the current SQLAlchemy session.
        """
        self.db = db

    # =========================================================================
    # Base query / loading helpers
    # =========================================================================

    def _base_query(self):
        """
        Build the default eager-loading query for cooperative requests.

        Why eager loading is used here
        ------------------------------
        Request detail screens usually need:
        - workflow
        - flow and steps
        - current step
        - action logs
        - documents
        - contributor / owner / submitter

        Centralizing these options prevents duplicated query configuration and
        makes list/detail behavior consistent.
        """
        return (
            self.db.query(CooperativeRequest)
            .options(
                joinedload(CooperativeRequest.program),
                joinedload(CooperativeRequest.contributor).joinedload(CooperativeContributor.user),
                joinedload(CooperativeRequest.owner_user),
                joinedload(CooperativeRequest.submitted_by_user),
                joinedload(CooperativeRequest.workflow)
                .joinedload(CooperativeRequestWorkflow.flow)
                .selectinload(CooperativeRequestApprovalFlow.steps)
                .selectinload(CooperativeRequestApprovalStep.assignees),
                joinedload(CooperativeRequest.workflow).joinedload(CooperativeRequestWorkflow.current_step),
                selectinload(CooperativeRequest.action_logs).joinedload(CooperativeRequestActionLog.step),
                selectinload(CooperativeRequest.action_logs).joinedload(CooperativeRequestActionLog.acted_by_user),
                selectinload(CooperativeRequest.action_logs).joinedload(CooperativeRequestActionLog.acted_by_contributor),
                selectinload(CooperativeRequest.documents),
                joinedload(CooperativeRequest.loan),
                joinedload(CooperativeRequest.withdrawal_request),
                joinedload(CooperativeRequest.expense),
            )
        )

    # =========================================================================
    # Basic retrieval helpers
    # =========================================================================

    def get_request_by_id(self, request_id: int) -> CooperativeRequest:
        """
        Retrieve a cooperative request by id.

        Raises
        ------
        HTTP 404 if the request is not found.
        """
        request_obj = (
            self._base_query()
            .filter(CooperativeRequest.id == request_id)
            .first()
        )
        if not request_obj:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Cooperative request with id {request_id} not found.",
            )
        return request_obj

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
    ) -> List[CooperativeRequest]:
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
        - free-text search over request_no, title, description
        """
        query = self._base_query()

        if program_id is not None:
            query = query.filter(CooperativeRequest.program_id == program_id)

        if request_type is not None:
            query = query.filter(CooperativeRequest.request_type == request_type)

        if request_status is not None:
            query = query.filter(CooperativeRequest.status == request_status)

        if workflow_status is not None:
            query = query.join(CooperativeRequest.workflow).filter(
                CooperativeRequestWorkflow.status == workflow_status
            )

        if owner_user_id is not None:
            query = query.filter(CooperativeRequest.owner_user_id == owner_user_id)

        if contributor_id is not None:
            query = query.filter(CooperativeRequest.contributor_id == contributor_id)

        if submitted_by_user_id is not None:
            query = query.filter(CooperativeRequest.submitted_by_user_id == submitted_by_user_id)

        if search:
            like_term = f"%{search.strip()}%"
            query = query.filter(
                or_(
                    CooperativeRequest.request_no.ilike(like_term),
                    CooperativeRequest.title.ilike(like_term),
                    CooperativeRequest.description.ilike(like_term),
                )
            )

        return (
            query.order_by(CooperativeRequest.id.desc())
            .offset(skip)
            .limit(limit)
            .all()
        )

    # =========================================================================
    # Domain resolution helpers
    # =========================================================================

    def _get_domain_record(self, request_obj: CooperativeRequest) -> Optional[Any]:
        """
        Resolve the linked domain record behind a generic cooperative request.

        Why this helper exists
        ----------------------
        `CooperativeRequest` is the generic workflow envelope, but the actual
        business data lives in one of several domain tables.

        Resolution strategy
        -------------------
        - LOAN -> CooperativeLoan
        - WITHDRAWAL -> CooperativeWithdrawalRequest
        - EXPENSE -> CooperativeExpense
        - CONTRIBUTION_ADJUSTMENT -> currently no dedicated standalone model
          in the provided schema, so return None for now.

        Returns
        -------
        The resolved domain ORM object when found, otherwise None.
        """
        if request_obj.request_type == CooperativeRequestType.LOAN:
            return request_obj.loan

        if request_obj.request_type == CooperativeRequestType.WITHDRAWAL:
            return request_obj.withdrawal_request

        if request_obj.request_type == CooperativeRequestType.EXPENSE:
            return request_obj.expense

        if request_obj.request_type == CooperativeRequestType.CONTRIBUTION_ADJUSTMENT:
            # No dedicated domain model was provided in the attached standalone
            # schema for contribution adjustments, so we return None for now.
            return None

        return None

    def _build_domain_ref(self, request_obj: CooperativeRequest) -> Dict[str, Any]:
        """
        Build a normalized domain reference payload for a request.

        This gives API consumers a request-type-agnostic way to understand
        which domain object the generic request points to.
        """
        domain = self._get_domain_record(request_obj)

        if not domain:
            return {
                "request_type": request_obj.request_type,
                "domain_table": None,
                "domain_id": None,
                "domain_status": None,
                "domain_reference": None,
            }

        domain_table = getattr(domain, "__tablename__", None)
        domain_id = getattr(domain, "id", None)

        # Try to expose a meaningful status field if the linked domain model has one.
        status_value = getattr(domain, "status", None)
        if hasattr(status_value, "value"):
            status_value = status_value.value
        elif status_value is not None:
            status_value = str(status_value)

        # Attempt a domain-specific reference number when present.
        domain_reference = None
        for attr_name in ("request_no", "payout_reference", "disbursement_reference"):
            if hasattr(domain, attr_name):
                domain_reference = getattr(domain, attr_name)
                if domain_reference:
                    break

        return {
            "request_type": request_obj.request_type,
            "domain_table": domain_table,
            "domain_id": domain_id,
            "domain_status": status_value,
            "domain_reference": domain_reference,
        }

    def _build_domain_details(self, request_obj: CooperativeRequest) -> Dict[str, Any]:
        """
        Build a request-type-specific detail payload.

        This payload is intentionally flexible and generic. It gives the API a
        structured way to include domain information without hard-coding a
        separate top-level response schema for every request type.
        """
        domain = self._get_domain_record(request_obj)
        if not domain:
            return {"data": {}}

        if request_obj.request_type == CooperativeRequestType.LOAN:
            return {
                "data": {
                    "loan_id": domain.id,
                    "loan_type_id": getattr(domain, "loan_type_id", None),
                    "borrower_type": getattr(getattr(domain, "borrower_type", None), "value", None),
                    "borrower_contributor_id": getattr(domain, "borrower_contributor_id", None),
                    "amount_requested": getattr(domain, "amount_requested", None),
                    "approved_amount": getattr(domain, "approved_amount", None),
                    "tenure_months": getattr(domain, "tenure_months", None),
                    "status": getattr(getattr(domain, "status", None), "value", None),
                }
            }

        if request_obj.request_type == CooperativeRequestType.WITHDRAWAL:
            return {
                "data": {
                    "withdrawal_id": domain.id,
                    "withdrawal_type": getattr(getattr(domain, "withdrawal_type", None), "value", None),
                    "requested_amount": getattr(domain, "requested_amount", None),
                    "approved_amount": getattr(domain, "approved_amount", None),
                    "status": getattr(getattr(domain, "status", None), "value", None),
                    "is_eligible": getattr(domain, "is_eligible", None),
                    "eligibility_note": getattr(domain, "eligibility_note", None),
                }
            }

        if request_obj.request_type == CooperativeRequestType.EXPENSE:
            return {
                "data": {
                    "expense_id": domain.id,
                    "expense_source": getattr(getattr(domain, "expense_source", None), "value", None),
                    "category_id": getattr(domain, "category_id", None),
                    "amount": getattr(domain, "amount", None),
                    "expense_date": getattr(domain, "expense_date", None),
                    "vendor_name": getattr(domain, "vendor_name", None),
                    "status": getattr(getattr(domain, "status", None), "value", None),
                }
            }

        return {"data": {}}

    # =========================================================================
    # Actor / candidate resolution helpers
    # =========================================================================

    def _user_display_name(self, user: Optional[User]) -> str:
        """
        Safely build a user display name.
        """
        if not user:
            return ""
        first = getattr(user, "first_name", "") or ""
        last = getattr(user, "last_name", "") or ""
        other = getattr(user, "other_names", "") or ""
        return " ".join(part for part in [first, other, last] if part).strip()

    def _contributor_display_name(self, contributor: Optional[CooperativeContributor]) -> str:
        """
        Safely build a contributor display name from the linked user when available.
        """
        if not contributor:
            return ""
        return self._user_display_name(getattr(contributor, "user", None))

    def _actor_ref_from_user(self, user: User) -> Dict[str, Any]:
        """
        Convert a User ORM object into a generic actor payload.
        """
        return {
            "actor_type": "USER",
            "user_id": user.id,
            "contributor_id": None,
            "display_name": self._user_display_name(user),
            "email": getattr(user, "email", None),
        }

    def _actor_ref_from_contributor(self, contributor: CooperativeContributor) -> Dict[str, Any]:
        """
        Convert a Contributor ORM object into a generic actor payload.
        """
        linked_user = getattr(contributor, "user", None)
        return {
            "actor_type": "CONTRIBUTOR",
            "user_id": getattr(linked_user, "id", None),
            "contributor_id": contributor.id,
            "display_name": self._contributor_display_name(contributor),
            "email": getattr(linked_user, "email", None),
        }

    def _resolve_default_role_based_users(
        self,
        step: CooperativeRequestApprovalStep,
    ) -> List[User]:
        """
        Resolve default eligible users for a step based on its configured role.

        Why this helper exists
        ----------------------
        Your cooperative step model uses `role` as an enum, not a foreign key to
        the `roles` table. To bridge that gap, this helper attempts to match the
        enum value or enum name against `Role.code`.

        Matching approach
        -----------------
        - Role.code == step.role.value
        - Role.code == step.role.name

        This assumes your seed data uses role codes aligned to the enum values.
        """
        if not step.role or step.role == CooperativeApprovalStepRole.CUSTOM:
            return []

        role_codes = {step.role.value, step.role.name}

        users = (
            self.db.query(User)
            .join(UserRoleAssociation, UserRoleAssociation.user_id == User.id)
            .join(Role, Role.id == UserRoleAssociation.role_id)
            .filter(
                User.is_active.is_(True),
                Role.code.in_(role_codes),
            )
            .distinct()
            .all()
        )
        return users

    def _resolve_step_eligible_actors(
        self,
        request_obj: CooperativeRequest,
        step: Optional[CooperativeRequestApprovalStep],
    ) -> List[Dict[str, Any]]:
        """
        Resolve eligible actors for a specific workflow step.

        Resolution priority
        -------------------
        1. Explicit assignees configured on the step.
        2. Special handling for certain cooperative roles, e.g. LOAN_GUARANTOR.
        3. Default role-based user resolution from Role.code matching.

        Why this method matters
        -----------------------
        This method underpins:
        - current step details
        - next step details
        - forwarding validation
        - candidate previews
        """
        if not step:
            return []

        actors: List[Dict[str, Any]] = []

        # ---------------------------------------------------------------------
        # 1) Explicit assignees on the workflow step
        # ---------------------------------------------------------------------
        for assignee in step.assignees or []:
            if assignee.user_id and assignee.user:
                actors.append(self._actor_ref_from_user(assignee.user))
            elif assignee.contributor_id and assignee.contributor:
                actors.append(self._actor_ref_from_contributor(assignee.contributor))

        # If explicit assignees exist, they take precedence.
        if actors:
            return self._deduplicate_actor_refs(actors)

        # ---------------------------------------------------------------------
        # 2) Special cooperative role handling
        # ---------------------------------------------------------------------
        if step.role == CooperativeApprovalStepRole.LOAN_GUARANTOR:
            if request_obj.loan and request_obj.loan.guarantors:
                for guarantor in request_obj.loan.guarantors:
                    contributor = guarantor.guarantor_contributor
                    if contributor:
                        actors.append(self._actor_ref_from_contributor(contributor))
                return self._deduplicate_actor_refs(actors)

        # ---------------------------------------------------------------------
        # 3) Default role-based user resolution
        # ---------------------------------------------------------------------
        users = self._resolve_default_role_based_users(step)
        for user in users:
            actors.append(self._actor_ref_from_user(user))

        return self._deduplicate_actor_refs(actors)

    def _deduplicate_actor_refs(self, actors: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Deduplicate actor payloads.

        Deduplication key
        -----------------
        - USER:<user_id>
        - CONTRIBUTOR:<contributor_id>
        """
        seen = set()
        result: List[Dict[str, Any]] = []

        for actor in actors:
            if actor["actor_type"] == "USER":
                key = f"USER:{actor.get('user_id')}"
            else:
                key = f"CONTRIBUTOR:{actor.get('contributor_id')}"

            if key in seen:
                continue

            seen.add(key)
            result.append(actor)

        return result

    def get_eligible_actors_for_current_step(self, request_id: int) -> Dict[str, Any]:
        """
        Resolve the currently eligible actors for the active workflow step.
        """
        request_obj = self.get_request_by_id(request_id)
        workflow = request_obj.workflow
        current_step = workflow.current_step if workflow else None

        actors = self._resolve_step_eligible_actors(request_obj, current_step)

        return {
            "step_id": getattr(current_step, "id", None),
            "step_name": getattr(current_step, "name", None),
            "step_order": getattr(current_step, "step_order", None),
            "role": getattr(current_step, "role", None),
            "eligible_actors": actors,
        }

    # =========================================================================
    # Request detail builders
    # =========================================================================

    def _build_requester_summary(self, request_obj: CooperativeRequest) -> Optional[Dict[str, Any]]:
        """
        Build a generic requester summary payload.
        """
        display_name = None
        email = None

        if request_obj.owner_user:
            display_name = self._user_display_name(request_obj.owner_user)
            email = request_obj.owner_user.email
        elif request_obj.contributor:
            display_name = self._contributor_display_name(request_obj.contributor)
            linked_user = getattr(request_obj.contributor, "user", None)
            email = getattr(linked_user, "email", None)

        return {
            "owner_user_id": request_obj.owner_user_id,
            "contributor_id": request_obj.contributor_id,
            "display_name": display_name,
            "email": email,
        }

    def _build_action_history(self, request_obj: CooperativeRequest) -> List[Dict[str, Any]]:
        """
        Build normalized action-history payloads from action logs.
        """
        history: List[Dict[str, Any]] = []

        # Sort by acted_at ascending for chronological rendering.
        logs = sorted(
            request_obj.action_logs or [],
            key=lambda row: row.acted_at or _now(),
        )

        for row in logs:
            actor_type = None
            actor_display_name = None

            if row.acted_by_user:
                actor_type = "USER"
                actor_display_name = self._user_display_name(row.acted_by_user)
            elif row.acted_by_contributor:
                actor_type = "CONTRIBUTOR"
                actor_display_name = self._contributor_display_name(row.acted_by_contributor)

            history.append(
                {
                    "id": row.id,
                    "request_id": row.request_id,
                    "workflow_id": row.workflow_id,
                    "step_id": row.step_id,
                    "action": row.action,
                    "note": row.note,
                    "from_status": row.from_status,
                    "to_status": row.to_status,
                    "acted_by_user_id": row.acted_by_user_id,
                    "acted_by_contributor_id": row.acted_by_contributor_id,
                    "acted_at": row.acted_at,
                    "step_name": getattr(row.step, "name", None),
                    "actor_display_name": actor_display_name,
                    "actor_type": actor_type,
                    "action_label": getattr(row.action, "value", str(row.action)),
                }
            )

        return history

    def _build_current_step(self, request_obj: CooperativeRequest) -> Optional[Dict[str, Any]]:
        """
        Build the current-step payload for a request.
        """
        workflow = request_obj.workflow
        step = workflow.current_step if workflow else None
        if not step:
            return None

        return {
            "step_id": step.id,
            "step_name": step.name,
            "step_order": step.step_order,
            "role": step.role,
            "assigned_to": self._resolve_step_eligible_actors(request_obj, step),
        }

    def _build_next_step(self, request_obj: CooperativeRequest) -> Optional[Dict[str, Any]]:
        """
        Build the next-step payload for a request.

        Logic
        -----
        Find the next step in the selected flow whose order is greater than the
        current step's order.
        """
        workflow = request_obj.workflow
        flow = workflow.flow if workflow else None
        current_step = workflow.current_step if workflow else None

        if not flow or not current_step:
            return None

        next_step = (
            self.db.query(CooperativeRequestApprovalStep)
            .filter(
                CooperativeRequestApprovalStep.flow_id == flow.id,
                CooperativeRequestApprovalStep.step_order > current_step.step_order,
            )
            .order_by(CooperativeRequestApprovalStep.step_order.asc())
            .first()
        )

        if not next_step:
            return None

        return {
            "step_id": next_step.id,
            "step_name": next_step.name,
            "step_order": next_step.step_order,
            "role": next_step.role,
            "eligible_actors": self._resolve_step_eligible_actors(request_obj, next_step),
        }

    def get_request_detail(self, request_id: int) -> Dict[str, Any]:
        """
        Build a rich request-detail payload.

        This is the main generic detail builder intended for:
        - request detail pages
        - approval detail endpoints
        - workflow dashboards
        """
        request_obj = self.get_request_by_id(request_id)

        approval_details = build_cooperative_approval_details(
            self.db,
            request_obj=request_obj,
            domain_obj=self._get_domain_record(request_obj),
            extra_context={},
        )

        return {
            "id": request_obj.id,
            "program_id": request_obj.program_id,
            "request_no": request_obj.request_no,
            "request_type": request_obj.request_type,
            "status": request_obj.status,
            "title": request_obj.title,
            "description": request_obj.description,
            "contributor_id": request_obj.contributor_id,
            "owner_user_id": request_obj.owner_user_id,
            "submitted_by_user_id": request_obj.submitted_by_user_id,
            "submitted_at": request_obj.submitted_at,
            "completed_at": request_obj.completed_at,
            "cancelled_at": request_obj.cancelled_at,
            "is_active": request_obj.is_active,
            "date_created": request_obj.date_created,
            "date_updated": request_obj.date_updated,
            "requester": self._build_requester_summary(request_obj),
            "domain_ref": self._build_domain_ref(request_obj),
            "request_details": self._build_domain_details(request_obj),
            "workflow": request_obj.workflow,
            "current_step": self._build_current_step(request_obj),
            "next_step": self._build_next_step(request_obj),
            "action_history": self._build_action_history(request_obj),
            "documents": request_obj.documents or [],
            "progress_percentage": approval_details.get("progress_percentage", 0.0),
            "step_count": approval_details.get("step_count", 0),
            "completed_steps": approval_details.get("completed_steps", 0),
            "is_completed": approval_details.get("is_completed", False),
        }

    def get_approval_details(self, request_id: int) -> Dict[str, Any]:
        """
        Build focused approval-details payload for a request.

        This is narrower than the full request detail and is ideal for workflow
        UI components.
        """
        request_obj = self.get_request_by_id(request_id)

        details = build_cooperative_approval_details(
            self.db,
            request_obj=request_obj,
            domain_obj=self._get_domain_record(request_obj),
            extra_context={},
        )

        return {
            "request_id": request_obj.id,
            "request_no": request_obj.request_no,
            "request_type": request_obj.request_type,
            "request_status": request_obj.status,
            "workflow_status": details.get("workflow_status"),
            "submitted_at": request_obj.submitted_at,
            "completed_at": request_obj.completed_at,
            "step_count": details.get("step_count", 0),
            "completed_steps": details.get("completed_steps", 0),
            "progress_percentage": details.get("progress_percentage", 0.0),
            "is_completed": details.get("is_completed", False),
            "approval_history": self._build_action_history(request_obj),
            "current_step": self._build_current_step(request_obj),
            "next_step": self._build_next_step(request_obj),
        }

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
        Submit a cooperative request into the generic workflow engine.

        This method is generic and can work for any request type as long as the
        linked domain record and approval flow are valid.
        """
        request_obj = self.get_request_by_id(request_id)
        domain_obj = self._get_domain_record(request_obj)

        actor = WorkflowActor(user_id=current_user.id)

        submit_request_to_workflow(
            self.db,
            request_obj=request_obj,
            actor=actor,
            flow_id=flow_id,
            domain_obj=domain_obj,
            extra_context={},
            note=note,
        )

        self.db.flush()
        self.db.refresh(request_obj)

        return {
            "detail": "Request submitted successfully.",
            "request_id": request_obj.id,
            "request_status": request_obj.status,
            "workflow_status": getattr(request_obj.workflow, "status", None),
        }

    def approve_request(
        self,
        *,
        request_id: int,
        current_user: User,
        note: Optional[str] = None,
        action_params: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Approve the current workflow step for a cooperative request.

        `action_params` is intentionally generic so domain-specific side effects
        can still be passed through when supported by the workflow utility or
        downstream domain callbacks.
        """
        request_obj = self.get_request_by_id(request_id)
        domain_obj = self._get_domain_record(request_obj)

        assert_request_is_actionable(request_obj)

        actor = WorkflowActor(user_id=current_user.id)

        approve_current_step(
            self.db,
            request_obj=request_obj,
            actor=actor,
            domain_obj=domain_obj,
            extra_context=action_params or {},
            note=note,
        )

        self.db.flush()
        self.db.refresh(request_obj)

        return {
            "detail": "Request approved successfully.",
            "request_id": request_obj.id,
            "request_status": request_obj.status,
            "workflow_status": getattr(request_obj.workflow, "status", None),
        }

    def reject_request(
        self,
        *,
        request_id: int,
        current_user: User,
        note: str,
        action_params: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Reject the current workflow step for a cooperative request.
        """
        request_obj = self.get_request_by_id(request_id)

        assert_request_is_actionable(request_obj)

        actor = WorkflowActor(user_id=current_user.id)

        reject_current_step(
            self.db,
            request_obj=request_obj,
            actor=actor,
            note=note,
            extra_context=action_params or {},
        )

        self.db.flush()
        self.db.refresh(request_obj)

        return {
            "detail": "Request rejected successfully.",
            "request_id": request_obj.id,
            "request_status": request_obj.status,
            "workflow_status": getattr(request_obj.workflow, "status", None),
        }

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

        This usually transitions the request/workflow into a returned state so
        the owner can revise and resubmit later.
        """
        request_obj = self.get_request_by_id(request_id)

        assert_request_is_actionable(request_obj)

        actor = WorkflowActor(user_id=current_user.id)

        return_current_step_for_correction(
            self.db,
            request_obj=request_obj,
            actor=actor,
            note=note,
            extra_context=action_params or {},
        )

        self.db.flush()
        self.db.refresh(request_obj)

        return {
            "detail": "Request returned for correction successfully.",
            "request_id": request_obj.id,
            "request_status": request_obj.status,
            "workflow_status": getattr(request_obj.workflow, "status", None),
        }

    def comment_on_request(
        self,
        *,
        request_id: int,
        current_user: User,
        note: str,
    ) -> Dict[str, Any]:
        """
        Add a non-terminal workflow comment to a cooperative request.
        """
        request_obj = self.get_request_by_id(request_id)

        actor = WorkflowActor(user_id=current_user.id)

        add_workflow_comment(
            self.db,
            request_obj=request_obj,
            actor=actor,
            note=note,
        )

        self.db.flush()
        self.db.refresh(request_obj)

        return {
            "detail": "Comment added successfully.",
            "request_id": request_obj.id,
            "request_status": request_obj.status,
            "workflow_status": getattr(request_obj.workflow, "status", None),
        }

    # =========================================================================
    # Forward / reassignment handling
    # =========================================================================

    def _is_actor_in_candidate_list(
        self,
        actor_payloads: List[Dict[str, Any]],
        *,
        target_user_id: Optional[int],
        target_contributor_id: Optional[int],
    ) -> bool:
        """
        Check whether a forwarding target exists in the eligible actor list.
        """
        for actor in actor_payloads:
            if target_user_id and actor["actor_type"] == "USER" and actor.get("user_id") == target_user_id:
                return True
            if (
                target_contributor_id
                and actor["actor_type"] == "CONTRIBUTOR"
                and actor.get("contributor_id") == target_contributor_id
            ):
                return True
        return False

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
        Forward / reassign the current workflow step to another eligible actor.

        Validation rules
        ----------------
        - request must be actionable
        - exactly one target should be provided
        - target must be eligible for the current step

        Current implementation strategy
        -------------------------------
        Your standalone cooperative model stores static assignees on the step
        definition, not per-request live assignment rows. To model forwarding,
        this method:
        1. validates eligibility
        2. writes an ASSIGN action log entry
        3. updates `current_step.assignees` logically by ensuring the target is
           attached as a step assignee if not already present

        Note
        ----
        Because assignees are step-level in the current model, forwarding here
        behaves as "make this actor an allowed assignee for the active step" plus
        "record the assignment action". If you later add a request-specific
        assignment table, this method can be refined cleanly.
        """
        request_obj = self.get_request_by_id(request_id)

        assert_request_is_actionable(request_obj)

        if bool(target_user_id) == bool(target_contributor_id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Provide exactly one of target_user_id or target_contributor_id.",
            )

        workflow = request_obj.workflow
        current_step = workflow.current_step if workflow else None
        if not current_step:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Current workflow step not found.",
            )

        eligible_actors = self._resolve_step_eligible_actors(request_obj, current_step)

        if not self._is_actor_in_candidate_list(
            eligible_actors,
            target_user_id=target_user_id,
            target_contributor_id=target_contributor_id,
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="The specified target actor is not eligible for the current step.",
            )

        # Ensure the chosen target exists explicitly on the step assignee table.
        existing_assignee = (
            self.db.query(CooperativeRequestApprovalStepAssignee)
            .filter(
                CooperativeRequestApprovalStepAssignee.step_id == current_step.id,
                CooperativeRequestApprovalStepAssignee.user_id == target_user_id,
                CooperativeRequestApprovalStepAssignee.contributor_id == target_contributor_id,
            )
            .first()
        )

        if not existing_assignee:
            new_assignee = CooperativeRequestApprovalStepAssignee(
                step_id=current_step.id,
                user_id=target_user_id,
                contributor_id=target_contributor_id,
            )
            self.db.add(new_assignee)
            self.db.flush()

        # Record the assignment/forwarding action in the request action history.
        action_log = CooperativeRequestActionLog(
            request_id=request_obj.id,
            workflow_id=getattr(workflow, "id", None),
            step_id=current_step.id,
            action=CooperativeApprovalAction.ASSIGN,
            note=note,
            from_status=request_obj.status,
            to_status=request_obj.status,
            acted_by_user_id=current_user.id,
            acted_by_contributor_id=None,
            acted_at=_now(),
        )
        self.db.add(action_log)

        self.db.flush()
        self.db.refresh(request_obj)

        return {
            "detail": "Request forwarded successfully.",
            "request_id": request_obj.id,
            "request_status": request_obj.status,
            "workflow_status": getattr(request_obj.workflow, "status", None),
        }

    # =========================================================================
    # Document helpers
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
    ) -> CooperativeRequestDocument:
        """
        Attach a document metadata record to a cooperative request.

        This does not perform the physical upload. It assumes the file has
        already been uploaded and that `file_url` is the resolved location.
        """
        request_obj = self.get_request_by_id(request_id)

        document = CooperativeRequestDocument(
            request_id=request_obj.id,
            document_type=document_type,
            file_name=file_name,
            file_url=file_url,
            mime_type=mime_type,
            uploaded_by_user_id=uploaded_by_user_id,
        )
        self.db.add(document)
        self.db.flush()
        return document

    # =========================================================================
    # Aggregation / dashboard helpers
    # =========================================================================

    def get_pending_requests_aggregation(
        self,
        *,
        program_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Return aggregation data for pending/in-review requests.

        Definition of pending here
        --------------------------
        Requests in statuses typically awaiting approval attention:
        - SUBMITTED
        - PENDING_APPROVAL
        - PARTIALLY_APPROVED
        """
        pending_statuses = [
            CooperativeRequestStatus.SUBMITTED,
            CooperativeRequestStatus.PENDING_APPROVAL,
            CooperativeRequestStatus.PARTIALLY_APPROVED,
        ]

        base_query = self.db.query(CooperativeRequest).filter(
            CooperativeRequest.status.in_(pending_statuses)
        )

        if program_id is not None:
            base_query = base_query.filter(CooperativeRequest.program_id == program_id)

        total_pending = base_query.count()

        by_type_rows = (
            self.db.query(
                CooperativeRequest.request_type,
                func.count(CooperativeRequest.id),
            )
            .filter(CooperativeRequest.status.in_(pending_statuses))
        )
        if program_id is not None:
            by_type_rows = by_type_rows.filter(CooperativeRequest.program_id == program_id)
        by_type_rows = by_type_rows.group_by(CooperativeRequest.request_type).all()

        by_status_rows = (
            self.db.query(
                CooperativeRequest.status,
                func.count(CooperativeRequest.id),
            )
            .filter(CooperativeRequest.status.in_(pending_statuses))
        )
        if program_id is not None:
            by_status_rows = by_status_rows.filter(CooperativeRequest.program_id == program_id)
        by_status_rows = by_status_rows.group_by(CooperativeRequest.status).all()

        workflow_query = (
            self.db.query(
                CooperativeRequestWorkflow.status,
                func.count(CooperativeRequestWorkflow.id),
            )
            .join(CooperativeRequest, CooperativeRequest.id == CooperativeRequestWorkflow.request_id)
            .filter(CooperativeRequest.status.in_(pending_statuses))
        )
        if program_id is not None:
            workflow_query = workflow_query.filter(CooperativeRequest.program_id == program_id)
        workflow_rows = workflow_query.group_by(CooperativeRequestWorkflow.status).all()

        return {
            "total_pending_requests": total_pending,
            "request_type_aggregation": [
                {"request_type": request_type, "count": count}
                for request_type, count in by_type_rows
            ],
            "status_aggregation": [
                {"status": status_value, "count": count}
                for status_value, count in by_status_rows
            ],
            "workflow_status_aggregation": [
                {"workflow_status": workflow_status, "count": count}
                for workflow_status, count in workflow_rows
            ],
        }

    def get_owned_requests_aggregation(
        self,
        *,
        owner_user_id: Optional[int] = None,
        contributor_id: Optional[int] = None,
        program_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Return aggregation data for requests owned by a user or contributor.
        """
        query = self.db.query(CooperativeRequest)

        if owner_user_id is not None:
            query = query.filter(CooperativeRequest.owner_user_id == owner_user_id)

        if contributor_id is not None:
            query = query.filter(CooperativeRequest.contributor_id == contributor_id)

        if program_id is not None:
            query = query.filter(CooperativeRequest.program_id == program_id)

        total_requests = query.count()

        by_type_rows = (
            self.db.query(
                CooperativeRequest.request_type,
                func.count(CooperativeRequest.id),
            )
        )
        if owner_user_id is not None:
            by_type_rows = by_type_rows.filter(CooperativeRequest.owner_user_id == owner_user_id)
        if contributor_id is not None:
            by_type_rows = by_type_rows.filter(CooperativeRequest.contributor_id == contributor_id)
        if program_id is not None:
            by_type_rows = by_type_rows.filter(CooperativeRequest.program_id == program_id)
        by_type_rows = by_type_rows.group_by(CooperativeRequest.request_type).all()

        by_status_rows = (
            self.db.query(
                CooperativeRequest.status,
                func.count(CooperativeRequest.id),
            )
        )
        if owner_user_id is not None:
            by_status_rows = by_status_rows.filter(CooperativeRequest.owner_user_id == owner_user_id)
        if contributor_id is not None:
            by_status_rows = by_status_rows.filter(CooperativeRequest.contributor_id == contributor_id)
        if program_id is not None:
            by_status_rows = by_status_rows.filter(CooperativeRequest.program_id == program_id)
        by_status_rows = by_status_rows.group_by(CooperativeRequest.status).all()

        return {
            "total_requests": total_requests,
            "request_type_aggregation": [
                {"request_type": request_type, "count": count}
                for request_type, count in by_type_rows
            ],
            "status_aggregation": [
                {"status": status_value, "count": count}
                for status_value, count in by_status_rows
            ],
        }

    def get_completed_requests_aggregation(
        self,
        *,
        program_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Return aggregation data for completed/approved requests.

        Definition of completed here
        ----------------------------
        Requests in business-terminal statuses such as:
        - APPROVED
        - COMPLETED
        """
        completed_statuses = [
            CooperativeRequestStatus.APPROVED,
            CooperativeRequestStatus.COMPLETED,
        ]

        query = self.db.query(CooperativeRequest).filter(
            CooperativeRequest.status.in_(completed_statuses)
        )

        if program_id is not None:
            query = query.filter(CooperativeRequest.program_id == program_id)

        total_completed = query.count()

        by_type_rows = (
            self.db.query(
                CooperativeRequest.request_type,
                func.count(CooperativeRequest.id),
            )
            .filter(CooperativeRequest.status.in_(completed_statuses))
        )
        if program_id is not None:
            by_type_rows = by_type_rows.filter(CooperativeRequest.program_id == program_id)
        by_type_rows = by_type_rows.group_by(CooperativeRequest.request_type).all()

        return {
            "total_completed_requests": total_completed,
            "request_type_aggregation": [
                {"request_type": request_type, "count": count}
                for request_type, count in by_type_rows
            ],
        }

    def get_dashboard_status_counts(
        self,
        *,
        owner_user_id: Optional[int] = None,
        contributor_id: Optional[int] = None,
        program_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Return a compact dashboard-count payload.

        Suggested labels
        ----------------
        - Requests To Approve
        - My Draft Requests
        - Returned For Correction
        - Completed Requests
        """
        base_query = self.db.query(CooperativeRequest)
        if program_id is not None:
            base_query = base_query.filter(CooperativeRequest.program_id == program_id)

        requests_to_approve = (
            base_query.filter(
                CooperativeRequest.status.in_(
                    [
                        CooperativeRequestStatus.SUBMITTED,
                        CooperativeRequestStatus.PENDING_APPROVAL,
                        CooperativeRequestStatus.PARTIALLY_APPROVED,
                    ]
                )
            ).count()
        )

        my_drafts_query = self.db.query(CooperativeRequest).filter(
            CooperativeRequest.status == CooperativeRequestStatus.DRAFT
        )
        if owner_user_id is not None:
            my_drafts_query = my_drafts_query.filter(CooperativeRequest.owner_user_id == owner_user_id)
        if contributor_id is not None:
            my_drafts_query = my_drafts_query.filter(CooperativeRequest.contributor_id == contributor_id)
        if program_id is not None:
            my_drafts_query = my_drafts_query.filter(CooperativeRequest.program_id == program_id)

        returned_query = self.db.query(CooperativeRequest).filter(
            CooperativeRequest.status == CooperativeRequestStatus.RETURNED_FOR_CORRECTION
        )
        if owner_user_id is not None:
            returned_query = returned_query.filter(CooperativeRequest.owner_user_id == owner_user_id)
        if contributor_id is not None:
            returned_query = returned_query.filter(CooperativeRequest.contributor_id == contributor_id)
        if program_id is not None:
            returned_query = returned_query.filter(CooperativeRequest.program_id == program_id)

        completed_query = self.db.query(CooperativeRequest).filter(
            CooperativeRequest.status.in_(
                [CooperativeRequestStatus.APPROVED, CooperativeRequestStatus.COMPLETED]
            )
        )
        if owner_user_id is not None:
            completed_query = completed_query.filter(CooperativeRequest.owner_user_id == owner_user_id)
        if contributor_id is not None:
            completed_query = completed_query.filter(CooperativeRequest.contributor_id == contributor_id)
        if program_id is not None:
            completed_query = completed_query.filter(CooperativeRequest.program_id == program_id)

        return {
            "items": [
                {"label": "Requests To Approve", "count": requests_to_approve},
                {"label": "My Draft Requests", "count": my_drafts_query.count()},
                {"label": "Returned For Correction", "count": returned_query.count()},
                {"label": "Completed Requests", "count": completed_query.count()},
            ]
        }