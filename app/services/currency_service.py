from __future__ import annotations

from app.repositories.currency_repository import CurrencyRepository
from app.schemas.currency_schemas import (
    CurrencyActionResponse,
    CurrencyCreate,
    CurrencyListResponse,
    CurrencyRead,
    CurrencyUpdate,
)


class CurrencyService:
    """
    Service layer for currency-related business rules.
    """

    def __init__(self, currency_repository: CurrencyRepository) -> None:
        self.currency_repository = currency_repository

    def create_currency(self, payload: CurrencyCreate) -> CurrencyRead:
        existing = self.currency_repository.get_by_symbol(payload.symbol)
        if existing:
            if existing.is_active:
                raise ValueError("A currency with this symbol already exists.")
            raise ValueError(
                "A currency with this symbol already exists but is inactive. Reactivate it instead."
            )

        currency = self.currency_repository.create(
            symbol=payload.symbol,
            description=payload.description,
        )
        return CurrencyRead.model_validate(currency)

    def get_currency(self, currency_id: int) -> CurrencyRead:
        currency = self.currency_repository.get_by_id(currency_id)
        if not currency:
            raise LookupError("Currency not found.")
        return CurrencyRead.model_validate(currency)

    def list_currencies(
        self,
        *,
        include_inactive: bool = False,
        skip: int = 0,
        limit: int = 100,
    ) -> CurrencyListResponse:
        items = self.currency_repository.list_currencies(
            include_inactive=include_inactive,
            skip=skip,
            limit=limit,
        )
        total = self.currency_repository.count_currencies(include_inactive=include_inactive)

        return CurrencyListResponse(
            items=[CurrencyRead.model_validate(item) for item in items],
            total=total,
            skip=skip,
            limit=limit,
        )

    def update_currency(self, currency_id: int, payload: CurrencyUpdate) -> CurrencyRead:
        currency = self.currency_repository.get_by_id(currency_id)
        if not currency:
            raise LookupError("Currency not found.")

        if payload.symbol is not None:
            existing = self.currency_repository.get_by_symbol(payload.symbol)
            if existing and existing.id != currency.id:
                raise ValueError("Another currency with this symbol already exists.")

        updated = self.currency_repository.update(
            currency,
            symbol=payload.symbol,
            description=payload.description,
            is_active=payload.is_active,
        )
        return CurrencyRead.model_validate(updated)

    def deactivate_currency(self, currency_id: int) -> CurrencyActionResponse:
        currency = self.currency_repository.get_by_id(currency_id)
        if not currency:
            raise LookupError("Currency not found.")
        if not currency.is_active:
            raise ValueError("Currency is already inactive.")

        updated = self.currency_repository.deactivate(currency)
        return CurrencyActionResponse(
            message="Currency deactivated successfully.",
            currency=CurrencyRead.model_validate(updated),
        )

    def activate_currency(self, currency_id: int) -> CurrencyActionResponse:
        currency = self.currency_repository.get_by_id(currency_id)
        if not currency:
            raise LookupError("Currency not found.")
        if currency.is_active:
            raise ValueError("Currency is already active.")

        updated = self.currency_repository.activate(currency)
        return CurrencyActionResponse(
            message="Currency activated successfully.",
            currency=CurrencyRead.model_validate(updated),
        )

    def delete_currency(self, currency_id: int) -> dict:
        currency = self.currency_repository.get_by_id(currency_id)
        if not currency:
            raise LookupError("Currency not found.")

        self.currency_repository.hard_delete(currency)
        return {"message": "Currency deleted successfully."}