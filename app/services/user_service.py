
from __future__ import annotations

import datetime
from typing import Dict, List

from app.auth.security import get_password_hash
from app.repositories.user_repository import UserRepository
from app.schemas.user_schemas import UserCreate, UserUpdate


class UserService:
    """
    Service layer for user management.

    Responsibilities:
    - validate create/update inputs
    - hash passwords
    - enforce uniqueness
    - coordinate role assignment/removal
    - expose reusable role lookup helpers
    """

    def __init__(self, user_repository: UserRepository) -> None:
        self.user_repository = user_repository

    # ------------------------------------------------------------------
    # HELPERS
    # ------------------------------------------------------------------

    @staticmethod
    def _normalize_email(email: str) -> str:
        return email.strip().lower()

    @staticmethod
    def _normalize_role_code(role_code: str) -> str:
        return role_code.strip().upper()

    def _serialize_user_with_roles(self, user) -> Dict:
        roles = self.user_repository.get_user_roles(user.id)
        return {
            "id": user.id,
            "first_name": user.first_name,
            "last_name": user.last_name,
            "other_names": user.other_names,
            "email": user.email,
            "phone_number": user.phone_number,
            "is_verified": user.is_verified,
            "is_superuser": user.is_superuser,
            "is_active": user.is_active,
            "last_login_at": user.last_login_at,
            "date_created": user.date_created,
            "date_updated": user.date_updated,
            "date_deleted": user.date_deleted,
            "roles": [
                {
                    "id": role.id,
                    "code": role.code,
                    "name": role.name,
                    "description": role.description,
                }
                for role in roles
            ],
        }

    # ------------------------------------------------------------------
    # CREATE USER
    # ------------------------------------------------------------------

    def create_user(self, payload: UserCreate):
        normalized_email = self._normalize_email(payload.email)

        existing_by_email = self.user_repository.get_by_email(normalized_email)
        if existing_by_email:
            raise ValueError(f"User with email '{normalized_email}' already exists.")

        if payload.phone_number:
            existing_by_phone = self.user_repository.get_by_phone_number(payload.phone_number)
            if existing_by_phone:
                raise ValueError(
                    f"User with phone number '{payload.phone_number}' already exists."
                )

        password_hash = get_password_hash(payload.password)

        user = self.user_repository.create(
            first_name=payload.first_name,
            last_name=payload.last_name,
            other_names=payload.other_names,
            email=normalized_email,
            phone_number=payload.phone_number,
            password_hash=password_hash,
            is_verified=payload.is_verified,
            is_superuser=payload.is_superuser,
        )

        for role_code in payload.role_codes:
            self.assign_role_to_user(user.id, role_code)

        user = self.user_repository.get_by_id_with_roles(user.id)
        return self._serialize_user_with_roles(user)

    # ------------------------------------------------------------------
    # READ
    # ------------------------------------------------------------------

    def get_user(self, user_id: int):
        user = self.user_repository.get_by_id_with_roles(user_id)
        if not user:
            raise LookupError(f"User with id={user_id} was not found.")
        return self._serialize_user_with_roles(user)

    def list_users(
        self,
        *,
        include_inactive: bool = False,
        skip: int = 0,
        limit: int = 100,
    ):
        items = self.user_repository.list_users(
            include_inactive=include_inactive,
            skip=skip,
            limit=limit,
        )
        total = self.user_repository.count_users(include_inactive=include_inactive)
        serialized = [self._serialize_user_with_roles(item) for item in items]
        return {"total": total, "items": serialized}

    # ------------------------------------------------------------------
    # UPDATE
    # ------------------------------------------------------------------

    def update_user(self, user_id: int, payload: UserUpdate):
        user = self.user_repository.get_by_id(user_id)
        if not user:
            raise LookupError(f"User with id={user_id} was not found.")

        normalized_email = None
        if payload.email is not None:
            normalized_email = self._normalize_email(payload.email)
            existing_by_email = self.user_repository.get_by_email(normalized_email)
            if existing_by_email and existing_by_email.id != user.id:
                raise ValueError(f"User with email '{normalized_email}' already exists.")

        if payload.phone_number is not None:
            existing_by_phone = self.user_repository.get_by_phone_number(payload.phone_number)
            if existing_by_phone and existing_by_phone.id != user.id:
                raise ValueError(
                    f"User with phone number '{payload.phone_number}' already exists."
                )

        password_hash = None
        if payload.password is not None:
            password_hash = get_password_hash(payload.password)

        updated = self.user_repository.update(
            user,
            first_name=payload.first_name,
            last_name=payload.last_name,
            other_names=payload.other_names,
            email=normalized_email,
            phone_number=payload.phone_number,
            password_hash=password_hash,
            is_verified=payload.is_verified,
            is_superuser=payload.is_superuser,
            is_active=payload.is_active,
        )

        updated = self.user_repository.get_by_id_with_roles(updated.id)
        return self._serialize_user_with_roles(updated)

    # ------------------------------------------------------------------
    # ROLE MANAGEMENT
    # ------------------------------------------------------------------

    def assign_role_to_user(self, user_id: int, role_code: str):
        user = self.user_repository.get_by_id(user_id)
        if not user:
            raise LookupError(f"User with id={user_id} was not found.")

        normalized_code = self._normalize_role_code(role_code)
        role = self.user_repository.get_role_by_code(normalized_code)
        if not role:
            raise LookupError(f"Role with code='{normalized_code}' was not found.")

        self.user_repository.assign_role(user_id=user.id, role_id=role.id)
        user = self.user_repository.get_by_id_with_roles(user.id)
        return self._serialize_user_with_roles(user)

    def remove_role_from_user(self, user_id: int, role_code: str):
        user = self.user_repository.get_by_id_with_roles(user_id)
        if not user:
            raise LookupError(f"User with id={user_id} was not found.")

        normalized_code = self._normalize_role_code(role_code)
        role = self.user_repository.get_role_by_code(normalized_code)
        if not role:
            raise LookupError(f"Role with code='{normalized_code}' was not found.")

        current_roles = self.user_repository.get_user_roles(user.id)
        current_role_codes = {r.code for r in current_roles}

        if normalized_code not in current_role_codes:
            raise ValueError(
                f"User with id={user_id} does not have role '{normalized_code}'."
            )

        if len(current_roles) <= 1:
            raise ValueError("A user must retain at least one role.")

        self.user_repository.remove_role(user_id=user.id, role_id=role.id)
        user = self.user_repository.get_by_id_with_roles(user.id)
        return self._serialize_user_with_roles(user)

    # ------------------------------------------------------------------
    # ROLE LOOKUP
    # ------------------------------------------------------------------

    def get_user_role_codes(self, user_id: int) -> List[str]:
        roles = self.user_repository.get_user_roles(user_id)
        return [role.code for role in roles]

    def user_has_role(self, user_id: int, role_code: str) -> bool:
        normalized_code = self._normalize_role_code(role_code)
        return self.user_repository.user_has_role(user_id, normalized_code)

    def user_has_any_role(self, user_id: int, role_codes: List[str]) -> bool:
        normalized = {self._normalize_role_code(code) for code in role_codes}
        assigned = set(self.get_user_role_codes(user_id))
        return bool(normalized.intersection(assigned))

    # ------------------------------------------------------------------
    # LOGIN TIMESTAMP
    # ------------------------------------------------------------------

    def update_last_login(self, user_id: int):
        user = self.user_repository.get_by_id(user_id)
        if not user:
            raise LookupError(f"User with id={user_id} was not found.")

        updated = self.user_repository.update(
            user,
            last_login_at=datetime.datetime.utcnow(),
        )
        return self._serialize_user_with_roles(
            self.user_repository.get_by_id_with_roles(updated.id)
        )