from __future__ import annotations

from typing import Callable, List

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError
from sqlalchemy.orm import Session

from app.auth.security import decode_token
from app.db.database import get_db
from app.models.all_models import User
from app.repositories.user_repository import UserRepository
from app.services.user_service import UserService

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")


def _build_user_service(db: Session) -> UserService:
    return UserService(UserRepository(db))


def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    """
    Resolve the current authenticated user from a bearer access token.

    Expected token claims:
    - sub: user email
    - typ: access
    """
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate authentication credentials.",
        headers={"WWW-Authenticate": "Bearer"},
    )

    try:
        payload = decode_token(token)
        token_type = payload.get("typ")
        subject = payload.get("sub")

        if token_type != "access" or not subject:
            raise credentials_exception

    except JWTError as exc:
        raise credentials_exception from exc

    repository = UserRepository(db)
    user = repository.get_by_email_with_roles(subject.lower())

    if user is None:
        raise credentials_exception

    return user


def get_current_active_user(
    current_user: User = Depends(get_current_user),
) -> User:
    """
    Ensure the current authenticated user is active.
    """
    if not current_user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Inactive users cannot perform this action.",
        )
    return current_user


def require_role(role_code: str) -> Callable:
    """
    Reusable dependency factory for requiring a specific role.

    Example:
        current_user: User = Depends(require_role("FINANCIAL_SECRETARY"))
    """
    normalized = role_code.strip().upper()

    def dependency(
        db: Session = Depends(get_db),
        current_user: User = Depends(get_current_active_user),
    ) -> User:
        service = _build_user_service(db)

        if current_user.is_superuser:
            return current_user

        if not service.user_has_role(current_user.id, normalized):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{normalized}' is required for this action.",
            )

        return current_user

    return dependency


def require_any_role(role_codes: List[str]) -> Callable:
    """
    Reusable dependency factory for requiring any role in a given set.
    """
    normalized = [code.strip().upper() for code in role_codes]

    def dependency(
        db: Session = Depends(get_db),
        current_user: User = Depends(get_current_active_user),
    ) -> User:
        service = _build_user_service(db)

        if current_user.is_superuser:
            return current_user

        if not service.user_has_any_role(current_user.id, normalized):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"One of these roles is required: {', '.join(normalized)}",
            )

        return current_user

    return dependency