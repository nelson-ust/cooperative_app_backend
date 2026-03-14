from __future__ import annotations

from app.repositories.bank_repository import BankRepository
from app.schemas.bank_schemas import (
    BankActionResponse,
    BankCreate,
    BankListResponse,
    BankRead,
    BankUpdate,
)


class BankService:
    """
    Service layer for bank-related business rules.
    """

    def __init__(self, bank_repository: BankRepository) -> None:
        self.bank_repository = bank_repository

    def create_bank(self, payload: BankCreate) -> BankRead:
        existing = self.bank_repository.get_by_name(payload.name)
        if existing:
            if existing.is_active:
                raise ValueError("A bank with this name already exists.")
            raise ValueError(
                "A bank with this name already exists but is inactive. Reactivate it instead."
            )

        bank = self.bank_repository.create(name=payload.name)
        return BankRead.model_validate(bank)

    def get_bank(self, bank_id: int) -> BankRead:
        bank = self.bank_repository.get_by_id(bank_id)
        if not bank:
            raise LookupError("Bank not found.")
        return BankRead.model_validate(bank)

    def list_banks(
        self,
        *,
        include_inactive: bool = False,
        skip: int = 0,
        limit: int = 100,
    ) -> BankListResponse:
        items = self.bank_repository.list_banks(
            include_inactive=include_inactive,
            skip=skip,
            limit=limit,
        )
        total = self.bank_repository.count_banks(include_inactive=include_inactive)

        return BankListResponse(
            items=[BankRead.model_validate(item) for item in items],
            total=total,
            skip=skip,
            limit=limit,
        )

    def update_bank(self, bank_id: int, payload: BankUpdate) -> BankRead:
        bank = self.bank_repository.get_by_id(bank_id)
        if not bank:
            raise LookupError("Bank not found.")

        if payload.name is not None:
            existing = self.bank_repository.get_by_name(payload.name)
            if existing and existing.id != bank.id:
                raise ValueError("Another bank with this name already exists.")

        updated = self.bank_repository.update(
            bank,
            name=payload.name,
            is_active=payload.is_active,
        )
        return BankRead.model_validate(updated)

    def deactivate_bank(self, bank_id: int) -> BankActionResponse:
        bank = self.bank_repository.get_by_id(bank_id)
        if not bank:
            raise LookupError("Bank not found.")
        if not bank.is_active:
            raise ValueError("Bank is already inactive.")

        updated = self.bank_repository.deactivate(bank)
        return BankActionResponse(
            message="Bank deactivated successfully.",
            bank=BankRead.model_validate(updated),
        )

    def activate_bank(self, bank_id: int) -> BankActionResponse:
        bank = self.bank_repository.get_by_id(bank_id)
        if not bank:
            raise LookupError("Bank not found.")
        if bank.is_active:
            raise ValueError("Bank is already active.")

        updated = self.bank_repository.activate(bank)
        return BankActionResponse(
            message="Bank activated successfully.",
            bank=BankRead.model_validate(updated),
        )

    def delete_bank(self, bank_id: int) -> dict:
        bank = self.bank_repository.get_by_id(bank_id)
        if not bank:
            raise LookupError("Bank not found.")

        self.bank_repository.hard_delete(bank)
        return {"message": "Bank deleted successfully."}