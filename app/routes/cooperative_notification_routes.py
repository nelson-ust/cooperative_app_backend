# routes/cooperative_notification_routes.py
from __future__ import annotations

"""
routes/cooperative_notification_routes.py

API routes for the Cooperative Notification Module.

Purpose
-------
This module exposes HTTP endpoints for:
- in-app notification listing
- unread count retrieval
- get notification by ID
- mark a notification as read
- mark all notifications as read
- generic notification creation
- event-driven multi-channel notification creation

Route-layer responsibilities
----------------------------
The route layer is responsible for:
- request parsing
- dependency injection
- auth principal extraction
- response typing
- transport-level validation

Business rules remain inside the service layer.
"""

from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user
from app.db.database import get_db
from app.repositories.cooperative_notification_repository import (
    CooperativeNotificationRepository,
)
from app.schemas.cooperative_notification_schemas import (
    CooperativeNotificationActionResponse,
    CooperativeNotificationBulkActionResponse,
    CooperativeNotificationCreateIn,
    CooperativeNotificationEventIn,
    CooperativeNotificationEventResult,
    CooperativeNotificationListResponse,
    CooperativeNotificationMarkAllReadIn,
    CooperativeNotificationMarkReadIn,
    CooperativeNotificationRead,
    CooperativeNotificationUnreadCountResponse,
)
from app.services.cooperative_notification_service import (
    CooperativeNotificationService,
)

router = APIRouter(
    prefix="/cooperative/notifications",
    tags=["Cooperative Notifications"],
)


# ============================================================================
# DEPENDENCY HELPERS
# ============================================================================


def get_notification_service(
    db: Session = Depends(get_db),
) -> CooperativeNotificationService:
    """
    Provide a fully initialized notification service.

    Args:
        db: Active SQLAlchemy session.

    Returns:
        CooperativeNotificationService instance.
    """
    repository = CooperativeNotificationRepository(db)
    return CooperativeNotificationService(repository)


def _extract_current_user_id(current_user: Any) -> int:
    """
    Extract a user ID from the authenticated principal.

    Supports:
    - ORM user instance
    - Pydantic model with `.id`
    - dict-like principal with `id`

    Args:
        current_user: Authenticated principal.

    Returns:
        Integer user ID.

    Raises:
        HTTPException: If the user ID cannot be resolved.
    """
    if current_user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )

    if isinstance(current_user, dict):
        user_id = current_user.get("id")
        if user_id is not None:
            return int(user_id)

    user_id = getattr(current_user, "id", None)
    if user_id is not None:
        return int(user_id)

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Unable to resolve authenticated user ID.",
    )


# ============================================================================
# SELF-SERVICE / IN-APP ENDPOINTS
# ============================================================================


