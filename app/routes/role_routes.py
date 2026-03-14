from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.repositories.role_repository import RoleRepository
from app.schemas.role_schemas import (
    RoleCreate,
    RoleListResponse,
    RoleRead,
    RoleStatusResponse,
    RoleUpdate,
)
from app.services.role_service import RoleService

router = APIRouter(prefix="/roles", tags=["Roles"])


def get_role_service(db: Session = Depends(get_db)) -> RoleService:
    """
    Dependency provider for the role service.

    This keeps route functions thin and makes testing easier because the route
    only depends on the service abstraction.
    """
    repository = RoleRepository(db)
    return RoleService(repository)


@router.post(
    "/roles/",
    response_model=RoleRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new role",
    description="""
Create a new application role.

Typical examples:
- FINANCIAL_SECRETARY
- TREASURER
- PRESIDENT
- AUDITOR
- CONTRIBUTOR

Business rules:
- role code must be unique
- role name must be unique
""",
)
def create_role(
    payload: RoleCreate,
    service: RoleService = Depends(get_role_service),
) -> RoleRead:
    try:
        return service.create_role(payload)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc


@router.get(
    "/roles/",
    response_model=RoleListResponse,
    summary="List roles",
    description="""
Return roles with optional inclusion of inactive records.

Useful for:
- admin settings screens
- workflow role selection
- RBAC inspection
""",
)
def list_roles(
    include_inactive: bool = Query(
        default=False,
        description="When true, include inactive/soft-deleted roles.",
    ),
    skip: int = Query(default=0, ge=0, description="Pagination offset."),
    limit: int = Query(default=100, ge=1, le=500, description="Pagination limit."),
    service: RoleService = Depends(get_role_service),
) -> RoleListResponse:
    result = service.list_roles(
        include_inactive=include_inactive,
        skip=skip,
        limit=limit,
    )
    return RoleListResponse(**result)


@router.get(
    "/roles/{role_id}",
    response_model=RoleRead,
    summary="Get a role by ID",
    description="Return a single role record.",
)
def get_role(
    role_id: int,
    service: RoleService = Depends(get_role_service),
) -> RoleRead:
    try:
        return service.get_role(role_id)
    except LookupError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc


@router.patch(
    "/roles/{role_id}",
    response_model=RoleRead,
    summary="Update a role",
    description="""
Partially update a role.

Allowed updates:
- code
- name
- description
- is_active
""",
)
def update_role(
    role_id: int,
    payload: RoleUpdate,
    service: RoleService = Depends(get_role_service),
) -> RoleRead:
    try:
        return service.update_role(role_id, payload)
    except LookupError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc


@router.post(
    "/roles/{role_id}/deactivate",
    response_model=RoleStatusResponse,
    summary="Deactivate a role",
    description="""
Soft-deactivate a role.

This keeps the database record but marks it inactive so it can be excluded from
normal operational use.
""",
)
def deactivate_role(
    role_id: int,
    service: RoleService = Depends(get_role_service),
) -> RoleStatusResponse:
    try:
        role = service.deactivate_role(role_id)
        return RoleStatusResponse(
            message="Role deactivated successfully.",
            role=role,
        )
    except LookupError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc


@router.post(
    "/roles/{role_id}/activate",
    response_model=RoleStatusResponse,
    summary="Activate a role",
    description="Re-activate a previously inactive role.",
)
def activate_role(
    role_id: int,
    service: RoleService = Depends(get_role_service),
) -> RoleStatusResponse:
    try:
        role = service.activate_role(role_id)
        return RoleStatusResponse(
            message="Role activated successfully.",
            role=role,
        )
    except LookupError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc


@router.delete(
    "/roles/{role_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Hard delete a role",
    description="""
Permanently delete a role.

Use carefully. In many systems, soft-deactivation is preferred over hard delete.
""",
)
def hard_delete_role(
    role_id: int,
    service: RoleService = Depends(get_role_service),
) -> None:
    try:
        service.hard_delete_role(role_id)
    except LookupError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc