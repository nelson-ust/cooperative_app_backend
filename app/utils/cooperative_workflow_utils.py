# app/utils/cooperative_workflow_utils.py
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from fastapi import HTTPException, status
from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session, joinedload, selectinload

from app.configurations.logging_helpers import logging_helper
from app.models.all_models import (
    ActionEnum,
    CooperativeApprovalAction,
    CooperativeApprovalFlowScope,
    CooperativeApprovalStepRole,
    CooperativeApprovalWorkflowStatus,
    CooperativeContributor,
    CooperativeRequest,
    CooperativeRequestActionLog,
    CooperativeRequestApprovalFlow,
    CooperativeRequestApprovalStep,
    CooperativeRequestApprovalStepAssignee,
    CooperativeRequestStatus,
    CooperativeRequestType,
    CooperativeRequestWorkflow,
    Role,
    User,
    UserRoleAssociation,
)


# =============================================================================
# Generic workflow utilities for Cooperative standalone application
# =============================================================================
#
# Why this module exists
# ----------------------
# Cooperative requests such as:
# - Loan requests
# - Withdrawal requests
# - Expense requests
# - Future cooperative request types
#
# all share the same workflow backbone:
# - CooperativeRequest
# - CooperativeRequestApprovalFlow
# - CooperativeRequestApprovalStep
# - CooperativeRequestApprovalStepAssignee
# - CooperativeRequestWorkflow
# - CooperativeRequestActionLog
#
# This module centralizes the generic workflow behavior so repositories for
# specific request domains can remain focused on their own business rules.
#
# Repository usage pattern
# ------------------------
# A repository such as cooperative_loan_request_repository.py should:
#
# 1. create/update the domain object (loan, withdrawal, expense, etc.)
# 2. create or load the linked CooperativeRequest
# 3. call helpers in this module to:
#    - resolve the applicable flow
#    - initialize/submit the workflow
#    - approve / reject / return / comment
#    - build workflow detail payloads for APIs
# 4. optionally pass domain-specific callbacks to synchronize statuses on the
#    domain record when request/workflow status changes
#
# Design choices
# --------------
# - The workflow engine updates the shared CooperativeRequest + workflow tables.
# - Domain tables (CooperativeLoan, CooperativeWithdrawalRequest, etc.) are not
#   updated directly here because each module has its own status enum.
# - Repositories may provide optional callbacks to mirror workflow changes to
#   domain-specific tables.
# - Step assignees support explicit users / contributors, and role-based
#   fallback using the generic Role table where role.code or role.name matches
#   the CooperativeApprovalStepRole enum value.
# - condition_json is evaluated using a small safe rules engine to determine
#   whether a step is applicable for a request/context.
#
# Expected request lifecycle
# --------------------------
# DRAFT -> SUBMITTED / PENDING_APPROVAL -> PARTIALLY_APPROVED -> APPROVED
# or
# DRAFT -> SUBMITTED / PENDING_APPROVAL -> REJECTED
# or
# DRAFT -> SUBMITTED / PENDING_APPROVAL -> RETURNED_FOR_CORRECTION
#
# Workflow lifecycle
# ------------------
# DRAFT -> SUBMITTED -> IN_REVIEW -> APPROVED / REJECTED / RETURNED / CANCELLED
#
# =============================================================================


# -----------------------------------------------------------------------------
# Callback type aliases
# -----------------------------------------------------------------------------
DomainSyncCallback = Callable[[Session, CooperativeRequest, CooperativeRequestWorkflow], None]
ActionCallback = Callable[[Session, CooperativeRequest, CooperativeRequestWorkflow, Dict[str, Any]], None]


# -----------------------------------------------------------------------------
# Small dataclasses
# -----------------------------------------------------------------------------
@dataclass
class WorkflowActor:
    """
    Normalized actor representation for a workflow action.

    Either user_id or contributor_id may be present.
    At most one should normally be provided by callers.
    """
    user_id: Optional[int] = None
    contributor_id: Optional[int] = None

    def validate(self) -> None:
        if self.user_id is not None and self.contributor_id is not None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="A workflow action actor cannot be both a user and contributor at the same time.",
            )


@dataclass
class StepApprovalMetrics:
    """
    Aggregated approval state for the current step.
    """
    approvals: int
    rejections: int
    returns: int
    acted_user_ids: List[int]
    acted_contributor_ids: List[int]


# -----------------------------------------------------------------------------
# Basic helpers
# -----------------------------------------------------------------------------
def utcnow() -> datetime:
    """
    Central UTC timestamp helper.

    We keep this isolated so behavior can be adjusted later if you migrate to a
    timezone utility.
    """
    return datetime.utcnow()


def enum_value(value: Any) -> Any:
    """
    Return enum.value when possible; otherwise return the raw value.
    """
    return getattr(value, "value", value)


def normalize_text(value: Optional[str]) -> str:
    """
    Normalize text for resilient comparisons.
    """
    return (value or "").strip().upper()


def json_safe(value: Any) -> Any:
    """
    Convert values into a JSON-safe structure suitable for audit/action payloads.
    """
    if value is None:
        return None
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}
    if hasattr(value, "value"):
        return value.value
    return value


def ensure_request_belongs_to_program(request_obj: CooperativeRequest, program_id: int) -> None:
    """
    Defensive guard to ensure the linked request is scoped to the expected program.
    """
    if request_obj.program_id != program_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The cooperative request does not belong to the specified program.",
        )


def ensure_actor_valid(actor: WorkflowActor) -> None:
    """
    Validate the actor shape before action processing.
    """
    actor.validate()
    if actor.user_id is None and actor.contributor_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A workflow action must specify either acted_by_user_id or acted_by_contributor_id.",
        )


# -----------------------------------------------------------------------------
# Condition evaluator
# -----------------------------------------------------------------------------
#
# Supported condition_json examples:
#
# {"field": "amount_requested", "operator": ">", "value": 50000}
# {"field": "requested_amount", "operator": "<=", "value": 250000}
# {"field": "guarantors_required", "operator": "==", "value": true}
# {"field": "borrower_type", "operator": "in", "value": ["CONTRIBUTOR", "NON_MEMBER_BORROWER"]}
# {"all": [cond1, cond2, ...]}
# {"any": [cond1, cond2, ...]}
# {"not": cond}
#
# Field resolution order:
# 1. extra_context[field]
# 2. request_obj.field
# 3. request_obj.request.field (when request_obj is wrapper-like; not used here)
# 4. domain_obj.field
#
# This gives repositories flexibility to pass workflow context such as:
# - amount
# - borrower_type
# - guarantors_required
# - is_eligible
# - custom flags
# -----------------------------------------------------------------------------
def _resolve_condition_field_value(
    request_obj: CooperativeRequest,
    domain_obj: Optional[Any],
    extra_context: Optional[Dict[str, Any]],
    field_name: str,
) -> Any:
    if extra_context and field_name in extra_context:
        return extra_context[field_name]

    if hasattr(request_obj, field_name):
        return getattr(request_obj, field_name)

    if domain_obj is not None and hasattr(domain_obj, field_name):
        return getattr(domain_obj, field_name)

    return None


def _coerce_for_comparison(value: Any) -> Any:
    if hasattr(value, "value"):
        return value.value
    return value


def _evaluate_simple_condition(
    left: Any,
    operator: str,
    right: Any,
) -> bool:
    left = _coerce_for_comparison(left)
    right = _coerce_for_comparison(right)

    if operator == "==":
        return left == right
    if operator == "!=":
        return left != right
    if operator == ">":
        return left is not None and right is not None and left > right
    if operator == ">=":
        return left is not None and right is not None and left >= right
    if operator == "<":
        return left is not None and right is not None and left < right
    if operator == "<=":
        return left is not None and right is not None and left <= right
    if operator == "in":
        return left in (right or [])
    if operator == "not_in":
        return left not in (right or [])
    if operator == "is_null":
        return left is None
    if operator == "is_not_null":
        return left is not None
    if operator == "truthy":
        return bool(left)
    if operator == "falsy":
        return not bool(left)

    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail=f"Unsupported workflow condition operator: {operator}",
    )


def evaluate_step_condition(
    step: CooperativeRequestApprovalStep,
    request_obj: CooperativeRequest,
    domain_obj: Optional[Any] = None,
    extra_context: Optional[Dict[str, Any]] = None,
) -> bool:
    """
    Evaluate whether a workflow step is applicable.

    If no condition_json is supplied, the step is applicable.

    Supported forms:
    ---------------
    1. Simple rule:
       {"field": "amount_requested", "operator": ">", "value": 50000}

    2. All rules:
       {"all": [{...}, {...}]}

    3. Any rule:
       {"any": [{...}, {...}]}

    4. Negation:
       {"not": {...}}
    """
    condition = step.condition_json
    if not condition:
        return True

    def _eval(node: Any) -> bool:
        if not isinstance(node, dict):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid workflow condition for step {step.id}. Expected JSON object.",
            )

        if "all" in node:
            rules = node.get("all") or []
            return all(_eval(item) for item in rules)

        if "any" in node:
            rules = node.get("any") or []
            return any(_eval(item) for item in rules)

        if "not" in node:
            return not _eval(node["not"])

        field_name = node.get("field")
        operator = node.get("operator", "==")
        right = node.get("value")

        if not field_name:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid workflow condition for step {step.id}. Missing 'field'.",
            )

        left = _resolve_condition_field_value(
            request_obj=request_obj,
            domain_obj=domain_obj,
            extra_context=extra_context,
            field_name=field_name,
        )

        return _evaluate_simple_condition(left, operator, right)

    return _eval(condition)


# -----------------------------------------------------------------------------
# Flow / step loading
# -----------------------------------------------------------------------------
def get_request_flow_query(db: Session, program_id: int):
    """
    Base query for approval flows in a program.
    """
    return (
        db.query(CooperativeRequestApprovalFlow)
        .options(
            selectinload(CooperativeRequestApprovalFlow.steps)
            .selectinload(CooperativeRequestApprovalStep.assignees)
        )
        .filter(CooperativeRequestApprovalFlow.program_id == program_id)
    )


def get_flow_by_id(
    db: Session,
    *,
    program_id: int,
    flow_id: int,
) -> CooperativeRequestApprovalFlow:
    """
    Load a specific approval flow by id within the given program.
    """
    flow = (
        get_request_flow_query(db, program_id)
        .filter(CooperativeRequestApprovalFlow.id == flow_id)
        .first()
    )
    if not flow:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Cooperative approval flow not found for the specified program.",
        )
    return flow


def resolve_default_flow(
    db: Session,
    *,
    program_id: int,
    request_type: CooperativeRequestType,
) -> CooperativeRequestApprovalFlow:
    """
    Resolve the applicable default flow for a request type.

    Resolution order:
    -----------------
    1. REQUEST_TYPE scoped flow marked as default for the exact request type
    2. REQUEST_TYPE scoped flow for the exact request type with highest version
    3. CUSTOM flow marked as default
    4. Any flow marked as default
    """
    query = get_request_flow_query(db, program_id)

    flow = (
        query.filter(
            CooperativeRequestApprovalFlow.scope == CooperativeApprovalFlowScope.REQUEST_TYPE,
            CooperativeRequestApprovalFlow.request_type == request_type,
            CooperativeRequestApprovalFlow.is_default.is_(True),
        )
        .order_by(CooperativeRequestApprovalFlow.version.desc(), CooperativeRequestApprovalFlow.id.desc())
        .first()
    )
    if flow:
        return flow

    flow = (
        query.filter(
            CooperativeRequestApprovalFlow.scope == CooperativeApprovalFlowScope.REQUEST_TYPE,
            CooperativeRequestApprovalFlow.request_type == request_type,
        )
        .order_by(CooperativeRequestApprovalFlow.version.desc(), CooperativeRequestApprovalFlow.id.desc())
        .first()
    )
    if flow:
        return flow

    flow = (
        query.filter(
            CooperativeRequestApprovalFlow.scope == CooperativeApprovalFlowScope.CUSTOM,
            CooperativeRequestApprovalFlow.is_default.is_(True),
        )
        .order_by(CooperativeRequestApprovalFlow.version.desc(), CooperativeRequestApprovalFlow.id.desc())
        .first()
    )
    if flow:
        return flow

    flow = (
        query.filter(CooperativeRequestApprovalFlow.is_default.is_(True))
        .order_by(CooperativeRequestApprovalFlow.version.desc(), CooperativeRequestApprovalFlow.id.desc())
        .first()
    )
    if flow:
        return flow

    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail=f"No approval flow has been configured for request type '{enum_value(request_type)}' in this cooperative program.",
    )


def get_applicable_steps(
    flow: CooperativeRequestApprovalFlow,
    *,
    request_obj: CooperativeRequest,
    domain_obj: Optional[Any] = None,
    extra_context: Optional[Dict[str, Any]] = None,
) -> List[CooperativeRequestApprovalStep]:
    """
    Return only the workflow steps applicable to the current request/context.
    """
    ordered_steps = sorted(flow.steps or [], key=lambda s: (s.step_order, s.id))
    applicable: List[CooperativeRequestApprovalStep] = []

    for step in ordered_steps:
        if evaluate_step_condition(
            step=step,
            request_obj=request_obj,
            domain_obj=domain_obj,
            extra_context=extra_context,
        ):
            applicable.append(step)

    if not applicable:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The selected approval flow has no applicable steps for this request.",
        )

    return applicable


def get_next_applicable_step(
    applicable_steps: Sequence[CooperativeRequestApprovalStep],
    *,
    current_step_id: Optional[int],
) -> Optional[CooperativeRequestApprovalStep]:
    """
    Return the next applicable step after the current step.
    If current_step_id is None, return the first applicable step.
    """
    if not applicable_steps:
        return None

    if current_step_id is None:
        return applicable_steps[0]

    found_current = False
    for step in applicable_steps:
        if found_current:
            return step
        if step.id == current_step_id:
            found_current = True

    return None


# -----------------------------------------------------------------------------
# Assignee / candidate resolution
# -----------------------------------------------------------------------------
def _active_user_query(db: Session):
    return db.query(User).filter(User.is_active.is_(True))


def _active_contributor_query(db: Session):
    return db.query(CooperativeContributor).filter(CooperativeContributor.is_active.is_(True))


def _role_match_expression(step_role: CooperativeApprovalStepRole):
    role_value = normalize_text(enum_value(step_role))
    return or_(
        func.upper(Role.code) == role_value,
        func.upper(Role.name) == role_value,
    )


def resolve_step_candidate_users(
    db: Session,
    *,
    step: CooperativeRequestApprovalStep,
) -> List[User]:
    """
    Resolve candidate users for a step.

    Resolution order:
    -----------------
    1. Explicit user assignees on CooperativeRequestApprovalStepAssignee
    2. Users whose roles match step.role using Role.code or Role.name
    """
    explicit_users = (
        _active_user_query(db)
        .join(
            CooperativeRequestApprovalStepAssignee,
            CooperativeRequestApprovalStepAssignee.user_id == User.id,
        )
        .filter(CooperativeRequestApprovalStepAssignee.step_id == step.id)
        .distinct()
        .all()
    )
    if explicit_users:
        return explicit_users

    role_based_users = (
        _active_user_query(db)
        .join(UserRoleAssociation, UserRoleAssociation.user_id == User.id)
        .join(Role, Role.id == UserRoleAssociation.role_id)
        .filter(_role_match_expression(step.role))
        .distinct()
        .all()
    )
    return role_based_users


def resolve_step_candidate_contributors(
    db: Session,
    *,
    step: CooperativeRequestApprovalStep,
) -> List[CooperativeContributor]:
    """
    Resolve explicit contributor assignees for a step.

    Contributor-based assignees are primarily useful for steps like:
    - LOAN_GUARANTOR
    - contributor-specific confirmation
    """
    return (
        _active_contributor_query(db)
        .join(
            CooperativeRequestApprovalStepAssignee,
            CooperativeRequestApprovalStepAssignee.contributor_id == CooperativeContributor.id,
        )
        .filter(CooperativeRequestApprovalStepAssignee.step_id == step.id)
        .distinct()
        .all()
    )


def is_actor_assigned_to_step(
    db: Session,
    *,
    step: CooperativeRequestApprovalStep,
    actor: WorkflowActor,
) -> bool:
    """
    Determine whether the actor is eligible to act on the given step.
    """
    ensure_actor_valid(actor)

    if actor.user_id is not None:
        explicit_user_assigned = (
            db.query(CooperativeRequestApprovalStepAssignee.id)
            .filter(
                CooperativeRequestApprovalStepAssignee.step_id == step.id,
                CooperativeRequestApprovalStepAssignee.user_id == actor.user_id,
            )
            .first()
            is not None
        )
        if explicit_user_assigned:
            return True

        role_match = (
            db.query(UserRoleAssociation.id)
            .join(Role, Role.id == UserRoleAssociation.role_id)
            .filter(
                UserRoleAssociation.user_id == actor.user_id,
                _role_match_expression(step.role),
            )
            .first()
            is not None
        )
        return role_match

    if actor.contributor_id is not None:
        explicit_contributor_assigned = (
            db.query(CooperativeRequestApprovalStepAssignee.id)
            .filter(
                CooperativeRequestApprovalStepAssignee.step_id == step.id,
                CooperativeRequestApprovalStepAssignee.contributor_id == actor.contributor_id,
            )
            .first()
            is not None
        )
        return explicit_contributor_assigned

    return False


# -----------------------------------------------------------------------------
# Workflow creation / loading
# -----------------------------------------------------------------------------
def get_or_create_request_workflow(
    db: Session,
    *,
    request_obj: CooperativeRequest,
) -> CooperativeRequestWorkflow:
    """
    Load an existing workflow row or create a fresh draft workflow row.
    """
    workflow = request_obj.workflow
    if workflow:
        return workflow

    workflow = CooperativeRequestWorkflow(
        program_id=request_obj.program_id,
        request_id=request_obj.id,
        status=CooperativeApprovalWorkflowStatus.DRAFT,
    )
    db.add(workflow)
    db.flush()
    request_obj.workflow = workflow
    return workflow


def log_workflow_action(
    db: Session,
    *,
    request_obj: CooperativeRequest,
    workflow: Optional[CooperativeRequestWorkflow],
    step: Optional[CooperativeRequestApprovalStep],
    action: CooperativeApprovalAction,
    note: Optional[str],
    from_status: Optional[CooperativeRequestStatus],
    to_status: Optional[CooperativeRequestStatus],
    actor: WorkflowActor,
) -> CooperativeRequestActionLog:
    """
    Persist a workflow action history row.
    """
    ensure_actor_valid(actor)

    action_log = CooperativeRequestActionLog(
        request_id=request_obj.id,
        workflow_id=workflow.id if workflow else None,
        step_id=step.id if step else None,
        action=action,
        note=note,
        from_status=from_status,
        to_status=to_status,
        acted_by_user_id=actor.user_id,
        acted_by_contributor_id=actor.contributor_id,
        acted_at=utcnow(),
    )
    db.add(action_log)
    db.flush()
    return action_log


# -----------------------------------------------------------------------------
# Step metrics
# -----------------------------------------------------------------------------
def get_step_metrics(
    db: Session,
    *,
    request_id: int,
    step_id: int,
) -> StepApprovalMetrics:
    """
    Aggregate prior actions for a request step.
    """
    logs = (
        db.query(CooperativeRequestActionLog)
        .filter(
            CooperativeRequestActionLog.request_id == request_id,
            CooperativeRequestActionLog.step_id == step_id,
        )
        .order_by(CooperativeRequestActionLog.acted_at.asc(), CooperativeRequestActionLog.id.asc())
        .all()
    )

    approvals = 0
    rejections = 0
    returns = 0
    acted_user_ids: List[int] = []
    acted_contributor_ids: List[int] = []

    for log in logs:
        if log.acted_by_user_id is not None and log.acted_by_user_id not in acted_user_ids:
            acted_user_ids.append(log.acted_by_user_id)
        if log.acted_by_contributor_id is not None and log.acted_by_contributor_id not in acted_contributor_ids:
            acted_contributor_ids.append(log.acted_by_contributor_id)

        if log.action == CooperativeApprovalAction.APPROVE:
            approvals += 1
        elif log.action == CooperativeApprovalAction.REJECT:
            rejections += 1
        elif log.action == CooperativeApprovalAction.RETURN:
            returns += 1

    return StepApprovalMetrics(
        approvals=approvals,
        rejections=rejections,
        returns=returns,
        acted_user_ids=acted_user_ids,
        acted_contributor_ids=acted_contributor_ids,
    )


def has_actor_already_acted_on_step(
    db: Session,
    *,
    request_id: int,
    step_id: int,
    actor: WorkflowActor,
) -> bool:
    """
    Prevent duplicate action from the same actor on the same step.
    """
    ensure_actor_valid(actor)

    filters = [
        CooperativeRequestActionLog.request_id == request_id,
        CooperativeRequestActionLog.step_id == step_id,
        CooperativeRequestActionLog.action.in_([
            CooperativeApprovalAction.APPROVE,
            CooperativeApprovalAction.REJECT,
            CooperativeApprovalAction.RETURN,
        ]),
    ]

    if actor.user_id is not None:
        filters.append(CooperativeRequestActionLog.acted_by_user_id == actor.user_id)
    else:
        filters.append(CooperativeRequestActionLog.acted_by_contributor_id == actor.contributor_id)

    return db.query(CooperativeRequestActionLog.id).filter(*filters).first() is not None


# -----------------------------------------------------------------------------
# Status helpers
# -----------------------------------------------------------------------------
def _mark_request_as_in_review(request_obj: CooperativeRequest, workflow: CooperativeRequestWorkflow) -> None:
    """
    Put request/workflow into active review state.
    """
    if request_obj.status in {
        CooperativeRequestStatus.DRAFT,
        CooperativeRequestStatus.SUBMITTED,
        CooperativeRequestStatus.RETURNED_FOR_CORRECTION,
    }:
        request_obj.status = CooperativeRequestStatus.PENDING_APPROVAL

    if workflow.status in {
        CooperativeApprovalWorkflowStatus.DRAFT,
        CooperativeApprovalWorkflowStatus.SUBMITTED,
        CooperativeApprovalWorkflowStatus.RETURNED,
    }:
        workflow.status = CooperativeApprovalWorkflowStatus.IN_REVIEW


def _mark_request_approved(request_obj: CooperativeRequest, workflow: CooperativeRequestWorkflow) -> None:
    """
    Final approval state.
    """
    request_obj.status = CooperativeRequestStatus.APPROVED
    request_obj.completed_at = utcnow()

    workflow.status = CooperativeApprovalWorkflowStatus.APPROVED
    workflow.completed_at = utcnow()
    workflow.current_step_id = None


def _mark_request_rejected(request_obj: CooperativeRequest, workflow: CooperativeRequestWorkflow) -> None:
    """
    Final rejection state.
    """
    request_obj.status = CooperativeRequestStatus.REJECTED
    request_obj.completed_at = utcnow()

    workflow.status = CooperativeApprovalWorkflowStatus.REJECTED
    workflow.completed_at = utcnow()
    workflow.current_step_id = None


def _mark_request_returned(request_obj: CooperativeRequest, workflow: CooperativeRequestWorkflow) -> None:
    """
    Returned for correction state.
    """
    request_obj.status = CooperativeRequestStatus.RETURNED_FOR_CORRECTION
    workflow.status = CooperativeApprovalWorkflowStatus.RETURNED
    workflow.current_step_id = None


def _mark_request_partially_approved(request_obj: CooperativeRequest) -> None:
    """
    Intermediate state between steps.
    """
    request_obj.status = CooperativeRequestStatus.PARTIALLY_APPROVED


# -----------------------------------------------------------------------------
# Submit / initialize
# -----------------------------------------------------------------------------
def submit_request_to_workflow(
    db: Session,
    *,
    request_obj: CooperativeRequest,
    actor: WorkflowActor,
    flow_id: Optional[int] = None,
    domain_obj: Optional[Any] = None,
    extra_context: Optional[Dict[str, Any]] = None,
    note: Optional[str] = None,
    after_submit_sync: Optional[DomainSyncCallback] = None,
) -> CooperativeRequestWorkflow:
    """
    Submit a cooperative request into workflow.

    Behavior
    --------
    - resolve/create workflow row
    - resolve approval flow
    - filter applicable steps
    - assign first applicable step as current_step
    - update request/workflow statuses
    - write SUBMIT action log
    - optionally call domain sync callback
    """
    ensure_actor_valid(actor)

    if request_obj.status not in {
        CooperativeRequestStatus.DRAFT,
        CooperativeRequestStatus.RETURNED_FOR_CORRECTION,
    }:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Only requests in DRAFT or RETURNED_FOR_CORRECTION can be submitted. Current status: {enum_value(request_obj.status)}",
        )

    workflow = get_or_create_request_workflow(db, request_obj=request_obj)

    flow = (
        get_flow_by_id(db, program_id=request_obj.program_id, flow_id=flow_id)
        if flow_id is not None
        else resolve_default_flow(db, program_id=request_obj.program_id, request_type=request_obj.request_type)
    )

    applicable_steps = get_applicable_steps(
        flow,
        request_obj=request_obj,
        domain_obj=domain_obj,
        extra_context=extra_context,
    )

    first_step = applicable_steps[0]

    from_status = request_obj.status

    request_obj.submitted_at = utcnow()
    request_obj.submitted_by_user_id = actor.user_id if actor.user_id is not None else request_obj.submitted_by_user_id
    request_obj.status = CooperativeRequestStatus.SUBMITTED

    workflow.flow_id = flow.id
    workflow.current_step_id = first_step.id
    workflow.submitted_at = request_obj.submitted_at
    workflow.status = CooperativeApprovalWorkflowStatus.SUBMITTED
    workflow.completed_at = None

    _mark_request_as_in_review(request_obj, workflow)

    log_workflow_action(
        db,
        request_obj=request_obj,
        workflow=workflow,
        step=first_step,
        action=CooperativeApprovalAction.SUBMIT,
        note=note or "Request submitted into cooperative approval workflow.",
        from_status=from_status,
        to_status=request_obj.status,
        actor=actor,
    )

    if after_submit_sync:
        after_submit_sync(db, request_obj, workflow)

    try:
        logging_helper.log_audit(
            db_session=db,
            user_id=actor.user_id,
            action=ActionEnum.APPROVE if False else ActionEnum.UPDATE,
            model="CooperativeRequestWorkflow",
            model_id=workflow.id,
            changes={
                "action": "submit_request_to_workflow",
                "request_id": request_obj.id,
                "flow_id": flow.id,
                "current_step_id": first_step.id,
                "request_status": enum_value(request_obj.status),
                "workflow_status": enum_value(workflow.status),
            },
            auto_commit=False,
        )
    except Exception:
        # Audit failure should not break the business path
        logging_helper.log_warning(
            f"Audit log failed while submitting cooperative request {request_obj.id} to workflow."
        )

    db.flush()
    return workflow


