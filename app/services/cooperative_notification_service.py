# services/cooperative_notification_services.py
from __future__ import annotations

"""
services/cooperative_notification_services.py

Service layer for the Cooperative Notification Module.

Purpose
-------
This service orchestrates notification workflows such as:
- in-app listing
- unread count
- mark as read
- mark all as read
- event-driven notification creation
- immediate delivery attempts for supported channels
- state recording for SENT / FAILED / READ
- audit logging coordination

Channel delivery behavior
-------------------------
1. IN_APP
   - A row is created and immediately marked SENT because it is now available
     in the recipient's in-app inbox.
   - It becomes READ when the user explicitly marks it read.

2. EMAIL
   - A row is created in PENDING state.
   - If dispatch_now=True, the service attempts SMTP delivery using the
     existing send_email(...) helper.
   - Success => SENT
   - Failure => FAILED with error_message

3. SMS / WHATSAPP
   - The model and schema support these channels now.
   - Since no dedicated provider utility was supplied in the uploaded files,
     dispatch_now=True will currently mark such rows FAILED with a clear
     explanatory error_message.
   - If dispatch_now=False, the rows remain PENDING so a future worker/gateway
     can process them later.

Authorization note
------------------
The service includes basic role checks for administrative actions using the
same repository role-check style already used in your contribution module.
"""

import json
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException, status

from app.mail_utils.smtp_util import send_email
from app.models.all_models import (
    ActionEnum,
    CooperativeNotification,
    CooperativeNotificationChannel,
    CooperativeNotificationStatus,
)
from app.repositories.cooperative_notification_repository import (
    CooperativeNotificationRepository,
)
from app.schemas.cooperative_notification_schemas import (
    CooperativeNotificationCreateIn,
    CooperativeNotificationEventIn,
    CooperativeNotificationEventResult,
    CooperativeNotificationListResponse,
    CooperativeNotificationMarkAllReadIn,
    CooperativeNotificationMarkReadIn,
    CooperativeNotificationUnreadCountResponse,
)


class CooperativeNotificationService:
    """
    Application service for cooperative notifications.
    """

    def __init__(self, repository: CooperativeNotificationRepository) -> None:
        """
        Initialize the service.

        Args:
            repository: Repository bound to the active DB session.
        """
        self.repository = repository

    # =========================================================================
    # INTERNAL HELPERS
    # =========================================================================

    @staticmethod
    def _serialize_for_audit(payload: Dict[str, Any]) -> str:
        """
        Safely serialize audit payloads.

        Args:
            payload: Dictionary to serialize.

        Returns:
            JSON string.
        """
        return json.dumps(payload, default=str)

    @staticmethod
    def _safe_strip(value: Optional[str]) -> Optional[str]:
        """
        Safely strip optional strings.

        Args:
            value: Optional string.

        Returns:
            Cleaned string or None.
        """
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    def _ensure_program_exists(self, program_id: int) -> None:
        """
        Validate that a cooperative program exists.

        Args:
            program_id: Program primary key.

        Raises:
            HTTPException: If program does not exist.
        """
        program = self.repository.get_program(program_id)
        if program is None:
            raise HTTPException(status_code=404, detail="Program not found.")

    def _ensure_admin_user(self, acting_user_id: int) -> None:
        """
        Enforce that the acting user is allowed to perform admin-style notification actions.

        Admin rules
        -----------
        A user is allowed when:
        - they exist, and
        - they are a superuser, or
        - they hold FINANCIAL_SECRETARY, PRESIDENT, or TREASURER

        Args:
            acting_user_id: Authenticated acting user ID.

        Raises:
            HTTPException: If the user is not permitted.
        """
        user = self.repository.get_user_by_id(acting_user_id)
        if user is None:
            raise HTTPException(status_code=404, detail="Acting user not found.")

        if user.is_superuser:
            return

        allowed_roles = ["FINANCIAL_SECRETARY", "PRESIDENT", "TREASURER"]
        if any(self.repository.user_has_role(acting_user_id, role) for role in allowed_roles):
            return

        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "You do not have permission to create or dispatch administrative "
                "notifications."
            ),
        )

    def _resolve_effective_recipient_scope(
        self,
        *,
        current_user_id: int,
        program_id: Optional[int] = None,
        contributor_id: Optional[int] = None,
        user_id: Optional[int] = None,
    ) -> Tuple[Optional[int], Optional[int], Optional[int]]:
        """
        Resolve safe recipient scope for self-service notification reads.

        Default behavior
        ----------------
        - If no explicit contributor_id/user_id is supplied, the current user's
          own user_id becomes the scope.
        - If the user has a linked contributor profile, that contributor_id is
          also added for convenience so contributor-linked rows are visible.

        Args:
            current_user_id: Authenticated user ID.
            program_id: Optional program filter.
            contributor_id: Optional explicit contributor recipient scope.
            user_id: Optional explicit user recipient scope.

        Returns:
            Tuple of (program_id, contributor_id, user_id).
        """
        resolved_user_id = user_id or current_user_id
        resolved_contributor_id = contributor_id

        if resolved_contributor_id is None:
            contributor = self.repository.get_contributor_by_user_id(current_user_id)
            if contributor is not None:
                resolved_contributor_id = contributor.id
                if program_id is None:
                    program_id = contributor.program_id

        return program_id, resolved_contributor_id, resolved_user_id

    def _assert_notification_access(
        self,
        notification: CooperativeNotification,
        *,
        current_user_id: int,
    ) -> None:
        """
        Ensure the current user is allowed to access or mutate a notification.

        Access is allowed when:
        - the notification belongs directly to the current user, or
        - the notification belongs to the current user's linked contributor record, or
        - the user is a superuser

        Args:
            notification: Target notification row.
            current_user_id: Authenticated user ID.

        Raises:
            HTTPException: If access is denied.
        """
        user = self.repository.get_user_by_id(current_user_id)
        if user is None:
            raise HTTPException(status_code=404, detail="Authenticated user not found.")

        if user.is_superuser:
            return

        if notification.user_id == current_user_id:
            return

        contributor = self.repository.get_contributor_by_user_id(current_user_id)
        if contributor is not None and notification.contributor_id == contributor.id:
            return

        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not allowed to access this notification.",
        )

    def _compose_email_html(
        self,
        *,
        recipient_name: Optional[str],
        subject: Optional[str],
        message: str,
    ) -> str:
        """
        Build a simple HTML email body.

        Args:
            recipient_name: Optional recipient display name.
            subject: Optional email subject.
            message: Main notification message.

        Returns:
            HTML email string.
        """
        safe_name = recipient_name or "Member"
        safe_subject = subject or "Notification"

        return f"""
        <html>
          <body style="font-family: Arial, sans-serif; color: #333; line-height: 1.6;">
            <p>Hello <strong>{safe_name}</strong>,</p>
            <p>{message}</p>
            <p><strong>{safe_subject}</strong></p>
            <p>Regards,<br>Cooperative App</p>
          </body>
        </html>
        """

    def _deliver_notification(
        self,
        notification: CooperativeNotification,
    ) -> CooperativeNotification:
        """
        Attempt delivery for a newly created notification.

        Channel rules
        -------------
        - IN_APP: mark immediately as SENT
        - EMAIL: attempt SMTP delivery
        - SMS: currently unsupported without provider integration
        - WHATSAPP: currently unsupported without provider integration

        Args:
            notification: Newly created notification row.

        Returns:
            Updated notification row reflecting delivery outcome.
        """
        if notification.channel == CooperativeNotificationChannel.IN_APP:
            # Once persisted, the in-app notification is effectively available
            # to the recipient's inbox, so we record it as SENT immediately.
            return self.repository.mark_notification_sent(notification)

        recipient_context = self.repository.get_notification_recipient_context(
            contributor_id=notification.contributor_id,
            user_id=notification.user_id,
        )

        if notification.channel == CooperativeNotificationChannel.EMAIL:
            recipient_email = recipient_context.get("recipient_email")
            if not recipient_email:
                return self.repository.mark_notification_failed(
                    notification,
                    error_message="Recipient email address is not available.",
                )

            try:
                ok = send_email(
                    recipient=recipient_email,
                    subject=notification.subject or "Cooperative Notification",
                    html_body=self._compose_email_html(
                        recipient_name=recipient_context.get("recipient_full_name"),
                        subject=notification.subject,
                        message=notification.message,
                    ),
                    plain_body=notification.message,
                )
                if ok:
                    return self.repository.mark_notification_sent(notification)

                return self.repository.mark_notification_failed(
                    notification,
                    error_message="SMTP delivery returned False.",
                )
            except Exception as exc:
                return self.repository.mark_notification_failed(
                    notification,
                    error_message=str(exc),
                )

        if notification.channel == CooperativeNotificationChannel.SMS:
            return self.repository.mark_notification_failed(
                notification,
                error_message=(
                    "SMS dispatch provider is not yet configured. "
                    "Keep dispatch_now=false to leave future SMS jobs pending."
                ),
            )

        if notification.channel == CooperativeNotificationChannel.WHATSAPP:
            return self.repository.mark_notification_failed(
                notification,
                error_message=(
                    "WhatsApp dispatch provider is not yet configured. "
                    "Keep dispatch_now=false to leave future WhatsApp jobs pending."
                ),
            )

        return self.repository.mark_notification_failed(
            notification,
            error_message="Unsupported notification channel.",
        )

    # =========================================================================
    # LIST / READ OPERATIONS
    # =========================================================================

    def list_my_in_app_notifications(
        self,
        *,
        current_user_id: int,
        program_id: Optional[int] = None,
        contributor_id: Optional[int] = None,
        user_id: Optional[int] = None,
        unread_only: bool = False,
        skip: int = 0,
        limit: int = 100,
    ) -> CooperativeNotificationListResponse:
        """
        List in-app notifications visible to the authenticated user.

        By default, the scope is resolved from the authenticated user's own
        user_id and linked contributor profile.

        Args:
            current_user_id: Authenticated user ID.
            program_id: Optional program filter.
            contributor_id: Optional explicit contributor scope.
            user_id: Optional explicit user scope.
            unread_only: Whether to return only unread notifications.
            skip: Pagination offset.
            limit: Pagination size.

        Returns:
            Notification list response with unread count metadata.
        """
        (
            resolved_program_id,
            resolved_contributor_id,
            resolved_user_id,
        ) = self._resolve_effective_recipient_scope(
            current_user_id=current_user_id,
            program_id=program_id,
            contributor_id=contributor_id,
            user_id=user_id,
        )

        items = self.repository.list_in_app_notifications(
            program_id=resolved_program_id,
            contributor_id=resolved_contributor_id,
            user_id=resolved_user_id,
            unread_only=unread_only,
            skip=skip,
            limit=limit,
        )

        # The repository filters with AND semantics.
        # To support the practical use case where some rows are attached by user_id
        # and others by contributor_id, we merge both result sets when both scopes exist.
        if resolved_contributor_id is not None and resolved_user_id is not None:
            user_items = self.repository.list_in_app_notifications(
                program_id=resolved_program_id,
                contributor_id=None,
                user_id=resolved_user_id,
                unread_only=unread_only,
                skip=0,
                limit=max(limit + skip, 500),
            )
            contributor_items = self.repository.list_in_app_notifications(
                program_id=resolved_program_id,
                contributor_id=resolved_contributor_id,
                user_id=None,
                unread_only=unread_only,
                skip=0,
                limit=max(limit + skip, 500),
            )

            merged: dict[int, CooperativeNotification] = {}
            for row in user_items + contributor_items:
                merged[row.id] = row

            ordered = sorted(
                merged.values(),
                key=lambda x: x.date_created,
                reverse=True,
            )
            total = len(ordered)
            items = ordered[skip: skip + limit]
            unread_count = sum(1 for row in ordered if row.read_at is None)
        else:
            total = self.repository.count_notifications(
                program_id=resolved_program_id,
                contributor_id=resolved_contributor_id,
                user_id=resolved_user_id,
                channel=CooperativeNotificationChannel.IN_APP,
                unread_only=unread_only,
            )
            unread_count = self.repository.count_in_app_unread(
                program_id=resolved_program_id,
                contributor_id=resolved_contributor_id,
                user_id=resolved_user_id,
            )

        return CooperativeNotificationListResponse(
            items=items,
            total=total,
            unread_count=unread_count,
            skip=skip,
            limit=limit,
        )

    def get_my_unread_count(
        self,
        *,
        current_user_id: int,
        program_id: Optional[int] = None,
        contributor_id: Optional[int] = None,
        user_id: Optional[int] = None,
    ) -> CooperativeNotificationUnreadCountResponse:
        """
        Get unread in-app notification count for the authenticated user.

        Args:
            current_user_id: Authenticated user ID.
            program_id: Optional program filter.
            contributor_id: Optional explicit contributor scope.
            user_id: Optional explicit user scope.

        Returns:
            Unread count response.
        """
        (
            resolved_program_id,
            resolved_contributor_id,
            resolved_user_id,
        ) = self._resolve_effective_recipient_scope(
            current_user_id=current_user_id,
            program_id=program_id,
            contributor_id=contributor_id,
            user_id=user_id,
        )

        if resolved_contributor_id is not None and resolved_user_id is not None:
            user_count = self.repository.count_in_app_unread(
                program_id=resolved_program_id,
                user_id=resolved_user_id,
            )
            contributor_count = self.repository.count_in_app_unread(
                program_id=resolved_program_id,
                contributor_id=resolved_contributor_id,
            )
            unread_count = user_count + contributor_count
        else:
            unread_count = self.repository.count_in_app_unread(
                program_id=resolved_program_id,
                contributor_id=resolved_contributor_id,
                user_id=resolved_user_id,
            )

        return CooperativeNotificationUnreadCountResponse(unread_count=unread_count)

    def get_notification_for_current_user(
        self,
        *,
        notification_id: int,
        current_user_id: int,
    ) -> CooperativeNotification:
        """
        Fetch one notification and enforce recipient access.

        Args:
            notification_id: Notification primary key.
            current_user_id: Authenticated user ID.

        Returns:
            Notification ORM row.

        Raises:
            HTTPException: If not found or access is denied.
        """
        notification = self.repository.get_notification_by_id(notification_id)
        if notification is None:
            raise HTTPException(status_code=404, detail="Notification not found.")

        self._assert_notification_access(notification, current_user_id=current_user_id)
        return notification

    # =========================================================================
    # MARK-AS-READ OPERATIONS
    # =========================================================================

    def mark_notification_as_read(
        self,
        *,
        notification_id: int,
        payload: Optional[CooperativeNotificationMarkReadIn],
        current_user_id: int,
    ) -> CooperativeNotification:
        """
        Mark a single notification as read.

        Args:
            notification_id: Notification primary key.
            payload: Optional mark-as-read payload.
            current_user_id: Authenticated user ID.

        Returns:
            Updated notification row.
        """
        notification = self.get_notification_for_current_user(
            notification_id=notification_id,
            current_user_id=current_user_id,
        )

        if notification.read_at is not None:
            return notification

        read_at = payload.read_at if payload and payload.read_at else None

        try:
            updated = self.repository.mark_notification_read(
                notification,
                read_at=read_at,
            )

            self.repository.create_audit_log(
                user_id=current_user_id,
                action=ActionEnum.UPDATE,
                model="CooperativeNotification",
                model_id=updated.id,
                changes=self._serialize_for_audit(
                    {
                        "status": updated.status.value,
                        "read_at": updated.read_at,
                    }
                ),
            )
            self.repository.commit()
            return updated

        except Exception as exc:
            self.repository.rollback()
            raise HTTPException(
                status_code=500,
                detail=f"Failed to mark notification as read: {exc}",
            ) from exc

    def mark_all_my_notifications_as_read(
        self,
        *,
        payload: CooperativeNotificationMarkAllReadIn,
        current_user_id: int,
    ) -> int:
        """
        Bulk mark matching in-app notifications as read for the authenticated user.

        Args:
            payload: Bulk read scope payload.
            current_user_id: Authenticated user ID.

        Returns:
            Number of affected notification rows.
        """
        (
            resolved_program_id,
            resolved_contributor_id,
            resolved_user_id,
        ) = self._resolve_effective_recipient_scope(
            current_user_id=current_user_id,
            program_id=payload.program_id,
            contributor_id=payload.contributor_id,
            user_id=payload.user_id,
        )

        try:
            affected_count = 0

            # Mark rows linked directly by user_id.
            if resolved_user_id is not None:
                affected_count += self.repository.mark_all_in_app_read(
                    program_id=resolved_program_id,
                    user_id=resolved_user_id,
                )

            # Mark rows linked via contributor_id.
            if resolved_contributor_id is not None:
                affected_count += self.repository.mark_all_in_app_read(
                    program_id=resolved_program_id,
                    contributor_id=resolved_contributor_id,
                )

            self.repository.create_audit_log(
                user_id=current_user_id,
                action=ActionEnum.UPDATE,
                model="CooperativeNotification",
                model_id=0,
                changes=self._serialize_for_audit(
                    {
                        "bulk_mark_read": True,
                        "affected_count": affected_count,
                        "program_id": resolved_program_id,
                        "contributor_id": resolved_contributor_id,
                        "user_id": resolved_user_id,
                    }
                ),
            )

            self.repository.commit()
            return affected_count

        except Exception as exc:
            self.repository.rollback()
            raise HTTPException(
                status_code=500,
                detail=f"Failed to mark notifications as read: {exc}",
            ) from exc

    # =========================================================================
    # CREATE / DISPATCH OPERATIONS
    # =========================================================================

    def create_notification(
        self,
        *,
        payload: CooperativeNotificationCreateIn,
        acting_user_id: int,
    ) -> CooperativeNotification:
        """
        Create one notification and optionally dispatch it immediately.

        Args:
            payload: Notification creation payload.
            acting_user_id: Acting authenticated user ID.

        Returns:
            Created notification row after possible delivery state transition.
        """
        self._ensure_admin_user(acting_user_id)
        self._ensure_program_exists(payload.program_id)

        if payload.contributor_id is not None:
            contributor = self.repository.get_contributor_by_id(payload.contributor_id)
            if contributor is None:
                raise HTTPException(status_code=404, detail="Contributor not found.")
            if contributor.program_id != payload.program_id:
                raise HTTPException(
                    status_code=400,
                    detail="Contributor does not belong to the supplied program.",
                )

        if payload.user_id is not None:
            user = self.repository.get_user_by_id(payload.user_id)
            if user is None:
                raise HTTPException(status_code=404, detail="Recipient user not found.")

        try:
            initial_status = (
                CooperativeNotificationStatus.PENDING
                if payload.dispatch_now and payload.channel != CooperativeNotificationChannel.IN_APP
                else CooperativeNotificationStatus.SENT
                if payload.channel == CooperativeNotificationChannel.IN_APP
                else CooperativeNotificationStatus.PENDING
            )

            notification = self.repository.create_notification(
                program_id=payload.program_id,
                contributor_id=payload.contributor_id,
                user_id=payload.user_id,
                channel=payload.channel,
                subject=payload.subject,
                message=payload.message,
                reference_table=payload.reference_table,
                reference_id=payload.reference_id,
                status=initial_status,
                scheduled_at=payload.scheduled_at,
                sent_at=datetime.utcnow() if payload.channel == CooperativeNotificationChannel.IN_APP else None,
            )

            if payload.dispatch_now:
                notification = self._deliver_notification(notification)

            self.repository.create_audit_log(
                user_id=acting_user_id,
                action=ActionEnum.CREATE,
                model="CooperativeNotification",
                model_id=notification.id,
                changes=self._serialize_for_audit(
                    {
                        "channel": notification.channel.value,
                        "status": notification.status.value,
                        "reference_table": notification.reference_table,
                        "reference_id": notification.reference_id,
                    }
                ),
            )

            self.repository.commit()
            return notification

        except HTTPException:
            self.repository.rollback()
            raise
        except Exception as exc:
            self.repository.rollback()
            raise HTTPException(
                status_code=500,
                detail=f"Failed to create notification: {exc}",
            ) from exc

    def create_notifications_for_event(
        self,
        *,
        payload: CooperativeNotificationEventIn,
        acting_user_id: int,
    ) -> CooperativeNotificationEventResult:
        """
        Create and optionally dispatch one notification per requested channel.

        Args:
            payload: Module event notification payload.
            acting_user_id: Acting authenticated user ID.

        Returns:
            Event result containing the created notification rows.
        """
        self._ensure_admin_user(acting_user_id)
        self._ensure_program_exists(payload.program_id)

        if payload.contributor_id is not None:
            contributor = self.repository.get_contributor_by_id(payload.contributor_id)
            if contributor is None:
                raise HTTPException(status_code=404, detail="Contributor not found.")
            if contributor.program_id != payload.program_id:
                raise HTTPException(
                    status_code=400,
                    detail="Contributor does not belong to the supplied program.",
                )

        if payload.user_id is not None:
            user = self.repository.get_user_by_id(payload.user_id)
            if user is None:
                raise HTTPException(status_code=404, detail="Recipient user not found.")

        created_rows: List[CooperativeNotification] = []

        try:
            for channel in payload.channels:
                row = self.repository.create_notification(
                    program_id=payload.program_id,
                    contributor_id=payload.contributor_id,
                    user_id=payload.user_id,
                    channel=channel,
                    subject=payload.subject,
                    message=payload.message,
                    reference_table=payload.reference_table,
                    reference_id=payload.reference_id,
                    status=CooperativeNotificationStatus.PENDING,
                    scheduled_at=payload.scheduled_at,
                )

                if payload.dispatch_now:
                    row = self._deliver_notification(row)

                created_rows.append(row)

                self.repository.create_audit_log(
                    user_id=acting_user_id,
                    action=ActionEnum.CREATE,
                    model="CooperativeNotification",
                    model_id=row.id,
                    changes=self._serialize_for_audit(
                        {
                            "channel": row.channel.value,
                            "status": row.status.value,
                            "reference_table": row.reference_table,
                            "reference_id": row.reference_id,
                        }
                    ),
                )

            self.repository.commit()
            return CooperativeNotificationEventResult(
                message="Notifications created successfully.",
                notifications=created_rows,
            )

        except HTTPException:
            self.repository.rollback()
            raise
        except Exception as exc:
            self.repository.rollback()
            raise HTTPException(
                status_code=500,
                detail=f"Failed to create event notifications: {exc}",
            ) from exc