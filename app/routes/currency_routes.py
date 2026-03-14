from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.repositories.currency_repository import CurrencyRepository
from app.schemas.currency_schemas import (
    CurrencyActionResponse,
    CurrencyCreate,
    CurrencyListResponse,
    CurrencyRead,
    CurrencyUpdate,
)
from app.services.currency_service import CurrencyService

router = APIRouter() #prefix="/currencies", tags=["Currencies"])


def get_currency_service(db: Session = Depends(get_db)) -> CurrencyService:
    repository = CurrencyRepository(db)
    return CurrencyService(repository)


@router.post(
    "/currencies/",
    response_model=CurrencyRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new currency",
)
def create_currency(
    payload: CurrencyCreate,
    service: CurrencyService = Depends(get_currency_service),
):
    try:
        return service.create_currency(payload)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc


@router.get(
    "/currencies/",
    response_model=CurrencyListResponse,
    status_code=status.HTTP_200_OK,
    summary="List currencies",
)
def list_currencies(
    include_inactive: bool = Query(False),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    service: CurrencyService = Depends(get_currency_service),
):
    return service.list_currencies(
        include_inactive=include_inactive,
        skip=skip,
        limit=limit,
    )


@router.get(
    "/currencies/{currency_id}",
    response_model=CurrencyRead,
    status_code=status.HTTP_200_OK,
    summary="Get currency by ID",
)
def get_currency(
    currency_id: int,
    service: CurrencyService = Depends(get_currency_service),
):
    try:
        return service.get_currency(currency_id)
    except LookupError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc


@router.put(
    "/currencies/{currency_id}",
    response_model=CurrencyRead,
    status_code=status.HTTP_200_OK,
    summary="Update currency",
)
def update_currency(
    currency_id: int,
    payload: CurrencyUpdate,
    service: CurrencyService = Depends(get_currency_service),
):
    try:
        return service.update_currency(currency_id, payload)
    except LookupError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc


@router.patch(
    "/currencies/{currency_id}/deactivate",
    response_model=CurrencyActionResponse,
    status_code=status.HTTP_200_OK,
    summary="Deactivate currency",
)
def deactivate_currency(
    currency_id: int,
    service: CurrencyService = Depends(get_currency_service),
):
    try:
        return service.deactivate_currency(currency_id)
    except LookupError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc


@router.patch(
    "/currencies/{currency_id}/activate",
    response_model=CurrencyActionResponse,
    status_code=status.HTTP_200_OK,
    summary="Activate currency",
)
def activate_currency(
    currency_id: int,
    service: CurrencyService = Depends(get_currency_service),
):
    try:
        return service.activate_currency(currency_id)
    except LookupError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc


@router.delete(
    "/currencies/{currency_id}",
    status_code=status.HTTP_200_OK,
    summary="Hard delete currency",
)
def delete_currency(
    currency_id: int,
    service: CurrencyService = Depends(get_currency_service),
):
    try:
        return service.delete_currency(currency_id)
    except LookupError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
