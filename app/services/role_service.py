from __future__ import annotations

from typing import Optional

from app.repositories.role_repository import RoleRepository
from app.schemas.role_schemas import RoleCreate, RoleUpdate


class RoleService:
    """
    Service layer for role management.

    Responsibilities:
    - normalize and validate business input
    - enforce uniqueness rules
    - coordinate repository operations
    - raise meaningful domain-level exceptions

    This layer should be the only place routes call for role business logic.
    """

    def __init__(self, role_repository: RoleRepository) -> None:
        self.role_repository = role_repository

    # ------------------------------------------------------------------
    # INTERNAL HELPERS
    # ------------------------------------------------------------------

    @staticmethod
    def _normalize_code(code: str) -> str:
        """
        Normalize role code into uppercase snake-case style.
        """
        return code.strip().upper().replace("-", "_").replace(" ", "_")

    @staticmethod
    def _normalize_name(name: str) -> str:
        """
        Normalize role name with trimmed whitespace.
        """
        return name.strip()

    # ------------------------------------------------------------------
    # CREATE
    # ------------------------------------------------------------------

    def create_role(self, payload: RoleCreate):
        """
        Create a new role after enforcing uniqueness.

        Rules:
        - role code must be unique
        - role name must be unique
        """
        normalized_code = self._normalize_code(payload.code)
        normalized_name = self._normalize_name(payload.name)

        existing_by_code = self.role_repository.get_by_code(normalized_code)
        if existing_by_code:
            raise ValueError(f"Role with code '{normalized_code}' already exists.")

        existing_by_name = self.role_repository.get_by_name(normalized_name)
        if existing_by_name:
            raise ValueError(f"Role with name '{normalized_name}' already exists.")

        return self.role_repository.create(
            code=normalized_code,
            name=normalized_name,
            description=payload.description,
        )

    # ------------------------------------------------------------------
    # READ
    # ------------------------------------------------------------------

    def get_role(self, role_id: int):
        """
        Return one role by ID or raise if not found.
        """
        role = self.role_repository.get_by_id(role_id)
        if not role:
            raise LookupError(f"Role with id={role_id} was not found.")
        return role

    def list_roles(
        self,
        *,
        include_inactive: bool = False,
        skip: int = 0,
        limit: int = 100,
    ):
        """
        Return paginated role data.
        """
        items = self.role_repository.list_roles(
            include_inactive=include_inactive,
            skip=skip,
            limit=limit,
        )
        total = self.role_repository.count_roles(include_inactive=include_inactive)
        return {"total": total, "items": items}

    # ------------------------------------------------------------------
    # UPDATE
    # ------------------------------------------------------------------

    def update_role(self, role_id: int, payload: RoleUpdate):
        """
        Update a role while enforcing uniqueness constraints.

        Notes:
        - code uniqueness is checked only when code is being changed
        - name uniqueness is checked only when name is being changed
        """
        role = self.get_role(role_id)

        new_code: Optional[str] = None
        if payload.code is not None:
            new_code = self._normalize_code(payload.code)
            existing_by_code = self.role_repository.get_by_code(new_code)
            if existing_by_code and existing_by_code.id != role.id:
                raise ValueError(f"Role with code '{new_code}' already exists.")

        new_name: Optional[str] = None
        if payload.name is not None:
            new_name = self._normalize_name(payload.name)
            existing_by_name = self.role_repository.get_by_name(new_name)
            if existing_by_name and existing_by_name.id != role.id:
                raise ValueError(f"Role with name '{new_name}' already exists.")

        return self.role_repository.update(
            role,
            code=new_code,
            name=new_name,
            description=payload.description,
            is_active=payload.is_active,
        )

    # ------------------------------------------------------------------
    # STATUS CHANGES
    # ------------------------------------------------------------------

    def deactivate_role(self, role_id: int):
        """
        Soft-deactivate a role.
        """
        role = self.get_role(role_id)
        if not role.is_active:
            return role
        return self.role_repository.deactivate(role)

    def activate_role(self, role_id: int):
        """
        Re-activate a role.
        """
        role = self.get_role(role_id)
        if role.is_active:
            return role
        return self.role_repository.activate(role)

    # ------------------------------------------------------------------
    # DELETE
    # ------------------------------------------------------------------

    def hard_delete_role(self, role_id: int) -> None:
        """
        Permanently delete a role.

        In many production systems this is restricted or avoided. If users
        already reference the role, the database may reject deletion depending
        on relationship constraints and usage.
        """
        role = self.get_role(role_id)
        self.role_repository.hard_delete(role)