@router.get(
    "/cooperative/notifications/in-app",
    response_model=CooperativeNotificationListResponse,
    summary="List my in-app notifications",
)
def list_my_in_app_notifications(
    program_id: Optional[int] = Query(None, gt=0),
    contributor_id: Optional[int] = Query(None, gt=0),
    user_id: Optional[int] = Query(None, gt=0),
    unread_only: bool = Query(False),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    service: CooperativeNotificationService = Depends(get_notification_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeNotificationListResponse:
    """
    List the authenticated user's in-app notifications.

    Notes
    -----
    The service resolves the effective scope from the authenticated user and any
    linked contributor record, so callers usually do not need to provide
    contributor_id or user_id explicitly.
    """
    current_user_id = _extract_current_user_id(current_user)
    return service.list_my_in_app_notifications(
        current_user_id=current_user_id,
        program_id=program_id,
        contributor_id=contributor_id,
        user_id=user_id,
        unread_only=unread_only,
        skip=skip,
        limit=limit,
    )


@router.get(
    "/cooperative/notifications/in-app/unread-count",
    response_model=CooperativeNotificationUnreadCountResponse,
    summary="Get my unread in-app notification count",
)
def get_my_unread_count(
    program_id: Optional[int] = Query(None, gt=0),
    contributor_id: Optional[int] = Query(None, gt=0),
    user_id: Optional[int] = Query(None, gt=0),
    service: CooperativeNotificationService = Depends(get_notification_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeNotificationUnreadCountResponse:
    """
    Return unread in-app notification count for the authenticated user.
    """
    current_user_id = _extract_current_user_id(current_user)
    return service.get_my_unread_count(
        current_user_id=current_user_id,
        program_id=program_id,
        contributor_id=contributor_id,
        user_id=user_id,
    )


@router.get(
    "/cooperative/notifications/{notification_id}",
    response_model=CooperativeNotificationRead,
    summary="Get a notification by ID",
)
def get_notification(
    notification_id: int,
    service: CooperativeNotificationService = Depends(get_notification_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeNotificationRead:
    """
    Fetch one notification visible to the authenticated user.
    """
    current_user_id = _extract_current_user_id(current_user)
    notification = service.get_notification_for_current_user(
        notification_id=notification_id,
        current_user_id=current_user_id,
    )
    return CooperativeNotificationRead.model_validate(notification)


@router.post(
    "/cooperative/notifications/{notification_id}/mark-read",
    response_model=CooperativeNotificationActionResponse,
    summary="Mark a notification as read",
)
def mark_notification_as_read(
    notification_id: int,
    payload: Optional[CooperativeNotificationMarkReadIn] = None,
    service: CooperativeNotificationService = Depends(get_notification_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeNotificationActionResponse:
    """
    Mark a single notification as read.
    """
    current_user_id = _extract_current_user_id(current_user)
    updated = service.mark_notification_as_read(
        notification_id=notification_id,
        payload=payload,
        current_user_id=current_user_id,
    )
    return CooperativeNotificationActionResponse(
        message="Notification marked as read successfully.",
        notification=CooperativeNotificationRead.model_validate(updated),
    )


@router.post(
    "/cooperative/notifications/mark-all-read",
    response_model=CooperativeNotificationBulkActionResponse,
    summary="Mark all matching in-app notifications as read",
)
def mark_all_notifications_as_read(
    payload: CooperativeNotificationMarkAllReadIn,
    service: CooperativeNotificationService = Depends(get_notification_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeNotificationBulkActionResponse:
    """
    Bulk mark all matching in-app notifications as read for the authenticated user.
    """
    current_user_id = _extract_current_user_id(current_user)
    affected_count = service.mark_all_my_notifications_as_read(
        payload=payload,
        current_user_id=current_user_id,
    )
    return CooperativeNotificationBulkActionResponse(
        message="Notifications marked as read successfully.",
        affected_count=affected_count,
    )


# ============================================================================
# ADMIN / EVENT CREATION ENDPOINTS
# ============================================================================


@router.post(
    "/cooperative/notifications/",
    response_model=CooperativeNotificationActionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create one notification",
)
def create_notification(
    payload: CooperativeNotificationCreateIn,
    service: CooperativeNotificationService = Depends(get_notification_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeNotificationActionResponse:
    """
    Create one notification and optionally dispatch it immediately.
    """
    current_user_id = _extract_current_user_id(current_user)
    notification = service.create_notification(
        payload=payload,
        acting_user_id=current_user_id,
    )
    return CooperativeNotificationActionResponse(
        message="Notification created successfully.",
        notification=CooperativeNotificationRead.model_validate(notification),
    )


@router.post(
    "/cooperative/notifications/event",
    response_model=CooperativeNotificationEventResult,
    status_code=status.HTTP_201_CREATED,
    summary="Create notifications for a module event",
)
def create_notifications_for_event(
    payload: CooperativeNotificationEventIn,
    service: CooperativeNotificationService = Depends(get_notification_service),
    current_user: Any = Depends(get_current_user),
) -> CooperativeNotificationEventResult:
    """
    Create one notification per requested channel for a module event.

    Example originating tables:
    - cooperative_contributions
    - cooperative_loans
    - cooperative_withdrawal_requests
    - cooperative_expenses
    """
    current_user_id = _extract_current_user_id(current_user)
    return service.create_notifications_for_event(
        payload=payload,
        acting_user_id=current_user_id,
    )



