from __future__ import annotations

import datetime
from typing import List, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.all_models import Role


class RoleRepository:
    """
    Repository for Role persistence and query operations.

    Responsibilities:
    - direct database reads/writes for Role
    - uniqueness checks
    - soft-delete / activation state changes
    - pagination-friendly listing

    Non-responsibilities:
    - business policy decisions
    - HTTP concerns
    - authorization decisions
    Those belong in the service and route layers.
    """

    def __init__(self, db: Session) -> None:
        self.db = db

    # ---------------------------------------------------------------------
    # READ OPERATIONS
    # ---------------------------------------------------------------------

    def get_by_id(self, role_id: int) -> Optional[Role]:
        """
        Fetch a role by primary key.
        """
        stmt = select(Role).where(Role.id == role_id)
        return self.db.execute(stmt).scalar_one_or_none()

    def get_by_code(self, code: str) -> Optional[Role]:
        """
        Fetch a role by unique code.
        """
        stmt = select(Role).where(Role.code == code)
        return self.db.execute(stmt).scalar_one_or_none()

    def get_by_name(self, name: str) -> Optional[Role]:
        """
        Fetch a role by unique name.
        """
        stmt = select(Role).where(Role.name == name)
        return self.db.execute(stmt).scalar_one_or_none()

    def list_roles(
        self,
        *,
        include_inactive: bool = False,
        skip: int = 0,
        limit: int = 100,
    ) -> List[Role]:
        """
        Return roles ordered by newest first.

        Args:
            include_inactive: When True, include inactive/soft-deleted roles.
            skip: Pagination offset.
            limit: Max number of rows to return.
        """
        stmt = select(Role)

        if not include_inactive:
            stmt = stmt.where(Role.is_active.is_(True))

        stmt = stmt.order_by(Role.date_created.desc()).offset(skip).limit(limit)
        return list(self.db.execute(stmt).scalars().all())

    def count_roles(self, *, include_inactive: bool = False) -> int:
        """
        Count roles for pagination metadata.
        """
        stmt = select(func.count(Role.id))
        if not include_inactive:
            stmt = stmt.where(Role.is_active.is_(True))
        return int(self.db.execute(stmt).scalar_one())

    # ---------------------------------------------------------------------
    # CREATE / UPDATE OPERATIONS
    # ---------------------------------------------------------------------

    def create(
        self,
        *,
        code: str,
        name: str,
        description: Optional[str] = None,
    ) -> Role:
        """
        Create and persist a new role.
        """
        role = Role(
            code=code,
            name=name,
            description=description,
        )
        self.db.add(role)
        self.db.commit()
        self.db.refresh(role)
        return role

    def update(
        self,
        role: Role,
        *,
        code: Optional[str] = None,
        name: Optional[str] = None,
        description: Optional[str] = None,
        is_active: Optional[bool] = None,
    ) -> Role:
        """
        Update a role instance and persist the changes.
        """
        if code is not None:
            role.code = code
        if name is not None:
            role.name = name
        if description is not None:
            role.description = description
        if is_active is not None:
            role.is_active = is_active
            role.date_deleted = None if is_active else datetime.datetime.utcnow()

        self.db.add(role)
        self.db.commit()
        self.db.refresh(role)
        return role

    # ---------------------------------------------------------------------
    # SOFT DELETE / STATE CHANGE
    # ---------------------------------------------------------------------

    def deactivate(self, role: Role) -> Role:
        """
        Soft-deactivate a role.
        """
        role.is_active = False
        role.date_deleted = datetime.datetime.utcnow()
        self.db.add(role)
        self.db.commit()
        self.db.refresh(role)
        return role

    def activate(self, role: Role) -> Role:
        """
        Re-activate a previously deactivated role.
        """
        role.is_active = True
        role.date_deleted = None
        self.db.add(role)
        self.db.commit()
        self.db.refresh(role)
        return role

    # ---------------------------------------------------------------------
    # HARD DELETE
    # ---------------------------------------------------------------------

    def hard_delete(self, role: Role) -> None:
        """
        Permanently remove a role from the database.

        Use with care. In most business systems, soft delete is safer.
        """
        self.db.delete(role)
        self.db.commit()