from __future__ import annotations

from typing import Dict, Optional

from app.repositories.cooperative_program_repository import CooperativeProgramRepository
from app.schemas.cooperative_program_schemas import (
    CooperativeProgramCreate,
    CooperativeProgramUpdate,
)


class CooperativeProgramService:
    """
    Service layer for cooperative program management.

    Responsibilities
    ----------------
    - validate create/update inputs against business rules
    - enforce program code uniqueness
    - validate selected base currency
    - coordinate persistence through the repository
    - return serialized API-ready payloads

    Business context
    ----------------
    A cooperative program is the root scope for all cooperative operations.
    Contributors, loans, contributions, withdrawals, notifications, expenses,
    and dividend runs all hang off a specific program. Because of that, program
    setup is an administrative task that must validate policy defaults early.
    """

    def __init__(self, cooperative_program_repository: CooperativeProgramRepository) -> None:
        self.cooperative_program_repository = cooperative_program_repository

    # ------------------------------------------------------------------
    # HELPERS
    # ------------------------------------------------------------------

    @staticmethod
    def _normalize_code(code: str) -> str:
        """Normalize program codes for deterministic uniqueness checks."""
        return code.strip().upper()

    @staticmethod
    def _serialize_currency(currency) -> Optional[Dict]:
        """Convert a Currency ORM object to a compact response dictionary."""
        if currency is None:
            return None
        return {
            "id": currency.id,
            "symbol": currency.symbol,
            "description": currency.description,
        }

    def _build_policy_settings(self, program) -> Dict:
        """
        Build the grouped policy settings projection for the API response.

        Keeping this transformation in one helper ensures the main read endpoint
        and the dedicated policy-settings endpoint always stay consistent.
        """
        base_currency = self._serialize_currency(program.base_currency)
        return {
            "allow_non_member_employees": program.allow_non_member_employees,
            "allow_external_non_members": program.allow_external_non_members,
            "member_interest_rate": program.member_interest_rate,
            "non_member_interest_rate": program.non_member_interest_rate,
            "enforce_withdrawal_notice_days": program.enforce_withdrawal_notice_days,
            "allow_partial_withdrawal": program.allow_partial_withdrawal,
            "block_withdrawal_if_active_loan": program.block_withdrawal_if_active_loan,
            "dividend_enabled": program.dividend_enabled,
            "dividend_note": program.dividend_note,
            "base_currency_id": program.base_currency_id,
            "base_currency": base_currency,
        }

    def _serialize_program(self, program) -> Dict:
        """Convert a CooperativeProgram ORM object into the API response shape."""
        base_currency = self._serialize_currency(program.base_currency)
        policy_settings = self._build_policy_settings(program)

        return {
            "id": program.id,
            "code": program.code,
            "name": program.name,
            "description": program.description,
            "allow_non_member_employees": program.allow_non_member_employees,
            "allow_external_non_members": program.allow_external_non_members,
            "member_interest_rate": program.member_interest_rate,
            "non_member_interest_rate": program.non_member_interest_rate,
            "enforce_withdrawal_notice_days": program.enforce_withdrawal_notice_days,
            "allow_partial_withdrawal": program.allow_partial_withdrawal,
            "block_withdrawal_if_active_loan": program.block_withdrawal_if_active_loan,
            "dividend_enabled": program.dividend_enabled,
            "dividend_note": program.dividend_note,
            "base_currency_id": program.base_currency_id,
            "base_currency": base_currency,
            "is_active": program.is_active,
            "date_created": program.date_created,
            "date_updated": program.date_updated,
            "date_deleted": program.date_deleted,
            "policy_settings": policy_settings,
        }

    def _ensure_code_is_unique(self, code: str, *, exclude_program_id: Optional[int] = None) -> None:
        """
        Enforce cooperative program code uniqueness.

        The database also has a unique constraint on `code`, but this service
        check provides a cleaner, deterministic API error before a commit-level
        integrity error occurs.
        """
        existing = self.cooperative_program_repository.get_by_code(code)
        if existing and existing.id != exclude_program_id:
            raise ValueError(f"Cooperative program with code '{code}' already exists.")

    def _validate_base_currency(self, base_currency_id: Optional[int]):
        """
        Validate the selected base currency.

        Returning the currency object is not strictly necessary for persistence,
        but performing the lookup here guarantees the client cannot point a
        program to a missing currency record.
        """
        if base_currency_id is None:
            return None

        currency = self.cooperative_program_repository.get_currency_by_id(base_currency_id)
        if not currency:
            raise LookupError(f"Currency with id={base_currency_id} was not found.")
        return currency

    # ------------------------------------------------------------------
    # CREATE
    # ------------------------------------------------------------------

    def create_program(self, payload: CooperativeProgramCreate):
        """
        Create a cooperative program after validating uniqueness and currency.
        """
        normalized_code = self._normalize_code(payload.code)
        self._ensure_code_is_unique(normalized_code)
        self._validate_base_currency(payload.base_currency_id)

        program = self.cooperative_program_repository.create(
            code=normalized_code,
            name=payload.name,
            description=payload.description,
            allow_non_member_employees=payload.allow_non_member_employees,
            allow_external_non_members=payload.allow_external_non_members,
            member_interest_rate=payload.member_interest_rate,
            non_member_interest_rate=payload.non_member_interest_rate,
            enforce_withdrawal_notice_days=payload.enforce_withdrawal_notice_days,
            allow_partial_withdrawal=payload.allow_partial_withdrawal,
            block_withdrawal_if_active_loan=payload.block_withdrawal_if_active_loan,
            dividend_enabled=payload.dividend_enabled,
            dividend_note=payload.dividend_note,
            base_currency_id=payload.base_currency_id,
        )
        return self._serialize_program(program)

    # ------------------------------------------------------------------
    # READ
    # ------------------------------------------------------------------

    def get_program(self, program_id: int):
        """Return a single cooperative program by id."""
        program = self.cooperative_program_repository.get_by_id(program_id)
        if not program:
            raise LookupError(f"Cooperative program with id={program_id} was not found.")
        return self._serialize_program(program)

    def get_program_policy_settings(self, program_id: int):
        """
        Return only the policy settings of a cooperative program.

        This endpoint is useful for admin screens that need to render the
        configured operational defaults without loading the full program object.
        """
        program = self.cooperative_program_repository.get_by_id(program_id)
        if not program:
            raise LookupError(f"Cooperative program with id={program_id} was not found.")
        return self._build_policy_settings(program)

    def list_programs(
        self,
        *,
        include_inactive: bool = False,
        skip: int = 0,
        limit: int = 100,
    ):
        """Return paginated cooperative programs for admin listing views."""
        items = self.cooperative_program_repository.list_programs(
            include_inactive=include_inactive,
            skip=skip,
            limit=limit,
        )
        total = self.cooperative_program_repository.count_programs(
            include_inactive=include_inactive
        )
        serialized = [self._serialize_program(item) for item in items]
        return {"total": total, "items": serialized}

    # ------------------------------------------------------------------
    # UPDATE
    # ------------------------------------------------------------------

    def update_program(self, program_id: int, payload: CooperativeProgramUpdate):
        """
        Update a cooperative program.

        Validation handled here:
        - referenced program must exist
        - updated code must remain unique
        - selected base currency must exist when supplied

        Implementation detail
        ---------------------
        `model_dump(exclude_unset=True)` is used so PATCH requests can cleanly
        distinguish between:
        - omitted fields (leave untouched)
        - explicit nulls for nullable fields (clear the current value)
        """
        program = self.cooperative_program_repository.get_by_id(program_id)
        if not program:
            raise LookupError(f"Cooperative program with id={program_id} was not found.")

        update_data = payload.model_dump(exclude_unset=True)

        if "code" in update_data:
            update_data["code"] = self._normalize_code(update_data["code"])
            self._ensure_code_is_unique(update_data["code"], exclude_program_id=program.id)

        if "base_currency_id" in update_data and update_data["base_currency_id"] is not None:
            self._validate_base_currency(update_data["base_currency_id"])

        updated = self.cooperative_program_repository.update(program, **update_data)
        return self._serialize_program(updated)
