from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.repositories.bank_repository import BankRepository
from app.schemas.bank_schemas import (
    BankActionResponse,
    BankCreate,
    BankListResponse,
    BankRead,
    BankUpdate,
)
from app.services.bank_service import BankService

router = APIRouter(prefix="/banks", tags=["Banks"])


def get_bank_service(db: Session = Depends(get_db)) -> BankService:
    repository = BankRepository(db)
    return BankService(repository)


@router.post(
    "/banks/",
    response_model=BankRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new bank",
)
def create_bank(
    payload: BankCreate,
    service: BankService = Depends(get_bank_service),
):
    try:
        return service.create_bank(payload)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get(
    "/banks/",
    response_model=BankListResponse,
    status_code=status.HTTP_200_OK,
    summary="List banks",
)
def list_banks(
    include_inactive: bool = Query(False),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    service: BankService = Depends(get_bank_service),
):
    return service.list_banks(
        include_inactive=include_inactive,
        skip=skip,
        limit=limit,
    )


@router.get(
    "/banks/{bank_id}",
    response_model=BankRead,
    status_code=status.HTTP_200_OK,
    summary="Get bank by ID",
)
def get_bank(
    bank_id: int,
    service: BankService = Depends(get_bank_service),
):
    try:
        return service.get_bank(bank_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.put(
    "/banks/{bank_id}",
    response_model=BankRead,
    status_code=status.HTTP_200_OK,
    summary="Update bank",
)
def update_bank(
    bank_id: int,
    payload: BankUpdate,
    service: BankService = Depends(get_bank_service),
):
    try:
        return service.update_bank(bank_id, payload)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.patch(
    "/banks/{bank_id}/deactivate",
    response_model=BankActionResponse,
    status_code=status.HTTP_200_OK,
    summary="Deactivate bank",
)
def deactivate_bank(
    bank_id: int,
    service: BankService = Depends(get_bank_service),
):
    try:
        return service.deactivate_bank(bank_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.patch(
    "/banks/{bank_id}/activate",
    response_model=BankActionResponse,
    status_code=status.HTTP_200_OK,
    summary="Activate bank",
)
def activate_bank(
    bank_id: int,
    service: BankService = Depends(get_bank_service),
):
    try:
        return service.activate_bank(bank_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.delete(
    "/banks/{bank_id}",
    status_code=status.HTTP_200_OK,
    summary="Hard delete bank",
)
def delete_bank(
    bank_id: int,
    service: BankService = Depends(get_bank_service),
):
    try:
        return service.delete_bank(bank_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc