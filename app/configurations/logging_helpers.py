import json
import logging
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.configurations.logging_config import async_log
from app.utils.gmt_plus_one_utils import get_current_gmt_plus_one

try:
    from app.models.all_models import AuditLog, ActionEnum
except ImportError:  # AuditLog / ActionEnum may not yet exist in all_models.py
    AuditLog = None
    ActionEnum = None


class LoggingHelper:
    """
    Central logging helper for:
    - async application log messages
    - database-backed audit log entries
    """

    @async_log(level=logging.INFO)
    def log_info(self, message: str) -> str:
        """
        Log an informational message asynchronously.
        """
        return message

    @async_log(level=logging.ERROR)
    def log_error(self, message: str) -> str:
        """
        Log an error message asynchronously.
        """
        return message

    @async_log(level=logging.WARNING)
    def log_warning(self, message: str) -> str:
        """
        Log a warning message asynchronously.
        """
        return message

    @async_log(level=logging.DEBUG)
    def log_debug(self, message: str) -> str:
        """
        Log a debug message asynchronously.
        """
        return message

    def log_exception(self, message: str, exc: Optional[Exception] = None) -> None:
        """
        Log an exception synchronously with traceback context.
        This is better than async logging for real exception blocks.
        """
        logger = logging.getLogger("cooperative_app_logger")
        if exc is not None:
            logger.exception(f"{message}: {exc}")
        else:
            logger.exception(message)

    def log_audit(
        self,
        db_session: Session,
        user_id: Optional[int],
        action: Any,
        model: str,
        model_id: Optional[int],
        changes: Optional[dict] = None,
        extra_metadata: Optional[dict] = None,
        auto_commit: bool = True,
    ) -> None:
        """
        Persist an audit trail entry to the database.

        Args:
            db_session: Active SQLAlchemy session.
            user_id: ID of the acting user.
            action: Audit action enum/value (e.g. CREATE, UPDATE, DELETE).
            model: Name of the model/entity affected.
            model_id: ID of the affected record. Falls back to 0 if missing.
            changes: Dictionary describing field-level changes.
            extra_metadata: Optional metadata for richer audit context.
            auto_commit: Whether to commit immediately.

        Notes:
            - This helper expects AuditLog and ActionEnum to exist in app.models.all_models.
            - If they do not exist yet, this method will raise a RuntimeError.
        """
        if AuditLog is None or ActionEnum is None:
            raise RuntimeError(
                "AuditLog and/or ActionEnum are not available in app.models.all_models. "
                "Add them before using log_audit()."
            )

        if model_id is None:
            model_id = 0

        # Normalize action if an enum instance or raw string is passed
        normalized_action = action
        if ActionEnum is not None and isinstance(action, str):
            try:
                normalized_action = ActionEnum(action)
            except Exception:
                # Leave as-is if your ActionEnum values differ
                normalized_action = action

        payload = {}
        if changes:
            payload["changes"] = changes
        if extra_metadata:
            payload["metadata"] = extra_metadata

        try:
            audit_log = AuditLog(
                user_id=user_id,
                action=normalized_action,
                model=model,
                model_id=model_id,
                changes=json.dumps(payload) if payload else None,
                date_created=get_current_gmt_plus_one(),
            )

            db_session.add(audit_log)

            if auto_commit:
                db_session.commit()

        except Exception:
            db_session.rollback()
            raise


# Singleton helper instance
logging_helper = LoggingHelper()