# -----------------------------------------------------------------------------
# Approve / reject / return / comment
# -----------------------------------------------------------------------------
def approve_current_step(
    db: Session,
    *,
    request_obj: CooperativeRequest,
    actor: WorkflowActor,
    domain_obj: Optional[Any] = None,
    extra_context: Optional[Dict[str, Any]] = None,
    note: Optional[str] = None,
    on_step_approved: Optional[ActionCallback] = None,
    on_final_approved: Optional[DomainSyncCallback] = None,
    on_intermediate_advanced: Optional[DomainSyncCallback] = None,
) -> CooperativeRequestWorkflow:
    """
    Approve the current workflow step.

    Rules handled here
    ------------------
    - request must have active workflow and current step
    - actor must be assigned/eligible for current step
    - actor cannot act twice on same step
    - if current step approval threshold is satisfied:
        * move to next applicable step, or
        * finalize approval if this was the last applicable step
    """
    ensure_actor_valid(actor)

    workflow = get_or_create_request_workflow(db, request_obj=request_obj)
    current_step = workflow.current_step

    if workflow.status not in {
        CooperativeApprovalWorkflowStatus.SUBMITTED,
        CooperativeApprovalWorkflowStatus.IN_REVIEW,
        CooperativeApprovalWorkflowStatus.RETURNED,
    }:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Workflow is not in an approvable state. Current workflow status: {enum_value(workflow.status)}",
        )

    if not current_step:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This request has no current workflow step to approve.",
        )

    if not is_actor_assigned_to_step(db, step=current_step, actor=actor):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="The current actor is not eligible to approve this workflow step.",
        )

    if has_actor_already_acted_on_step(db, request_id=request_obj.id, step_id=current_step.id, actor=actor):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This actor has already acted on the current workflow step.",
        )

    applicable_steps = get_applicable_steps(
        workflow.flow,
        request_obj=request_obj,
        domain_obj=domain_obj,
        extra_context=extra_context,
    )

    from_status = request_obj.status

    log_workflow_action(
        db,
        request_obj=request_obj,
        workflow=workflow,
        step=current_step,
        action=CooperativeApprovalAction.APPROVE,
        note=note or "Workflow step approved.",
        from_status=from_status,
        to_status=from_status,
        actor=actor,
    )

    metrics = get_step_metrics(db, request_id=request_obj.id, step_id=current_step.id)

    if on_step_approved:
        on_step_approved(
            db,
            request_obj,
            workflow,
            {
                "step": current_step,
                "metrics": {
                    "approvals": metrics.approvals,
                    "rejections": metrics.rejections,
                    "returns": metrics.returns,
                },
                "actor": {
                    "user_id": actor.user_id,
                    "contributor_id": actor.contributor_id,
                },
            },
        )

    # require_all means all available candidates should approve.
    # For explicit contributor/user assignees this is clear.
    # For role-based users it becomes dynamic, so we compute from current active
    # candidates at action time.
    if current_step.require_all:
        total_candidate_count = (
            len(resolve_step_candidate_users(db, step=current_step))
            + len(resolve_step_candidate_contributors(db, step=current_step))
        )
        required_approvals = max(total_candidate_count, current_step.min_approvals or 1)
    else:
        required_approvals = max(current_step.min_approvals or 1, 1)

    # Optional steps can be bypassed, but once an approval exists we still treat
    # it as completed by threshold logic.
    step_completed = metrics.approvals >= required_approvals

    if not step_completed:
        _mark_request_as_in_review(request_obj, workflow)
        db.flush()
        return workflow

    next_step = get_next_applicable_step(
        applicable_steps,
        current_step_id=current_step.id,
    )

    if next_step is None or current_step.is_final:
        _mark_request_approved(request_obj, workflow)
        if on_final_approved:
            on_final_approved(db, request_obj, workflow)
    else:
        workflow.current_step_id = next_step.id
        workflow.status = CooperativeApprovalWorkflowStatus.IN_REVIEW
        _mark_request_partially_approved(request_obj)
        if on_intermediate_advanced:
            on_intermediate_advanced(db, request_obj, workflow)

    try:
        logging_helper.log_audit(
            db_session=db,
            user_id=actor.user_id,
            action=ActionEnum.APPROVE,
            model="CooperativeRequest",
            model_id=request_obj.id,
            changes={
                "action": "approve_current_step",
                "step_id": current_step.id,
                "next_step_id": workflow.current_step_id,
                "request_status": enum_value(request_obj.status),
                "workflow_status": enum_value(workflow.status),
            },
            auto_commit=False,
        )
    except Exception:
        logging_helper.log_warning(
            f"Audit log failed while approving cooperative request {request_obj.id} step {current_step.id}."
        )

    db.flush()
    return workflow


def reject_current_step(
    db: Session,
    *,
    request_obj: CooperativeRequest,
    actor: WorkflowActor,
    note: str,
    on_rejected: Optional[DomainSyncCallback] = None,
) -> CooperativeRequestWorkflow:
    """
    Reject the current workflow step and terminate the request workflow.
    """
    ensure_actor_valid(actor)

    workflow = get_or_create_request_workflow(db, request_obj=request_obj)
    current_step = workflow.current_step

    if not current_step:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This request has no current workflow step to reject.",
        )

    if not is_actor_assigned_to_step(db, step=current_step, actor=actor):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="The current actor is not eligible to reject this workflow step.",
        )

    if has_actor_already_acted_on_step(db, request_id=request_obj.id, step_id=current_step.id, actor=actor):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This actor has already acted on the current workflow step.",
        )

    from_status = request_obj.status
    _mark_request_rejected(request_obj, workflow)

    log_workflow_action(
        db,
        request_obj=request_obj,
        workflow=workflow,
        step=current_step,
        action=CooperativeApprovalAction.REJECT,
        note=note,
        from_status=from_status,
        to_status=request_obj.status,
        actor=actor,
    )

    if on_rejected:
        on_rejected(db, request_obj, workflow)

    try:
        logging_helper.log_audit(
            db_session=db,
            user_id=actor.user_id,
            action=ActionEnum.REJECT,
            model="CooperativeRequest",
            model_id=request_obj.id,
            changes={
                "action": "reject_current_step",
                "step_id": current_step.id,
                "request_status": enum_value(request_obj.status),
                "workflow_status": enum_value(workflow.status),
                "note": note,
            },
            auto_commit=False,
        )
    except Exception:
        logging_helper.log_warning(
            f"Audit log failed while rejecting cooperative request {request_obj.id}."
        )

    db.flush()
    return workflow


def return_current_step_for_correction(
    db: Session,
    *,
    request_obj: CooperativeRequest,
    actor: WorkflowActor,
    note: str,
    on_returned: Optional[DomainSyncCallback] = None,
) -> CooperativeRequestWorkflow:
    """
    Return the request for correction.

    The workflow current_step is cleared so the request owner can correct and
    re-submit later. On re-submit, the same flow is re-evaluated from the first
    applicable step.
    """
    ensure_actor_valid(actor)

    workflow = get_or_create_request_workflow(db, request_obj=request_obj)
    current_step = workflow.current_step

    if not current_step:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This request has no current workflow step to return.",
        )

    if not is_actor_assigned_to_step(db, step=current_step, actor=actor):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="The current actor is not eligible to return this workflow step.",
        )

    from_status = request_obj.status
    _mark_request_returned(request_obj, workflow)

    log_workflow_action(
        db,
        request_obj=request_obj,
        workflow=workflow,
        step=current_step,
        action=CooperativeApprovalAction.RETURN,
        note=note,
        from_status=from_status,
        to_status=request_obj.status,
        actor=actor,
    )

    if on_returned:
        on_returned(db, request_obj, workflow)

    try:
        logging_helper.log_audit(
            db_session=db,
            user_id=actor.user_id,
            action=ActionEnum.UPDATE,
            model="CooperativeRequest",
            model_id=request_obj.id,
            changes={
                "action": "return_current_step_for_correction",
                "step_id": current_step.id,
                "request_status": enum_value(request_obj.status),
                "workflow_status": enum_value(workflow.status),
                "note": note,
            },
            auto_commit=False,
        )
    except Exception:
        logging_helper.log_warning(
            f"Audit log failed while returning cooperative request {request_obj.id}."
        )

    db.flush()
    return workflow


def add_workflow_comment(
    db: Session,
    *,
    request_obj: CooperativeRequest,
    actor: WorkflowActor,
    note: str,
) -> CooperativeRequestActionLog:
    """
    Add a non-terminal workflow comment entry.

    This is useful for internal review notes that should appear in action history
    without changing the workflow state.
    """
    ensure_actor_valid(actor)

    workflow = get_or_create_request_workflow(db, request_obj=request_obj)

    action_log = log_workflow_action(
        db,
        request_obj=request_obj,
        workflow=workflow,
        step=workflow.current_step,
        action=CooperativeApprovalAction.COMMENT,
        note=note,
        from_status=request_obj.status,
        to_status=request_obj.status,
        actor=actor,
    )

    try:
        logging_helper.log_audit(
            db_session=db,
            user_id=actor.user_id,
            action=ActionEnum.UPDATE,
            model="CooperativeRequestActionLog",
            model_id=action_log.id,
            changes={
                "action": "add_workflow_comment",
                "request_id": request_obj.id,
                "step_id": workflow.current_step_id,
                "note": note,
            },
            auto_commit=False,
        )
    except Exception:
        logging_helper.log_warning(
            f"Audit log failed while commenting on cooperative request {request_obj.id}."
        )

    db.flush()
    return action_log


# -----------------------------------------------------------------------------
# Read helpers / approval details payload
# -----------------------------------------------------------------------------
def _build_user_summary(user: Optional[User]) -> Optional[Dict[str, Any]]:
    if not user:
        return None

    full_name_parts = [user.first_name, user.last_name]
    full_name = " ".join([part for part in full_name_parts if part]).strip()

    return {
        "id": user.id,
        "full_name": full_name or None,
        "email": user.email,
    }


def _build_contributor_summary(contributor: Optional[CooperativeContributor]) -> Optional[Dict[str, Any]]:
    if not contributor:
        return None

    user = contributor.user
    user_name = None
    user_email = None

    if user:
        user_name = " ".join(
            [part for part in [user.first_name, user.last_name] if part]
        ).strip() or None
        user_email = user.email

    return {
        "id": contributor.id,
        "membership_no": contributor.membership_no,
        "member_type": enum_value(contributor.member_type),
        "membership_class": enum_value(contributor.membership_class),
        "member_status": enum_value(contributor.member_status),
        "user_full_name": user_name,
        "user_email": user_email,
    }


def _format_duration_between(
    previous_at: Optional[datetime],
    current_at: Optional[datetime],
) -> str:
    if not previous_at or not current_at:
        return "0days 0hours 0mins 0secs"

    seconds = int((current_at - previous_at).total_seconds())
    if seconds < 0:
        seconds = 0

    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    mins, secs = divmod(rem, 60)
    return f"{days}days {hours}hours {mins}mins {secs}secs"


