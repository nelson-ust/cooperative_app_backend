from __future__ import annotations

import datetime
from typing import List, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models.all_models import CooperativeProgram, Currency


_UNSET = object()


class CooperativeProgramRepository:
    """
    Repository for cooperative program persistence operations.

    Responsibilities
    ----------------
    - fetch cooperative programs
    - persist new and updated cooperative programs
    - perform currency lookups used by the service layer
    - provide reusable uniqueness queries for program code validation

    Non-responsibilities
    --------------------
    - HTTP error formatting
    - business rule interpretation beyond persistence concerns
    - authorization and permission checks
    """

    def __init__(self, db: Session) -> None:
        self.db = db

    # ------------------------------------------------------------------
    # PROGRAM LOOKUPS
    # ------------------------------------------------------------------

    def get_by_id(self, program_id: int) -> Optional[CooperativeProgram]:
        """Fetch a cooperative program by primary key."""
        stmt = (
            select(CooperativeProgram)
            .options(selectinload(CooperativeProgram.base_currency))
            .where(CooperativeProgram.id == program_id)
        )
        return self.db.execute(stmt).scalar_one_or_none()

    def get_by_code(self, code: str) -> Optional[CooperativeProgram]:
        """
        Fetch a cooperative program by code using case-insensitive comparison.

        The service already normalizes codes to uppercase, but keeping the query
        case-insensitive makes the check more robust against legacy records.
        """
        stmt = (
            select(CooperativeProgram)
            .options(selectinload(CooperativeProgram.base_currency))
            .where(func.lower(CooperativeProgram.code) == code.strip().lower())
        )
        return self.db.execute(stmt).scalar_one_or_none()

    def list_programs(
        self,
        *,
        include_inactive: bool = False,
        skip: int = 0,
        limit: int = 100,
    ) -> List[CooperativeProgram]:
        """Return paginated cooperative programs ordered by creation date."""
        stmt = select(CooperativeProgram).options(
            selectinload(CooperativeProgram.base_currency)
        )

        if not include_inactive:
            stmt = stmt.where(CooperativeProgram.is_active.is_(True))

        stmt = stmt.order_by(CooperativeProgram.date_created.desc()).offset(skip).limit(limit)
        return list(self.db.execute(stmt).scalars().all())

    def count_programs(self, *, include_inactive: bool = False) -> int:
        """Count cooperative programs for list pagination metadata."""
        stmt = select(func.count(CooperativeProgram.id))
        if not include_inactive:
            stmt = stmt.where(CooperativeProgram.is_active.is_(True))
        return int(self.db.execute(stmt).scalar_one())

    # ------------------------------------------------------------------
    # CURRENCY LOOKUPS
    # ------------------------------------------------------------------

    def get_currency_by_id(self, currency_id: int) -> Optional[Currency]:
        """Fetch a currency by primary key."""
        stmt = select(Currency).where(Currency.id == currency_id)
        return self.db.execute(stmt).scalar_one_or_none()

    # ------------------------------------------------------------------
    # CREATE / UPDATE
    # ------------------------------------------------------------------

    def create(
        self,
        *,
        code: str,
        name: str,
        description: Optional[str],
        allow_non_member_employees: bool,
        allow_external_non_members: bool,
        member_interest_rate,
        non_member_interest_rate,
        enforce_withdrawal_notice_days: Optional[int],
        allow_partial_withdrawal: bool,
        block_withdrawal_if_active_loan: bool,
        dividend_enabled: bool,
        dividend_note: Optional[str],
        base_currency_id: Optional[int],
    ) -> CooperativeProgram:
        """Create and persist a new cooperative program."""
        program = CooperativeProgram(
            code=code,
            name=name,
            description=description,
            allow_non_member_employees=allow_non_member_employees,
            allow_external_non_members=allow_external_non_members,
            member_interest_rate=member_interest_rate,
            non_member_interest_rate=non_member_interest_rate,
            enforce_withdrawal_notice_days=enforce_withdrawal_notice_days,
            allow_partial_withdrawal=allow_partial_withdrawal,
            block_withdrawal_if_active_loan=block_withdrawal_if_active_loan,
            dividend_enabled=dividend_enabled,
            dividend_note=dividend_note,
            base_currency_id=base_currency_id,
        )
        self.db.add(program)
        self.db.commit()
        self.db.refresh(program)
        return self.get_by_id(program.id)  # reload with base currency relationship

    def update(
        self,
        program: CooperativeProgram,
        *,
        code=_UNSET,
        name=_UNSET,
        description=_UNSET,
        allow_non_member_employees=_UNSET,
        allow_external_non_members=_UNSET,
        member_interest_rate=_UNSET,
        non_member_interest_rate=_UNSET,
        enforce_withdrawal_notice_days=_UNSET,
        allow_partial_withdrawal=_UNSET,
        block_withdrawal_if_active_loan=_UNSET,
        dividend_enabled=_UNSET,
        dividend_note=_UNSET,
        base_currency_id=_UNSET,
        is_active=_UNSET,
    ) -> CooperativeProgram:
        """
        Update a cooperative program in place.

        Notes
        -----
        A sentinel is used instead of `None` defaults so the caller can
        intentionally clear nullable fields such as `description`,
        `dividend_note`, `enforce_withdrawal_notice_days`, or `base_currency_id`.
        """
        if code is not _UNSET:
            program.code = code
        if name is not _UNSET:
            program.name = name
        if description is not _UNSET:
            program.description = description
        if allow_non_member_employees is not _UNSET:
            program.allow_non_member_employees = allow_non_member_employees
        if allow_external_non_members is not _UNSET:
            program.allow_external_non_members = allow_external_non_members
        if member_interest_rate is not _UNSET:
            program.member_interest_rate = member_interest_rate
        if non_member_interest_rate is not _UNSET:
            program.non_member_interest_rate = non_member_interest_rate
        if enforce_withdrawal_notice_days is not _UNSET:
            program.enforce_withdrawal_notice_days = enforce_withdrawal_notice_days
        if allow_partial_withdrawal is not _UNSET:
            program.allow_partial_withdrawal = allow_partial_withdrawal
        if block_withdrawal_if_active_loan is not _UNSET:
            program.block_withdrawal_if_active_loan = block_withdrawal_if_active_loan
        if dividend_enabled is not _UNSET:
            program.dividend_enabled = dividend_enabled
        if dividend_note is not _UNSET:
            program.dividend_note = dividend_note
        if base_currency_id is not _UNSET:
            program.base_currency_id = base_currency_id
        if is_active is not _UNSET:
            program.is_active = is_active
            program.date_deleted = None if is_active else datetime.datetime.utcnow()

        self.db.add(program)
        self.db.commit()
        self.db.refresh(program)
        return self.get_by_id(program.id)
