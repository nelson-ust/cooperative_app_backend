from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.auth.dependencies import require_any_role
from app.db.database import get_db
from app.models.all_models import User
from app.repositories.cooperative_program_repository import CooperativeProgramRepository
from app.schemas.cooperative_program_schemas import (
    CooperativeProgramCreate,
    CooperativeProgramListResponse,
    CooperativeProgramPolicySettingsRead,
    CooperativeProgramRead,
    CooperativeProgramUpdate,
)
from app.services.cooperative_program_service import CooperativeProgramService

router = APIRouter( ) #tags=["Cooperative: Programs"])



def get_cooperative_program_service(
    db: Session = Depends(get_db),
) -> CooperativeProgramService:
    """
    Dependency factory for the cooperative program service.

    Keeping construction in a dedicated dependency makes the route module match
    the same dependency style used in the existing user routes.
    """
    repository = CooperativeProgramRepository(db)
    return CooperativeProgramService(repository)


@router.post(
    "/cooperative-programs/",
    response_model=CooperativeProgramRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a cooperative program",
)
def create_cooperative_program(
    payload: CooperativeProgramCreate,
    service: CooperativeProgramService = Depends(get_cooperative_program_service),
    _: User = Depends(require_any_role(["ADMIN", "SUPER_ADMIN"])),
):
    """
    Create a new cooperative program.

    The create payload includes the operational policy settings that will drive
    downstream defaults for interest, withdrawals, and dividend behavior.
    """
    try:
        return service.create_program(payload)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get(
    "/cooperative-programs/",
    response_model=CooperativeProgramListResponse,
    summary="List cooperative programs",
)
def list_cooperative_programs(
    include_inactive: bool = Query(default=False),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    service: CooperativeProgramService = Depends(get_cooperative_program_service),
    _: User = Depends(require_any_role(["ADMIN", "SUPER_ADMIN"])),
):
    """Return paginated cooperative programs for admin listing views."""
    return service.list_programs(
        include_inactive=include_inactive,
        skip=skip,
        limit=limit,
    )


@router.get(
    "/cooperative-programs/{program_id}",
    response_model=CooperativeProgramRead,
    summary="Get a cooperative program by ID",
)
def get_cooperative_program(
    program_id: int,
    service: CooperativeProgramService = Depends(get_cooperative_program_service),
    _: User = Depends(require_any_role(["ADMIN", "SUPER_ADMIN"])),
):
    """Fetch one cooperative program with its selected base currency."""
    try:
        return service.get_program(program_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get(
    "/cooperative-programs/{program_id}/policy-settings",
    response_model=CooperativeProgramPolicySettingsRead,
    summary="Get cooperative program policy settings",
)
def get_cooperative_program_policy_settings(
    program_id: int,
    service: CooperativeProgramService = Depends(get_cooperative_program_service),
    _: User = Depends(require_any_role(["ADMIN", "SUPER_ADMIN"])),
):
    """
    Return only the policy settings block for a cooperative program.

    This is particularly useful for admin forms or settings pages that load the
    policy segment independently from the rest of the program record.
    """
    try:
        return service.get_program_policy_settings(program_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.patch(
    "/cooperative-programs/{program_id}",
    response_model=CooperativeProgramRead,
    summary="Update a cooperative program",
)
def update_cooperative_program(
    program_id: int,
    payload: CooperativeProgramUpdate,
    service: CooperativeProgramService = Depends(get_cooperative_program_service),
    _: User = Depends(require_any_role(["ADMIN", "SUPER_ADMIN"])),
):
    """
    Partially update an existing cooperative program.

    Supported updates include:
    - program identity fields such as code/name/description
    - policy settings such as interest defaults, withdrawal rules, and dividend
      behavior
    - base currency selection
    - activation state for soft deactivation scenarios
    """
    try:
        return service.update_program(program_id, payload)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
