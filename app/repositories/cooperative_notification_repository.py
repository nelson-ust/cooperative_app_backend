# repositories/cooperative_notification_repository.py
from __future__ import annotations

"""
repositories/cooperative_notification_repository.py

Persistence repository for the Cooperative Notification Module.

Responsibilities
----------------
This repository centralizes all database-facing logic for notifications:
- notification lookup
- paginated in-app listing
- unread count
- mark as read
- mark all as read
- generic notification row creation
- sent/failed state recording
- recipient/program validation helpers
- audit log persistence helpers

Architectural boundary
----------------------
The repository does not:
- send emails
- send SMS
- send WhatsApp messages
- make HTTP decisions
- decide user authorization rules

Those responsibilities belong to the service and route layers.
"""

import datetime
from typing import Any, Dict, List, Optional, Sequence

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session, selectinload

from app.models.all_models import (
    ActionEnum,
    AuditLog,
    CooperativeContributor,
    CooperativeNotification,
    CooperativeNotificationChannel,
    CooperativeNotificationStatus,
    CooperativeProgram,
    Role,
    User,
    UserRoleAssociation,
)


class CooperativeNotificationRepository:
    """
    Repository for notification persistence and related recipient lookups.
    """

    def __init__(self, db: Session) -> None:
        """
        Initialize the repository with an active SQLAlchemy session.

        Args:
            db: Active ORM session.
        """
        self.db = db

    # =========================================================================
    # INTERNAL HELPERS
    # =========================================================================

    @staticmethod
    def _utcnow() -> datetime.datetime:
        """
        Return current UTC datetime.

        Returns:
            Naive UTC datetime for consistency with existing repository patterns.
        """
        return datetime.datetime.utcnow()

    # =========================================================================
    # TRANSACTION HELPERS
    # =========================================================================

    def commit(self) -> None:
        """
        Commit the current transaction.
        """
        self.db.commit()

    def rollback(self) -> None:
        """
        Roll back the current transaction.
        """
        self.db.rollback()

    # =========================================================================
    # PROGRAM / USER / CONTRIBUTOR LOOKUPS
    # =========================================================================

    def get_program(self, program_id: int) -> Optional[CooperativeProgram]:
        """
        Fetch a cooperative program by ID.

        Args:
            program_id: Program primary key.

        Returns:
            CooperativeProgram or None.
        """
        stmt = select(CooperativeProgram).where(CooperativeProgram.id == program_id)
        return self.db.execute(stmt).scalar_one_or_none()

    def get_user_by_id(self, user_id: int) -> Optional[User]:
        """
        Fetch a user by ID with common relationships preloaded.

        Args:
            user_id: User primary key.

        Returns:
            User or None.
        """
        stmt = (
            select(User)
            .options(
                selectinload(User.role_links).selectinload(UserRoleAssociation.role),
                selectinload(User.contributor_profile),
            )
            .where(User.id == user_id)
        )
        return self.db.execute(stmt).scalar_one_or_none()

    def user_has_role(self, user_id: int, role_code: str) -> bool:
        """
        Check whether a user has a given role.

        Args:
            user_id: User primary key.
            role_code: Role code such as FINANCIAL_SECRETARY.

        Returns:
            True when the user has the role, else False.
        """
        normalized_code = role_code.strip().upper()
        stmt = (
            select(func.count(UserRoleAssociation.id))
            .join(Role, Role.id == UserRoleAssociation.role_id)
            .where(
                UserRoleAssociation.user_id == user_id,
                Role.code == normalized_code,
            )
        )
        count = self.db.execute(stmt).scalar_one()
        return bool(count)

    def get_contributor_by_id(
        self,
        contributor_id: int,
        *,
        with_user: bool = True,
        with_program: bool = True,
    ) -> Optional[CooperativeContributor]:
        """
        Fetch a cooperative contributor by ID.

        Args:
            contributor_id: Contributor primary key.
            with_user: Whether to eager-load linked user.
            with_program: Whether to eager-load linked program.

        Returns:
            CooperativeContributor or None.
        """
        stmt = select(CooperativeContributor)

        options = []
        if with_user:
            options.append(selectinload(CooperativeContributor.user))
        if with_program:
            options.append(selectinload(CooperativeContributor.program))

        if options:
            stmt = stmt.options(*options)

        stmt = stmt.where(CooperativeContributor.id == contributor_id)
        return self.db.execute(stmt).scalar_one_or_none()

    def get_contributor_by_user_id(
        self,
        user_id: int,
        *,
        with_user: bool = True,
        with_program: bool = True,
    ) -> Optional[CooperativeContributor]:
        """
        Fetch a contributor linked to a user account.

        Args:
            user_id: Linked user ID.
            with_user: Whether to eager-load linked user.
            with_program: Whether to eager-load program.

        Returns:
            CooperativeContributor or None.
        """
        stmt = select(CooperativeContributor)
        options = []

        if with_user:
            options.append(selectinload(CooperativeContributor.user))
        if with_program:
            options.append(selectinload(CooperativeContributor.program))

        if options:
            stmt = stmt.options(*options)

        stmt = stmt.where(CooperativeContributor.user_id == user_id)
        return self.db.execute(stmt).scalar_one_or_none()

    # =========================================================================
    # NOTIFICATION LOOKUPS
    # =========================================================================

    def get_notification_by_id(
        self,
        notification_id: int,
    ) -> Optional[CooperativeNotification]:
        """
        Fetch a notification by ID with recipient relations preloaded.

        Args:
            notification_id: Notification primary key.

        Returns:
            CooperativeNotification or None.
        """
        stmt = (
            select(CooperativeNotification)
            .options(
                selectinload(CooperativeNotification.program),
                selectinload(CooperativeNotification.contributor).selectinload(
                    CooperativeContributor.user
                ),
                selectinload(CooperativeNotification.user),
            )
            .where(CooperativeNotification.id == notification_id)
        )
        return self.db.execute(stmt).scalar_one_or_none()

    def list_notifications(
        self,
        *,
        program_id: Optional[int] = None,
        contributor_id: Optional[int] = None,
        user_id: Optional[int] = None,
        channel: Optional[CooperativeNotificationChannel] = None,
        status: Optional[CooperativeNotificationStatus] = None,
        unread_only: bool = False,
        reference_table: Optional[str] = None,
        reference_id: Optional[int] = None,
        skip: int = 0,
        limit: int = 100,
    ) -> List[CooperativeNotification]:
        """
        List notifications with filters and pagination.

        Args:
            program_id: Optional program filter.
            contributor_id: Optional contributor recipient filter.
            user_id: Optional internal user recipient filter.
            channel: Optional channel filter.
            status: Optional status filter.
            unread_only: When True, only unread notifications are returned.
            reference_table: Optional originating table filter.
            reference_id: Optional originating record filter.
            skip: Pagination offset.
            limit: Pagination size.

        Returns:
            Matching notification rows.
        """
        stmt = (
            select(CooperativeNotification)
            .options(
                selectinload(CooperativeNotification.program),
                selectinload(CooperativeNotification.contributor).selectinload(
                    CooperativeContributor.user
                ),
                selectinload(CooperativeNotification.user),
            )
            .order_by(CooperativeNotification.date_created.desc())
        )

        if program_id is not None:
            stmt = stmt.where(CooperativeNotification.program_id == program_id)

        if contributor_id is not None:
            stmt = stmt.where(CooperativeNotification.contributor_id == contributor_id)

        if user_id is not None:
            stmt = stmt.where(CooperativeNotification.user_id == user_id)

        if channel is not None:
            stmt = stmt.where(CooperativeNotification.channel == channel)

        if status is not None:
            stmt = stmt.where(CooperativeNotification.status == status)

        if unread_only:
            stmt = stmt.where(CooperativeNotification.read_at.is_(None))

        if reference_table:
            stmt = stmt.where(CooperativeNotification.reference_table == reference_table)

        if reference_id is not None:
            stmt = stmt.where(CooperativeNotification.reference_id == reference_id)

        stmt = stmt.offset(skip).limit(limit)
        return list(self.db.execute(stmt).scalars().all())

    def count_notifications(
        self,
        *,
        program_id: Optional[int] = None,
        contributor_id: Optional[int] = None,
        user_id: Optional[int] = None,
        channel: Optional[CooperativeNotificationChannel] = None,
        status: Optional[CooperativeNotificationStatus] = None,
        unread_only: bool = False,
        reference_table: Optional[str] = None,
        reference_id: Optional[int] = None,
    ) -> int:
        """
        Count notifications with the same filters used by list_notifications.

        Args:
            program_id: Optional program filter.
            contributor_id: Optional contributor filter.
            user_id: Optional internal user recipient filter.
            channel: Optional channel filter.
            status: Optional status filter.
            unread_only: Whether to count only unread rows.
            reference_table: Optional source table filter.
            reference_id: Optional source record filter.

        Returns:
            Integer count.
        """
        stmt = select(func.count(CooperativeNotification.id))

        if program_id is not None:
            stmt = stmt.where(CooperativeNotification.program_id == program_id)

        if contributor_id is not None:
            stmt = stmt.where(CooperativeNotification.contributor_id == contributor_id)

        if user_id is not None:
            stmt = stmt.where(CooperativeNotification.user_id == user_id)

        if channel is not None:
            stmt = stmt.where(CooperativeNotification.channel == channel)

        if status is not None:
            stmt = stmt.where(CooperativeNotification.status == status)

        if unread_only:
            stmt = stmt.where(CooperativeNotification.read_at.is_(None))

        if reference_table:
            stmt = stmt.where(CooperativeNotification.reference_table == reference_table)

        if reference_id is not None:
            stmt = stmt.where(CooperativeNotification.reference_id == reference_id)

        return int(self.db.execute(stmt).scalar_one() or 0)

    def count_in_app_unread(
        self,
        *,
        program_id: Optional[int] = None,
        contributor_id: Optional[int] = None,
        user_id: Optional[int] = None,
    ) -> int:
        """
        Count unread in-app notifications for a recipient scope.

        Unread is defined as:
        - channel == IN_APP
        - read_at is NULL

        Args:
            program_id: Optional program filter.
            contributor_id: Optional contributor recipient filter.
            user_id: Optional internal user recipient filter.

        Returns:
            Integer unread count.
        """
        return self.count_notifications(
            program_id=program_id,
            contributor_id=contributor_id,
            user_id=user_id,
            channel=CooperativeNotificationChannel.IN_APP,
            unread_only=True,
        )

    def list_in_app_notifications(
        self,
        *,
        program_id: Optional[int] = None,
        contributor_id: Optional[int] = None,
        user_id: Optional[int] = None,
        unread_only: bool = False,
        skip: int = 0,
        limit: int = 100,
    ) -> List[CooperativeNotification]:
        """
        List in-app notifications for a recipient scope.

        Args:
            program_id: Optional program filter.
            contributor_id: Optional contributor recipient filter.
            user_id: Optional internal user recipient filter.
            unread_only: Whether to return only unread rows.
            skip: Pagination offset.
            limit: Pagination size.

        Returns:
            Notification rows ordered newest first.
        """
        return self.list_notifications(
            program_id=program_id,
            contributor_id=contributor_id,
            user_id=user_id,
            channel=CooperativeNotificationChannel.IN_APP,
            unread_only=unread_only,
            skip=skip,
            limit=limit,
        )

    # =========================================================================
    # NOTIFICATION WRITE OPERATIONS
    # =========================================================================

    def create_notification(
        self,
        *,
        program_id: int,
        contributor_id: Optional[int],
        user_id: Optional[int],
        channel: CooperativeNotificationChannel,
        subject: Optional[str],
        message: str,
        reference_table: Optional[str] = None,
        reference_id: Optional[int] = None,
        status: CooperativeNotificationStatus = CooperativeNotificationStatus.PENDING,
        scheduled_at: Optional[datetime.datetime] = None,
        sent_at: Optional[datetime.datetime] = None,
        read_at: Optional[datetime.datetime] = None,
        error_message: Optional[str] = None,
    ) -> CooperativeNotification:
        """
        Create and flush a notification row.

        Args:
            program_id: Program ID.
            contributor_id: Optional contributor recipient ID.
            user_id: Optional internal user recipient ID.
            channel: Delivery channel.
            subject: Optional subject line.
            message: Notification body.
            reference_table: Optional source table.
            reference_id: Optional source row ID.
            status: Initial notification status.
            scheduled_at: Optional scheduled time.
            sent_at: Optional delivery timestamp.
            read_at: Optional read timestamp.
            error_message: Optional failure reason.

        Returns:
            Newly created notification row.
        """
        row = CooperativeNotification(
            program_id=program_id,
            contributor_id=contributor_id,
            user_id=user_id,
            channel=channel,
            status=status,
            subject=subject,
            message=message,
            reference_table=reference_table,
            reference_id=reference_id,
            scheduled_at=scheduled_at,
            sent_at=sent_at,
            read_at=read_at,
            error_message=error_message,
        )
        self.db.add(row)
        self.db.flush()
        self.db.refresh(row)
        return row

    def mark_notification_sent(
        self,
        notification: CooperativeNotification,
        *,
        sent_at: Optional[datetime.datetime] = None,
    ) -> CooperativeNotification:
        """
        Mark a notification as sent.

        Args:
            notification: Target notification instance.
            sent_at: Optional explicit sent timestamp.

        Returns:
            Updated notification row.
        """
        notification.status = CooperativeNotificationStatus.SENT
        notification.sent_at = sent_at or self._utcnow()
        notification.error_message = None

        self.db.flush()
        self.db.refresh(notification)
        return notification

    def mark_notification_failed(
        self,
        notification: CooperativeNotification,
        *,
        error_message: Optional[str],
    ) -> CooperativeNotification:
        """
        Mark a notification as failed.

        Args:
            notification: Target notification instance.
            error_message: Failure reason.

        Returns:
            Updated notification row.
        """
        notification.status = CooperativeNotificationStatus.FAILED
        notification.error_message = error_message
        notification.sent_at = None

        self.db.flush()
        self.db.refresh(notification)
        return notification

    def mark_notification_read(
        self,
        notification: CooperativeNotification,
        *,
        read_at: Optional[datetime.datetime] = None,
    ) -> CooperativeNotification:
        """
        Mark a notification as read.

        Args:
            notification: Target notification instance.
            read_at: Optional explicit read time.

        Returns:
            Updated notification row.
        """
        notification.status = CooperativeNotificationStatus.READ
        notification.read_at = read_at or self._utcnow()

        # In-app notifications may already have status SENT before they are read.
        # We intentionally transition them to READ to preserve the explicit read state.
        self.db.flush()
        self.db.refresh(notification)
        return notification

    def mark_all_in_app_read(
        self,
        *,
        program_id: Optional[int] = None,
        contributor_id: Optional[int] = None,
        user_id: Optional[int] = None,
        read_at: Optional[datetime.datetime] = None,
    ) -> int:
        """
        Bulk mark all matching unread in-app notifications as read.

        Args:
            program_id: Optional program filter.
            contributor_id: Optional contributor recipient filter.
            user_id: Optional internal user recipient filter.
            read_at: Optional explicit read time.

        Returns:
            Number of affected rows.
        """
        effective_read_at = read_at or self._utcnow()

        stmt = (
            update(CooperativeNotification)
            .where(
                CooperativeNotification.channel == CooperativeNotificationChannel.IN_APP,
                CooperativeNotification.read_at.is_(None),
            )
            .values(
                status=CooperativeNotificationStatus.READ,
                read_at=effective_read_at,
            )
        )

        if program_id is not None:
            stmt = stmt.where(CooperativeNotification.program_id == program_id)

        if contributor_id is not None:
            stmt = stmt.where(CooperativeNotification.contributor_id == contributor_id)

        if user_id is not None:
            stmt = stmt.where(CooperativeNotification.user_id == user_id)

        result = self.db.execute(stmt)
        self.db.flush()
        return int(result.rowcount or 0)

    # =========================================================================
    # RECIPIENT HELPERS
    # =========================================================================

    def get_notification_recipient_context(
        self,
        *,
        contributor_id: Optional[int] = None,
        user_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Build recipient contact context for delivery attempts.

        Args:
            contributor_id: Optional contributor ID.
            user_id: Optional user ID.

        Returns:
            Dictionary containing recipient email/phone/name and linked IDs.
        """
        contributor = None
        user = None

        if contributor_id is not None:
            contributor = self.get_contributor_by_id(
                contributor_id,
                with_user=True,
                with_program=True,
            )
            if contributor is not None:
                user = contributor.user

        if user is None and user_id is not None:
            user = self.get_user_by_id(user_id)

        full_name_parts: list[str] = []
        if user is not None:
            if user.first_name:
                full_name_parts.append(user.first_name)
            if user.last_name:
                full_name_parts.append(user.last_name)
            if user.other_names:
                full_name_parts.append(user.other_names)

        return {
            "contributor_id": contributor.id if contributor else contributor_id,
            "user_id": user.id if user else user_id,
            "recipient_email": getattr(user, "email", None),
            "recipient_phone": getattr(user, "phone_number", None),
            "recipient_full_name": " ".join(full_name_parts).strip() or None,
            "program_id": contributor.program_id if contributor else None,
        }

    # =========================================================================
    # AUDIT LOGGING
    # =========================================================================

    def create_audit_log(
        self,
        *,
        user_id: Optional[int],
        action: ActionEnum | str,
        model: str,
        model_id: Optional[int],
        changes: Optional[str] = None,
        extra_metadata: Optional[Dict[str, Any]] = None,
    ) -> AuditLog:
        """
        Create an audit log record.

        Args:
            user_id: Acting user ID.
            action: Audit action enum or raw string.
            model: Model/entity name.
            model_id: Target record ID.
            changes: Serialized change summary.
            extra_metadata: Optional structured metadata.

        Returns:
            Newly created AuditLog row.
        """
        normalized_action = action
        if isinstance(action, str):
            normalized_action = ActionEnum[action.strip().upper()]

        row = AuditLog(
            user_id=user_id,
            action=normalized_action,
            model=model,
            model_id=model_id or 0,
            changes=changes,
            extra_metadata=extra_metadata,
        )
        self.db.add(row)
        self.db.flush()
        self.db.refresh(row)
        return row