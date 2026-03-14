# schemas/cooperative_notification_schemas.py
from __future__ import annotations

"""
schemas/cooperative_notification_schemas.py

Pydantic schemas for the Cooperative Notification Module.

Purpose
-------
This module defines request/response schemas for notification operations such as:
- in-app notification listing
- unread count retrieval
- mark-as-read actions
- bulk mark-all-as-read actions
- generic module event notification creation
- multi-channel dispatch support (EMAIL / IN_APP / SMS / WHATSAPP)

Design notes
------------
1. The underlying SQLAlchemy model already stores:
   - recipient linkage via contributor_id and/or user_id
   - channel
   - status
   - subject
   - message
   - optional source reference via reference_table/reference_id
   - scheduled_at / sent_at / read_at timestamps
   - error_message for delivery failure traceability

2. This schema file keeps transport validation explicit and clean.
   Business orchestration remains in the service layer.

3. "In-app unread" is modeled as notifications whose channel is IN_APP and
   whose read_at is NULL. The status may be SENT before being READ.
"""

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.all_models import (
    CooperativeNotificationChannel,
    CooperativeNotificationStatus,
)


# ============================================================================
# INTERNAL HELPERS
# ============================================================================


def _clean_optional_text(value: Optional[str]) -> Optional[str]:
    """
    Normalize optional string fields.

    Args:
        value: Optional input string.

    Returns:
        Stripped string or None.
    """
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


# ============================================================================
# BASE / READ SCHEMAS
# ============================================================================


class NotificationRecipientSummary(BaseModel):
    """
    Lightweight recipient summary included in richer notification responses.

    This avoids exposing the full linked ORM objects while still giving the
    frontend enough information to display who the notification belongs to.
    """

    contributor_id: Optional[int] = None
    user_id: Optional[int] = None
    recipient_label: Optional[str] = None


class CooperativeNotificationRead(BaseModel):
    """
    ORM-compatible read schema for CooperativeNotification.

    Suitable for:
    - list endpoints
    - get-by-id endpoint
    - action responses
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    program_id: int
    contributor_id: Optional[int] = None
    user_id: Optional[int] = None
    channel: CooperativeNotificationChannel
    status: CooperativeNotificationStatus
    subject: Optional[str] = None
    message: str
    reference_table: Optional[str] = None
    reference_id: Optional[int] = None
    scheduled_at: Optional[datetime] = None
    sent_at: Optional[datetime] = None
    read_at: Optional[datetime] = None
    error_message: Optional[str] = None
    is_read: bool = Field(
        default=False,
        description="Convenience field derived from read_at/status for UI use.",
    )

    @model_validator(mode="after")
    def set_is_read_flag(self) -> "CooperativeNotificationRead":
        """
        Derive `is_read` after model construction.

        Read is considered true when either:
        - read_at is set
        - status is READ
        """
        self.is_read = bool(
            self.read_at is not None
            or self.status == CooperativeNotificationStatus.READ
        )
        return self


class CooperativeNotificationListResponse(BaseModel):
    """
    Paginated-style response for notification listing.
    """

    items: List[CooperativeNotificationRead]
    total: int
    unread_count: int
    skip: int
    limit: int


class CooperativeNotificationUnreadCountResponse(BaseModel):
    """
    Response schema for unread count endpoint.
    """

    unread_count: int


class CooperativeNotificationActionResponse(BaseModel):
    """
    Generic action response for single-notification operations.
    """

    message: str
    notification: CooperativeNotificationRead


class CooperativeNotificationBulkActionResponse(BaseModel):
    """
    Response schema for bulk notification actions.
    """

    message: str
    affected_count: int


# ============================================================================
# CREATE / EVENT REQUEST SCHEMAS
# ============================================================================


class CooperativeNotificationCreateIn(BaseModel):
    """
    Low-level request schema for creating one notification record.

    This schema is useful for internal admin APIs or service-to-service calls.
    The service layer may still decide whether to dispatch immediately or leave
    the record pending.
    """

    program_id: int = Field(..., gt=0)
    contributor_id: Optional[int] = Field(
        None,
        gt=0,
        description="Optional contributor recipient.",
    )
    user_id: Optional[int] = Field(
        None,
        gt=0,
        description="Optional internal user recipient.",
    )
    channel: CooperativeNotificationChannel = Field(
        ...,
        description="Target delivery channel.",
    )
    subject: Optional[str] = Field(None, max_length=255)
    message: str = Field(..., min_length=1)
    reference_table: Optional[str] = Field(
        None,
        max_length=100,
        description="Optional originating table name.",
    )
    reference_id: Optional[int] = Field(
        None,
        gt=0,
        description="Optional originating record ID.",
    )
    scheduled_at: Optional[datetime] = Field(
        None,
        description="Optional future scheduled time.",
    )
    dispatch_now: bool = Field(
        default=True,
        description="Whether delivery should be attempted immediately.",
    )

    @field_validator("subject", "message", "reference_table")
    @classmethod
    def clean_text_fields(cls, value: Optional[str]) -> Optional[str]:
        """
        Trim whitespace from supported string fields.
        """
        return _clean_optional_text(value)

    @model_validator(mode="after")
    def ensure_recipient_present(self) -> "CooperativeNotificationCreateIn":
        """
        Ensure at least one recipient identifier exists.
        """
        if not self.contributor_id and not self.user_id:
            raise ValueError("At least one of contributor_id or user_id must be provided.")
        return self


class CooperativeNotificationEventIn(BaseModel):
    """
    Higher-level request schema for creating one or more notifications for a module event.

    Example use cases
    -----------------
    - contribution created
    - contribution verified
    - loan submitted
    - withdrawal approved
    - expense rejected

    This schema allows one event to fan out across multiple channels.
    """

    program_id: int = Field(..., gt=0)
    contributor_id: Optional[int] = Field(None, gt=0)
    user_id: Optional[int] = Field(None, gt=0)

    channels: List[CooperativeNotificationChannel] = Field(
        ...,
        min_length=1,
        description="One or more delivery channels to create/dispatch.",
    )

    subject: Optional[str] = Field(None, max_length=255)
    message: str = Field(..., min_length=1)

    reference_table: Optional[str] = Field(
        None,
        max_length=100,
        description="Originating module table, e.g. cooperative_contributions.",
    )
    reference_id: Optional[int] = Field(
        None,
        gt=0,
        description="Originating row ID in the referenced table.",
    )
    scheduled_at: Optional[datetime] = None
    dispatch_now: bool = Field(
        default=True,
        description="Attempt immediate delivery where possible.",
    )

    @field_validator("subject", "message", "reference_table")
    @classmethod
    def normalize_strings(cls, value: Optional[str]) -> Optional[str]:
        """
        Trim text fields and collapse blank strings to None where applicable.
        """
        return _clean_optional_text(value)

    @field_validator("channels")
    @classmethod
    def ensure_unique_channels(
        cls,
        value: List[CooperativeNotificationChannel],
    ) -> List[CooperativeNotificationChannel]:
        """
        Remove duplicates while preserving the original order.
        """
        seen: set[str] = set()
        ordered: list[CooperativeNotificationChannel] = []
        for item in value:
            key = item.value
            if key not in seen:
                ordered.append(item)
                seen.add(key)
        return ordered

    @model_validator(mode="after")
    def validate_recipient(self) -> "CooperativeNotificationEventIn":
        """
        Ensure at least one recipient field was provided.
        """
        if not self.contributor_id and not self.user_id:
            raise ValueError("At least one of contributor_id or user_id must be provided.")
        return self


class CooperativeNotificationEventResult(BaseModel):
    """
    Response schema for event-based notification creation.

    One event may create multiple notification rows, one per channel.
    """

    message: str
    notifications: List[CooperativeNotificationRead]


# ============================================================================
# MARK-AS-READ REQUEST SCHEMAS
# ============================================================================


class CooperativeNotificationMarkReadIn(BaseModel):
    """
    Optional request body for mark-as-read.

    Present mainly for extensibility and future comment/action metadata.
    """

    read_at: Optional[datetime] = Field(
        None,
        description="Optional explicit read timestamp. Defaults to current server time.",
    )


class CooperativeNotificationMarkAllReadIn(BaseModel):
    """
    Request schema for bulk mark-all-as-read.

    Allows the caller to scope the bulk action by:
    - program
    - contributor recipient
    - internal user recipient

    In most self-service flows the service layer will infer one of these from
    the authenticated principal.
    """

    program_id: Optional[int] = Field(None, gt=0)
    contributor_id: Optional[int] = Field(None, gt=0)
    user_id: Optional[int] = Field(None, gt=0)

    @model_validator(mode="after")
    def ensure_scope_exists(self) -> "CooperativeNotificationMarkAllReadIn":
        """
        Ensure at least one bulk-read scope is provided.
        """
        if not self.program_id and not self.contributor_id and not self.user_id:
            raise ValueError(
                "At least one of program_id, contributor_id, or user_id must be provided."
            )
        return self