def build_cooperative_approval_details(
    db: Session,
    *,
    request_obj: CooperativeRequest,
    domain_obj: Optional[Any] = None,
    extra_context: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Build a generic approval details payload for a cooperative request.

    Returns a structure like:
    {
        "request_id": 1,
        "request_no": "...",
        "request_type": "LOAN",
        "request_status": "PENDING_APPROVAL",
        "workflow_status": "IN_REVIEW",
        "step_count": 4,
        "completed_steps": 1,
        "progress_percentage": 25.0,
        "is_completed": false,
        "approval_history": [...],
        "current_step": {...} | None,
        "next_step": {...} | None,
    }

    Similar in spirit to the vendor helper, but aligned to the cooperative
    request/workflow schema. 
    """
    workflow = (
        db.query(CooperativeRequestWorkflow)
        .options(
            joinedload(CooperativeRequestWorkflow.flow)
            .selectinload(CooperativeRequestApprovalFlow.steps)
            .selectinload(CooperativeRequestApprovalStep.assignees),
            joinedload(CooperativeRequestWorkflow.current_step),
        )
        .filter(CooperativeRequestWorkflow.request_id == request_obj.id)
        .first()
    )

    if not workflow:
        workflow = request_obj.workflow

    flow = workflow.flow if workflow and workflow.flow else None

    applicable_steps: List[CooperativeRequestApprovalStep] = []
    if flow:
        applicable_steps = get_applicable_steps(
            flow,
            request_obj=request_obj,
            domain_obj=domain_obj,
            extra_context=extra_context,
        )

    logs = (
        db.query(CooperativeRequestActionLog)
        .options(
            joinedload(CooperativeRequestActionLog.step),
            joinedload(CooperativeRequestActionLog.acted_by_user),
            joinedload(CooperativeRequestActionLog.acted_by_contributor)
            .joinedload(CooperativeContributor.user),
        )
        .filter(CooperativeRequestActionLog.request_id == request_obj.id)
        .order_by(CooperativeRequestActionLog.acted_at.asc(), CooperativeRequestActionLog.id.asc())
        .all()
    )

    approval_history: List[Dict[str, Any]] = []
    previous_at = request_obj.submitted_at or request_obj.date_created

    if request_obj.submitted_at is not None:
        approval_history.append(
            {
                "action_log_id": None,
                "step_id": workflow.current_step_id if workflow and workflow.current_step_id else None,
                "step_name": "Submitted",
                "action": "SUBMIT",
                "note": "Request submitted into workflow.",
                "from_status": "DRAFT",
                "to_status": enum_value(request_obj.status),
                "acted_by_user": _build_user_summary(request_obj.submitted_by_user),
                "acted_by_contributor": _build_contributor_summary(request_obj.contributor),
                "acted_at": request_obj.submitted_at,
                "duration_from_previous": "0days 0hours 0mins 0secs",
            }
        )

    for log in logs:
        current_at = log.acted_at
        approval_history.append(
            {
                "action_log_id": log.id,
                "step_id": log.step_id,
                "step_name": log.step.name if log.step else None,
                "action": enum_value(log.action),
                "note": log.note,
                "from_status": enum_value(log.from_status),
                "to_status": enum_value(log.to_status),
                "acted_by_user": _build_user_summary(log.acted_by_user),
                "acted_by_contributor": _build_contributor_summary(log.acted_by_contributor),
                "acted_at": current_at,
                "duration_from_previous": _format_duration_between(previous_at, current_at),
            }
        )
        previous_at = current_at

    current_step_payload: Optional[Dict[str, Any]] = None
    next_step_payload: Optional[Dict[str, Any]] = None

    if workflow and workflow.current_step:
        current_users = resolve_step_candidate_users(db, step=workflow.current_step)
        current_contributors = resolve_step_candidate_contributors(db, step=workflow.current_step)

        current_step_payload = {
            "id": workflow.current_step.id,
            "step_order": workflow.current_step.step_order,
            "name": workflow.current_step.name,
            "role": enum_value(workflow.current_step.role),
            "min_approvals": workflow.current_step.min_approvals,
            "require_all": workflow.current_step.require_all,
            "is_final": workflow.current_step.is_final,
            "is_optional": workflow.current_step.is_optional,
            "candidate_users": [_build_user_summary(user) for user in current_users],
            "candidate_contributors": [
                _build_contributor_summary(contributor) for contributor in current_contributors
            ],
        }

    if applicable_steps:
        current_step_id = workflow.current_step_id if workflow else None
        next_step = get_next_applicable_step(applicable_steps, current_step_id=current_step_id)
        if next_step and (not workflow or next_step.id != workflow.current_step_id):
            next_step_payload = {
                "id": next_step.id,
                "step_order": next_step.step_order,
                "name": next_step.name,
                "role": enum_value(next_step.role),
                "min_approvals": next_step.min_approvals,
                "require_all": next_step.require_all,
                "is_final": next_step.is_final,
                "is_optional": next_step.is_optional,
                "candidate_users": [
                    _build_user_summary(user)
                    for user in resolve_step_candidate_users(db, step=next_step)
                ],
                "candidate_contributors": [
                    _build_contributor_summary(contributor)
                    for contributor in resolve_step_candidate_contributors(db, step=next_step)
                ],
            }

    completed_steps = len({
        log.step_id
        for log in logs
        if log.action == CooperativeApprovalAction.APPROVE and log.step_id is not None
    })
    step_count = len(applicable_steps)
    progress_percentage = round((completed_steps / step_count) * 100, 1) if step_count > 0 else 0.0
    is_completed = (
        workflow is not None
        and workflow.status == CooperativeApprovalWorkflowStatus.APPROVED
    )

    return {
        "request_id": request_obj.id,
        "request_no": request_obj.request_no,
        "request_type": enum_value(request_obj.request_type),
        "request_status": enum_value(request_obj.status),
        "workflow_status": enum_value(workflow.status) if workflow else None,
        "submitted_at": request_obj.submitted_at,
        "completed_at": request_obj.completed_at,
        "step_count": step_count,
        "completed_steps": completed_steps,
        "progress_percentage": progress_percentage,
        "is_completed": is_completed,
        "approval_history": approval_history,
        "current_step": current_step_payload,
        "next_step": next_step_payload,
    }


# -----------------------------------------------------------------------------
# Convenience guards for repositories
# -----------------------------------------------------------------------------
def assert_request_is_actionable(request_obj: CooperativeRequest) -> None:
    """
    Guard commonly used before workflow actions.
    """
    if request_obj.status in {
        CooperativeRequestStatus.APPROVED,
        CooperativeRequestStatus.REJECTED,
        CooperativeRequestStatus.CANCELLED,
        CooperativeRequestStatus.COMPLETED,
    }:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Workflow action is not allowed because the request is already in terminal status: {enum_value(request_obj.status)}",
        )


def assert_request_owner_or_submitter(
    *,
    request_obj: CooperativeRequest,
    user_id: Optional[int],
    contributor_id: Optional[int],
) -> None:
    """
    Optional helper repositories may use when enforcing who can re-submit or edit.
    """
    owner_match = user_id is not None and request_obj.owner_user_id == user_id
    submitter_match = user_id is not None and request_obj.submitted_by_user_id == user_id
    contributor_match = contributor_id is not None and request_obj.contributor_id == contributor_id

    if not any([owner_match, submitter_match, contributor_match]):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="The current actor is not allowed to manage this cooperative request.",
        )


# -----------------------------------------------------------------------------
# Public exports
# -----------------------------------------------------------------------------
__all__ = [
    "WorkflowActor",
    "StepApprovalMetrics",
    "build_cooperative_approval_details",
    "submit_request_to_workflow",
    "approve_current_step",
    "reject_current_step",
    "return_current_step_for_correction",
    "add_workflow_comment",
    "resolve_default_flow",
    "get_flow_by_id",
    "get_applicable_steps",
    "get_next_applicable_step",
    "resolve_step_candidate_users",
    "resolve_step_candidate_contributors",
    "is_actor_assigned_to_step",
    "get_or_create_request_workflow",
    "log_workflow_action",
    "get_step_metrics",
    "has_actor_already_acted_on_step",
    "assert_request_is_actionable",
    "assert_request_owner_or_submitter",
]