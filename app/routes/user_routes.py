from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_active_user, require_any_role
from app.db.database import get_db
from app.models.all_models import User
from app.repositories.user_repository import UserRepository
from app.schemas.user_schemas import (
    UserActionResponse,
    UserCreate,
    UserListResponse,
    UserRead,
    UserRoleAssignmentIn,
    UserRoleRemovalIn,
    UserWithRolesRead,
    UserUpdate,
)
from app.services.user_service import UserService

router = APIRouter(prefix="/users", tags=["Users"])


def get_user_service(db: Session = Depends(get_db)) -> UserService:
    repository = UserRepository(db)
    return UserService(repository)


@router.post(
    "/",
    response_model=UserWithRolesRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new user",
)
def create_user(
    payload: UserCreate,
    service: UserService = Depends(get_user_service),
    _: User = Depends(require_any_role(["ADMIN", "SUPER_ADMIN"])),
):
    try:
        return service.create_user(payload)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get(
    "/",
    response_model=UserListResponse,
    summary="List users",
)
def list_users(
    include_inactive: bool = Query(default=False),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    service: UserService = Depends(get_user_service),
    _: User = Depends(require_any_role(["ADMIN", "SUPER_ADMIN"])),
):
    return service.list_users(
        include_inactive=include_inactive,
        skip=skip,
        limit=limit,
    )


@router.get(
    "/me",
    response_model=UserWithRolesRead,
    summary="Get current authenticated user",
)
def get_me(
    current_user: User = Depends(get_current_active_user),
    service: UserService = Depends(get_user_service),
):
    try:
        return service.get_user(current_user.id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get(
    "/{user_id}",
    response_model=UserWithRolesRead,
    summary="Get a user by ID",
)
def get_user(
    user_id: int,
    service: UserService = Depends(get_user_service),
    _: User = Depends(require_any_role(["ADMIN", "SUPER_ADMIN"])),
):
    try:
        return service.get_user(user_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.patch(
    "/{user_id}",
    response_model=UserWithRolesRead,
    summary="Update a user",
)
def update_user(
    user_id: int,
    payload: UserUpdate,
    service: UserService = Depends(get_user_service),
    _: User = Depends(require_any_role(["ADMIN", "SUPER_ADMIN"])),
):
    try:
        return service.update_user(user_id, payload)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post(
    "/{user_id}/assign-role",
    response_model=UserActionResponse,
    summary="Assign a role to a user",
)
def assign_role_to_user(
    user_id: int,
    payload: UserRoleAssignmentIn,
    service: UserService = Depends(get_user_service),
    _: User = Depends(require_any_role(["ADMIN", "SUPER_ADMIN"])),
):
    try:
        user = service.assign_role_to_user(user_id, payload.role_code)
        return UserActionResponse(message="Role assigned successfully.", user=user)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post(
    "/{user_id}/remove-role",
    response_model=UserActionResponse,
    summary="Remove a role from a user",
)
def remove_role_from_user(
    user_id: int,
    payload: UserRoleRemovalIn,
    service: UserService = Depends(get_user_service),
    _: User = Depends(require_any_role(["ADMIN", "SUPER_ADMIN"])),
):
    try:
        user = service.remove_role_from_user(user_id, payload.role_code)
        return UserActionResponse(message="Role removed successfully.", user=user)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc