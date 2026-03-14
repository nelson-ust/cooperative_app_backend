from __future__ import annotations

import datetime
from typing import List, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models.all_models import Role, User, UserRoleAssociation


class UserRepository:
    """
    Repository for user persistence and user-role association operations.

    Responsibilities:
    - fetch users
    - create/update users
    - assign/remove roles
    - perform common uniqueness and role checks

    Non-responsibilities:
    - password hashing
    - authorization decisions
    - HTTP exception formatting
    """

    def __init__(self, db: Session) -> None:
        self.db = db

    # ------------------------------------------------------------------
    # USER LOOKUPS
    # ------------------------------------------------------------------

    def get_by_id(self, user_id: int) -> Optional[User]:
        stmt = select(User).where(User.id == user_id)
        return self.db.execute(stmt).scalar_one_or_none()

    def get_by_id_with_roles(self, user_id: int) -> Optional[User]:
        stmt = (
            select(User)
            .options(
                selectinload(User.role_links).selectinload(UserRoleAssociation.role)
            )
            .where(User.id == user_id)
        )
        return self.db.execute(stmt).scalar_one_or_none()

    def get_by_email(self, email: str) -> Optional[User]:
        stmt = select(User).where(User.email == email)
        return self.db.execute(stmt).scalar_one_or_none()

    def get_by_email_with_roles(self, email: str) -> Optional[User]:
        stmt = (
            select(User)
            .options(
                selectinload(User.role_links).selectinload(UserRoleAssociation.role)
            )
            .where(User.email == email)
        )
        return self.db.execute(stmt).scalar_one_or_none()

    def get_by_phone_number(self, phone_number: str) -> Optional[User]:
        stmt = select(User).where(User.phone_number == phone_number)
        return self.db.execute(stmt).scalar_one_or_none()

    def list_users(
        self,
        *,
        include_inactive: bool = False,
        skip: int = 0,
        limit: int = 100,
    ) -> List[User]:
        stmt = select(User).options(
            selectinload(User.role_links).selectinload(UserRoleAssociation.role)
        )

        if not include_inactive:
            stmt = stmt.where(User.is_active.is_(True))

        stmt = stmt.order_by(User.date_created.desc()).offset(skip).limit(limit)
        return list(self.db.execute(stmt).scalars().all())

    def count_users(self, *, include_inactive: bool = False) -> int:
        stmt = select(func.count(User.id))
        if not include_inactive:
            stmt = stmt.where(User.is_active.is_(True))
        return int(self.db.execute(stmt).scalar_one())

    # ------------------------------------------------------------------
    # ROLE LOOKUPS
    # ------------------------------------------------------------------

    def get_role_by_code(self, role_code: str) -> Optional[Role]:
        stmt = select(Role).where(Role.code == role_code)
        return self.db.execute(stmt).scalar_one_or_none()

    def get_user_roles(self, user_id: int) -> List[Role]:
        user = self.get_by_id_with_roles(user_id)
        if not user:
            return []
        return [link.role for link in user.role_links if link.role is not None]

    def user_has_role(self, user_id: int, role_code: str) -> bool:
        user = self.get_by_id_with_roles(user_id)
        if not user:
            return False
        return any(
            link.role and link.role.code == role_code
            for link in user.role_links
        )

    # ------------------------------------------------------------------
    # CREATE / UPDATE USER
    # ------------------------------------------------------------------

    def create(
        self,
        *,
        first_name: str,
        last_name: str,
        other_names: Optional[str],
        email: str,
        phone_number: Optional[str],
        password_hash: str,
        is_verified: bool = False,
        is_superuser: bool = False,
    ) -> User:
        user = User(
            first_name=first_name,
            last_name=last_name,
            other_names=other_names,
            email=email,
            phone_number=phone_number,
            password_hash=password_hash,
            is_verified=is_verified,
            is_superuser=is_superuser,
        )
        self.db.add(user)
        self.db.commit()
        self.db.refresh(user)
        return user

    def update(
        self,
        user: User,
        *,
        first_name: Optional[str] = None,
        last_name: Optional[str] = None,
        other_names: Optional[str] = None,
        email: Optional[str] = None,
        phone_number: Optional[str] = None,
        password_hash: Optional[str] = None,
        is_verified: Optional[bool] = None,
        is_superuser: Optional[bool] = None,
        is_active: Optional[bool] = None,
        last_login_at: Optional[datetime.datetime] = None,
    ) -> User:
        if first_name is not None:
            user.first_name = first_name
        if last_name is not None:
            user.last_name = last_name
        if other_names is not None:
            user.other_names = other_names
        if email is not None:
            user.email = email
        if phone_number is not None:
            user.phone_number = phone_number
        if password_hash is not None:
            user.password_hash = password_hash
        if is_verified is not None:
            user.is_verified = is_verified
        if is_superuser is not None:
            user.is_superuser = is_superuser
        if is_active is not None:
            user.is_active = is_active
            user.date_deleted = None if is_active else datetime.datetime.utcnow()
        if last_login_at is not None:
            user.last_login_at = last_login_at

        self.db.add(user)
        self.db.commit()
        self.db.refresh(user)
        return user

    # ------------------------------------------------------------------
    # USER-ROLE ASSOCIATION
    # ------------------------------------------------------------------

    def assign_role(self, user_id: int, role_id: int) -> UserRoleAssociation:
        stmt = select(UserRoleAssociation).where(
            UserRoleAssociation.user_id == user_id,
            UserRoleAssociation.role_id == role_id,
        )
        existing = self.db.execute(stmt).scalar_one_or_none()
        if existing:
            return existing

        link = UserRoleAssociation(user_id=user_id, role_id=role_id)
        self.db.add(link)
        self.db.commit()
        self.db.refresh(link)
        return link

    def remove_role(self, user_id: int, role_id: int) -> bool:
        stmt = select(UserRoleAssociation).where(
            UserRoleAssociation.user_id == user_id,
            UserRoleAssociation.role_id == role_id,
        )
        link = self.db.execute(stmt).scalar_one_or_none()
        if not link:
            return False

        self.db.delete(link)
        self.db.commit()
        return True
    