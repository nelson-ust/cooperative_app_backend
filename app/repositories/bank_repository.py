from __future__ import annotations

import datetime
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.all_models import Bank


class BankRepository:
    """
    Repository layer for Bank persistence and query operations.
    """

    def __init__(self, db: Session) -> None:
        self.db = db

    @staticmethod
    def _utcnow() -> datetime.datetime:
        return datetime.datetime.utcnow()

    # ------------------------------------------------------------------
    # READ OPERATIONS
    # ------------------------------------------------------------------

    def get_by_id(self, bank_id: int) -> Optional[Bank]:
        stmt = select(Bank).where(Bank.id == bank_id)
        return self.db.execute(stmt).scalar_one_or_none()

    def get_by_name(self, name: str) -> Optional[Bank]:
        stmt = select(Bank).where(func.lower(Bank.name) == name.strip().lower())
        return self.db.execute(stmt).scalar_one_or_none()

    def list_banks(
        self,
        *,
        include_inactive: bool = False,
        skip: int = 0,
        limit: int = 100,
    ) -> list[Bank]:
        stmt = select(Bank)

        if not include_inactive:
            stmt = stmt.where(Bank.is_active.is_(True))

        stmt = stmt.order_by(Bank.name.asc()).offset(skip).limit(limit)
        return list(self.db.execute(stmt).scalars().all())

    def count_banks(self, *, include_inactive: bool = False) -> int:
        stmt = select(func.count(Bank.id))
        if not include_inactive:
            stmt = stmt.where(Bank.is_active.is_(True))
        return int(self.db.execute(stmt).scalar_one())

    # ------------------------------------------------------------------
    # WRITE OPERATIONS
    # ------------------------------------------------------------------

    def create(self, *, name: str) -> Bank:
        bank = Bank(name=name.strip())
        self.db.add(bank)
        self.db.commit()
        self.db.refresh(bank)
        return bank

    def update(
        self,
        bank: Bank,
        *,
        name: Optional[str] = None,
        is_active: Optional[bool] = None,
    ) -> Bank:
        if name is not None:
            bank.name = name.strip()

        if is_active is not None:
            bank.is_active = is_active
            bank.date_deleted = None if is_active else self._utcnow()

        self.db.add(bank)
        self.db.commit()
        self.db.refresh(bank)
        return bank

    def deactivate(self, bank: Bank) -> Bank:
        bank.is_active = False
        bank.date_deleted = self._utcnow()
        self.db.add(bank)
        self.db.commit()
        self.db.refresh(bank)
        return bank

    def activate(self, bank: Bank) -> Bank:
        bank.is_active = True
        bank.date_deleted = None
        self.db.add(bank)
        self.db.commit()
        self.db.refresh(bank)
        return bank

    def hard_delete(self, bank: Bank) -> None:
        self.db.delete(bank)
        self.db.commit()