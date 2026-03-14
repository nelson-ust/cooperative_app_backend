from __future__ import annotations

"""
services/cooperative_loan_type_service.py

Service layer for the Cooperative Loan Type module.

Purpose
-------
This service provides the application-facing orchestration layer for managing
cooperative loan types.

Why this layer exists
---------------------
Even though the repository already contains the main persistence and validation
logic, this service is still useful because it:

- keeps API routes thin and readable
- provides a stable application boundary
- creates a clean place for future cross-cutting logic such as:
  - notifications
  - audit enrichment
  - caching
  - policy enforcement
  - analytics hooks

Current design
--------------
This service is intentionally thin and delegates most work directly to the
repository. That is appropriate for this module because the core business logic
is straightforward and repository-centered.
"""

from typing import Optional

from app.repositories.cooperative_loan_type_repository import CooperativeLoanTypeRepository


class CooperativeLoanTypeService:
    """
    Application service for cooperative loan type operations.
    """

    def __init__(self, repository: CooperativeLoanTypeRepository):
        """
        Initialize the service with its repository dependency.
        """
        self.repository = repository

    def create_loan_type(self, payload):
        """
        Create a cooperative loan type.

        Delegates program existence validation, uniqueness validation, and
        business-rule validation to the repository.
        """
        return self.repository.create_loan_type(payload)

    def update_loan_type(self, loan_type_id: int, payload):
        """
        Update a cooperative loan type.
        """
        return self.repository.update_loan_type(loan_type_id, payload)

    def get_loan_type(self, loan_type_id: int):
        """
        Retrieve a single cooperative loan type by id.
        """
        return self.repository.get_loan_type(loan_type_id)

    def list_loan_types(
        self,
        *,
        program_id: Optional[int] = None,
        include_inactive: bool = False,
        skip: int = 0,
        limit: int = 100,
    ):
        """
        List cooperative loan types with optional filters.
        """
        return self.repository.list_loan_types(
            program_id=program_id,
            include_inactive=include_inactive,
            skip=skip,
            limit=limit,
        )

    def get_loan_type_config(self, loan_type_id: int):
        """
        Retrieve the focused configuration payload for loan creation flows.
        """
        return self.repository.get_loan_type_config(loan_type_id)