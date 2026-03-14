from __future__ import annotations

import datetime
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.all_models import Currency


class CurrencyRepository:
    """
    Repository layer for Currency persistence and query operations.
    """

    def __init__(self, db: Session) -> None:
        self.db = db

    @staticmethod
    def _utcnow() -> datetime.datetime:
        return datetime.datetime.utcnow()

    # ------------------------------------------------------------------
    # READ OPERATIONS
    # ------------------------------------------------------------------

    def get_by_id(self, currency_id: int) -> Optional[Currency]:
        stmt = select(Currency).where(Currency.id == currency_id)
        return self.db.execute(stmt).scalar_one_or_none()

    def get_by_symbol(self, symbol: str) -> Optional[Currency]:
        stmt = select(Currency).where(func.lower(Currency.symbol) == symbol.strip().lower())
        return self.db.execute(stmt).scalar_one_or_none()

    def list_currencies(
        self,
        *,
        include_inactive: bool = False,
        skip: int = 0,
        limit: int = 100,
    ) -> list[Currency]:
        stmt = select(Currency)

        if not include_inactive:
            stmt = stmt.where(Currency.is_active.is_(True))

        stmt = stmt.order_by(Currency.symbol.asc()).offset(skip).limit(limit)
        return list(self.db.execute(stmt).scalars().all())

    def count_currencies(self, *, include_inactive: bool = False) -> int:
        stmt = select(func.count(Currency.id))
        if not include_inactive:
            stmt = stmt.where(Currency.is_active.is_(True))
        return int(self.db.execute(stmt).scalar_one())

    # ------------------------------------------------------------------
    # WRITE OPERATIONS
    # ------------------------------------------------------------------

    def create(
        self,
        *,
        symbol: str,
        description: Optional[str] = None,
    ) -> Currency:
        currency = Currency(
            symbol=symbol.strip(),
            description=description.strip() if description else None,
        )
        self.db.add(currency)
        self.db.commit()
        self.db.refresh(currency)
        return currency

    def update(
        self,
        currency: Currency,
        *,
        symbol: Optional[str] = None,
        description: Optional[str] = None,
        is_active: Optional[bool] = None,
    ) -> Currency:
        if symbol is not None:
            currency.symbol = symbol.strip()
        if description is not None:
            currency.description = description.strip() if description else None
        if is_active is not None:
            currency.is_active = is_active
            currency.date_deleted = None if is_active else self._utcnow()

        self.db.add(currency)
        self.db.commit()
        self.db.refresh(currency)
        return currency

    def deactivate(self, currency: Currency) -> Currency:
        currency.is_active = False
        currency.date_deleted = self._utcnow()
        self.db.add(currency)
        self.db.commit()
        self.db.refresh(currency)
        return currency

    def activate(self, currency: Currency) -> Currency:
        currency.is_active = True
        currency.date_deleted = None
        self.db.add(currency)
        self.db.commit()
        self.db.refresh(currency)
        return currency

    def hard_delete(self, currency: Currency) -> None:
        self.db.delete(currency)
        self.db.commit()