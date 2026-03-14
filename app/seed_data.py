# from __future__ import annotations

# import datetime
# import os
# from typing import Iterable, Sequence

# import typer
# from sqlalchemy import select
# from sqlalchemy.orm import Session

# from app.auth.security import get_password_hash
# from app.db.database import SessionLocal
# from app.models.all_models import (
#     CooperativeContributor,
#     CooperativeMemberStatus,
#     CooperativeMemberType,
#     CooperativeMembershipClass,
#     CooperativeProgram,
#     Currency,
#     Role,
#     User,
#     UserRoleAssociation,
# )

# app = typer.Typer(help="Seed initial application data for the Cooperative App.")


# # ============================================================================
# # CONFIGURATION
# # ============================================================================

# SUPERUSER_FIRST_NAME = os.getenv("SEED_SUPERUSER_FIRST_NAME", "Nelson")
# SUPERUSER_LAST_NAME = os.getenv("SEED_SUPERUSER_LAST_NAME", "Attah")
# SUPERUSER_OTHER_NAMES = os.getenv("SEED_SUPERUSER_OTHER_NAMES", "")
# SUPERUSER_EMAIL = os.getenv("SEED_SUPERUSER_EMAIL", "nelson.attah@live.com").strip().lower()
# SUPERUSER_PHONE = os.getenv("SEED_SUPERUSER_PHONE", "07037176436").strip()
# SUPERUSER_PASSWORD = os.getenv("SEED_SUPERUSER_PASSWORD", "ChangeMe123!")

# DEFAULT_PROGRAM_CODE = os.getenv("SEED_DEFAULT_PROGRAM_CODE", "COOP_MAIN")
# DEFAULT_PROGRAM_NAME = os.getenv("SEED_DEFAULT_PROGRAM_NAME", "Main Cooperative Program")
# DEFAULT_PROGRAM_DESCRIPTION = os.getenv(
#     "SEED_DEFAULT_PROGRAM_DESCRIPTION",
#     "Default seeded cooperative program.",
# )
# DEFAULT_MEMBERSHIP_NO = os.getenv("SEED_SUPERUSER_MEMBERSHIP_NO", "COOP-000001")
# DEFAULT_MONTHLY_CONTRIBUTION = os.getenv("SEED_SUPERUSER_MONTHLY_CONTRIBUTION", "0")


# # ============================================================================
# # ROLE DEFINITIONS
# # ============================================================================

# ROLE_SEEDS: Sequence[dict[str, str]] = [
#     {
#         "code": "SUPER_ADMIN",
#         "name": "Super Admin",
#         "description": "Full administrative access across the cooperative application.",
#     },
#     # {
#     #     "code": "CONTRIBUTOR",
#     #     "name": "Contributor",
#     #     "description": "Standard contributor role for members using the platform.",
#     # },
#     {
#         "code": "NON_MEMBER_BORROWER",
#         "name": "Non-Member Borrower",
#         "description": "Borrower role for eligible non-contributing employee borrowers.",
#     },
#     {
#         "code": "FINANCIAL_SECRETARY",
#         "name": "Financial Secretary",
#         "description": "Can verify contributions, loan repayments, and payment evidence.",
#     },
#     {
#         "code": "TREASURER",
#         "name": "Treasurer",
#         "description": "Responsible for treasury oversight, approvals, and disbursement visibility.",
#     },
#     {
#         "code": "PRESIDENT",
#         "name": "President",
#         "description": "Executive cooperative approval and governance role.",
#     },
#     {
#         "code": "AUDITOR",
#         "name": "Auditor",
#         "description": "Can review transactions, requests, and financial audit trails.",
#     },
#     {
#         "code": "FINANCE_OFFICER",
#         "name": "Finance Officer",
#         "description": "Handles financial processing, postings, and related operations.",
#     },
#     {
#         "code": "LOAN_COMMITTEE_MEMBER",
#         "name": "Loan Committee Member",
#         "description": "Participates in loan review and committee decisions.",
#     },
#     {
#         "code": "LOAN_COMMITTEE_CHAIR",
#         "name": "Loan Committee Chair",
#         "description": "Leads loan committee reviews and committee approvals.",
#     },
#     {
#         "code": "KYC_OFFICER",
#         "name": "KYC Officer",
#         "description": "Responsible for contributor identity and KYC verification.",
#     },
#     {
#         "code": "REPORT_OFFICER",
#         "name": "Report Officer",
#         "description": "Can access and generate reports and operational summaries.",
#     },
#     {
#         "code": "NOTIFICATION_OFFICER",
#         "name": "Notification Officer",
#         "description": "Manages outbound contributor notifications and messaging workflows.",
#     },
#     {
#         "code": "MEMBER_SERVICES",
#         "name": "Member Services",
#         "description": "Supports contributor onboarding, profile maintenance, and member support.",
#     },
# ]


# # ============================================================================
# # HELPERS
# # ============================================================================

# def get_or_create_currency(
#     db: Session,
#     *,
#     symbol: str,
#     description: str,
# ) -> Currency:
#     stmt = select(Currency).where(Currency.symbol == symbol)
#     existing = db.execute(stmt).scalar_one_or_none()
#     if existing:
#         return existing

#     currency = Currency(symbol=symbol, description=description)
#     db.add(currency)
#     db.flush()
#     return currency


# def get_or_create_role(
#     db: Session,
#     *,
#     code: str,
#     name: str,
#     description: str | None = None,
# ) -> Role:
#     stmt = select(Role).where(Role.code == code)
#     existing = db.execute(stmt).scalar_one_or_none()

#     if existing:
#         existing.name = name
#         existing.description = description
#         existing.is_active = True
#         existing.date_deleted = None
#         db.add(existing)
#         db.flush()
#         return existing

#     role = Role(
#         code=code,
#         name=name,
#         description=description,
#         is_active=True,
#     )
#     db.add(role)
#     db.flush()
#     return role


# # def get_or_create_user(
# #     db: Session,
# #     *,
# #     first_name: str,
# #     last_name: str,
# #     other_names: str | None,
# #     email: str,
# #     phone_number: str | None,
# #     raw_password: str,
# #     is_verified: bool = True,
# #     is_superuser: bool = True,
# # ) -> User:
# #     stmt = select(User).where(User.email == email)
# #     existing = db.execute(stmt).scalar_one_or_none()

# #     password_hash = get_password_hash(raw_password)

# #     if existing:
# #         existing.first_name = first_name
# #         existing.last_name = last_name
# #         existing.other_names = other_names or None
# #         existing.phone_number = phone_number or None
# #         existing.password_hash = password_hash
# #         existing.is_verified = is_verified
# #         existing.is_superuser = is_superuser
# #         existing.is_active = True
# #         existing.date_deleted = None
# #         db.add(existing)
# #         db.flush()
# #         return existing

# #     user = User(
# #         first_name=first_name,
# #         last_name=last_name,
# #         other_names=other_names or None,
# #         email=email,
# #         phone_number=phone_number or None,
# #         password_hash=password_hash,
# #         is_verified=is_verified,
# #         is_superuser=is_superuser,
# #         is_active=True,
# #     )
# #     db.add(user)
# #     db.flush()
# #     return user


# def get_or_create_user(
#     db: Session,
#     *,
#     first_name: str,
#     last_name: str,
#     other_names: str | None,
#     email: str,
#     phone_number: str | None,
#     raw_password: str,
#     is_verified: bool = True,
#     is_superuser: bool = True,
# ) -> User:
#     stmt = select(User).where(User.email == email)
#     existing = db.execute(stmt).scalar_one_or_none()

#     if len(raw_password.encode("utf-8")) > 72:
#         raise ValueError(
#             "SEED_SUPERUSER_PASSWORD is too long for bcrypt. "
#             "Use a password not longer than 72 bytes."
#         )

#     password_hash = get_password_hash(raw_password)

#     if existing:
#         existing.first_name = first_name
#         existing.last_name = last_name
#         existing.other_names = other_names or None
#         existing.phone_number = phone_number or None
#         existing.password_hash = password_hash
#         existing.is_verified = is_verified
#         existing.is_superuser = is_superuser
#         existing.is_active = True
#         existing.date_deleted = None
#         db.add(existing)
#         db.flush()
#         return existing

#     user = User(
#         first_name=first_name,
#         last_name=last_name,
#         other_names=other_names or None,
#         email=email,
#         phone_number=phone_number or None,
#         password_hash=password_hash,
#         is_verified=is_verified,
#         is_superuser=is_superuser,
#         is_active=True,
#     )
#     db.add(user)
#     db.flush()
#     return user

# def ensure_user_roles(
#     db: Session,
#     *,
#     user: User,
#     roles: Iterable[Role],
# ) -> None:
#     existing_stmt = select(UserRoleAssociation).where(UserRoleAssociation.user_id == user.id)
#     existing_links = db.execute(existing_stmt).scalars().all()
#     existing_role_ids = {link.role_id for link in existing_links}

#     for role in roles:
#         if role.id in existing_role_ids:
#             continue

#         link = UserRoleAssociation(user_id=user.id, role_id=role.id)
#         db.add(link)

#     db.flush()


# def get_or_create_program(
#     db: Session,
#     *,
#     code: str,
#     name: str,
#     description: str | None,
#     base_currency_id: int | None = None,
# ) -> CooperativeProgram:
#     stmt = select(CooperativeProgram).where(CooperativeProgram.code == code)
#     existing = db.execute(stmt).scalar_one_or_none()

#     if existing:
#         existing.name = name
#         existing.description = description
#         if base_currency_id is not None:
#             existing.base_currency_id = base_currency_id
#         existing.is_active = True
#         existing.date_deleted = None
#         db.add(existing)
#         db.flush()
#         return existing

#     program = CooperativeProgram(
#         code=code,
#         name=name,
#         description=description,
#         base_currency_id=base_currency_id,
#         is_active=True,
#     )
#     db.add(program)
#     db.flush()
#     return program


# def get_or_create_superuser_contributor(
#     db: Session,
#     *,
#     user: User,
#     program: CooperativeProgram,
#     membership_no: str,
# ) -> CooperativeContributor:
#     stmt = select(CooperativeContributor).where(CooperativeContributor.user_id == user.id)
#     existing = db.execute(stmt).scalar_one_or_none()

#     if existing:
#         existing.program_id = program.id
#         existing.member_type = CooperativeMemberType.EMPLOYEE
#         existing.member_status = CooperativeMemberStatus.ACTIVE
#         existing.membership_class = CooperativeMembershipClass.CONTRIBUTING_MEMBER
#         existing.membership_no = membership_no
#         existing.joined_on = existing.joined_on or datetime.date.today()
#         existing.monthly_contribution_amount = DEFAULT_MONTHLY_CONTRIBUTION
#         existing.kyc_verification_status = existing.kyc_verification_status
#         existing.is_active = True
#         existing.date_deleted = None
#         db.add(existing)
#         db.flush()
#         return existing

#     contributor = CooperativeContributor(
#         program_id=program.id,
#         user_id=user.id,
#         member_type=CooperativeMemberType.EMPLOYEE,
#         member_status=CooperativeMemberStatus.ACTIVE,
#         membership_class=CooperativeMembershipClass.CONTRIBUTING_MEMBER,
#         membership_no=membership_no,
#         joined_on=datetime.date.today(),
#         monthly_contribution_amount=DEFAULT_MONTHLY_CONTRIBUTION,
#         address="Port Harcourt, Nigeria",
#         organization_staff_code="SUPERADMIN-001",
#         contribution_balance_cached=0,
#         wallet_balance_cached=0,
#         outstanding_loan_balance_cached=0,
#         is_active=True,
#     )
#     db.add(contributor)
#     db.flush()
#     return contributor


# # ============================================================================
# # SEED OPERATIONS
# # ============================================================================

# def seed_roles(db: Session) -> list[Role]:
#     typer.echo("Seeding roles...")
#     roles: list[Role] = []

#     for item in ROLE_SEEDS:
#         role = get_or_create_role(
#             db,
#             code=item["code"],
#             name=item["name"],
#             description=item.get("description"),
#         )
#         roles.append(role)

#     db.commit()
#     typer.echo(f"Seeded/updated {len(roles)} roles.")
#     return roles


# def seed_superuser(
#     db: Session,
#     *,
#     assign_all_roles: bool = True,
#     create_contributor_profile: bool = True,
# ) -> tuple[User, CooperativeProgram | None, CooperativeContributor | None]:
#     typer.echo("Seeding super user...")

#     ngn = get_or_create_currency(db, symbol="₦", description="Naira")

#     user = get_or_create_user(
#         db,
#         first_name=SUPERUSER_FIRST_NAME,
#         last_name=SUPERUSER_LAST_NAME,
#         other_names=SUPERUSER_OTHER_NAMES or None,
#         email=SUPERUSER_EMAIL,
#         phone_number=SUPERUSER_PHONE,
#         raw_password=SUPERUSER_PASSWORD,
#         is_verified=True,
#         is_superuser=True,
#     )

#     program: CooperativeProgram | None = None
#     contributor: CooperativeContributor | None = None

#     if assign_all_roles:
#         stmt = select(Role)
#         all_roles = db.execute(stmt).scalars().all()
#         ensure_user_roles(db, user=user, roles=all_roles)

#     if create_contributor_profile:
#         program = get_or_create_program(
#             db,
#             code=DEFAULT_PROGRAM_CODE,
#             name=DEFAULT_PROGRAM_NAME,
#             description=DEFAULT_PROGRAM_DESCRIPTION,
#             base_currency_id=ngn.id,
#         )
#         contributor = get_or_create_superuser_contributor(
#             db,
#             user=user,
#             program=program,
#             membership_no=DEFAULT_MEMBERSHIP_NO,
#         )

#     db.commit()

#     typer.echo(f"Super user ready: {user.email}")
#     typer.echo(f"Phone: {user.phone_number}")
#     typer.echo("Password seeded from SEED_SUPERUSER_PASSWORD env var or default fallback.")
#     return user, program, contributor


# # ============================================================================
# # CLI COMMANDS
# # ============================================================================

# # @app.command()
# # def run(
# #     roles_only: bool = typer.Option(
# #         False,
# #         "--roles-only",
# #         help="Seed only roles.",
# #     ),
# #     skip_contributor_profile: bool = typer.Option(
# #         False,
# #         "--skip-contributor-profile",
# #         help="Do not create a contributor profile for the super user.",
# #     ),
# #     skip_superuser: bool = typer.Option(
# #         False,
# #         "--skip-superuser",
# #         help="Do not seed the super user.",
# #     ),
# # ) -> None:
# #     """
# #     Seed initial cooperative data.

# #     Examples
# #     --------
# #     python -m app.seed_data run
# #     python -m app.seed_data run --roles-only
# #     """
# #     db = SessionLocal()
# #     try:
# #         seed_roles(db)

# #         if not roles_only and not skip_superuser:
# #             seed_superuser(
# #                 db,
# #                 assign_all_roles=True,
# #                 create_contributor_profile=not skip_contributor_profile,
# #             )

# #         typer.echo("Seeding completed successfully.")
# #     except Exception as exc:
# #         db.rollback()
# #         typer.echo(f"Seeding failed: {exc}", err=True)
# #         raise
# #     finally:
# #         db.close()

# # ============================================================================
# # CLI COMMANDS
# # ============================================================================

# @app.callback()
# def main() -> None:
#     """
#     Seed initial application data for the Cooperative App.
#     """
#     pass


# @app.command("run")
# def run(
#     roles_only: bool = typer.Option(
#         False,
#         "--roles-only",
#         help="Seed only roles.",
#     ),
#     skip_contributor_profile: bool = typer.Option(
#         False,
#         "--skip-contributor-profile",
#         help="Do not create a contributor profile for the super user.",
#     ),
#     skip_superuser: bool = typer.Option(
#         False,
#         "--skip-superuser",
#         help="Do not seed the super user.",
#     ),
# ) -> None:
#     """
#     Seed initial cooperative data.

#     Examples
#     --------
#     python -m app.seed_data run
#     python -m app.seed_data run --roles-only
#     """
#     db = SessionLocal()
#     try:
#         seed_roles(db)

#         if not roles_only and not skip_superuser:
#             seed_superuser(
#                 db,
#                 assign_all_roles=True,
#                 create_contributor_profile=not skip_contributor_profile,
#             )

#         typer.echo("Seeding completed successfully.")
#     except Exception as exc:
#         db.rollback()
#         typer.echo(f"Seeding failed: {exc}", err=True)
#         raise
#     finally:
#         db.close()


# if __name__ == "__main__":
#     app()

from __future__ import annotations

import datetime
import os
from decimal import Decimal, InvalidOperation
from typing import Iterable, Sequence

import typer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.security import get_password_hash
from app.db.database import SessionLocal
from app.models.all_models import (
    CooperativeContributor,
    CooperativeMemberStatus,
    CooperativeMemberType,
    CooperativeMembershipClass,
    CooperativeProgram,
    Currency,
    Role,
    User,
    UserRoleAssociation,
)

app = typer.Typer(help="Seed initial application data for the Cooperative App.")


# ============================================================================
# CONFIGURATION
# ============================================================================

BCRYPT_MAX_PASSWORD_BYTES = 72
DEFAULT_SAFE_SUPERUSER_PASSWORD = "ChangeMe123!"


def _clean_env(value: str | None, default: str = "") -> str:
    """
    Normalize environment variable values.

    - strips whitespace
    - strips accidental wrapping single/double quotes
    """
    raw = value if value is not None else default
    cleaned = raw.strip().strip('"').strip("'").strip()
    return cleaned


SUPERUSER_FIRST_NAME = _clean_env(os.getenv("SEED_SUPERUSER_FIRST_NAME"), "Nelson")
SUPERUSER_LAST_NAME = _clean_env(os.getenv("SEED_SUPERUSER_LAST_NAME"), "Attah")
SUPERUSER_OTHER_NAMES = _clean_env(os.getenv("SEED_SUPERUSER_OTHER_NAMES"), "")
SUPERUSER_EMAIL = _clean_env(os.getenv("SEED_SUPERUSER_EMAIL"), "nelson.attah@live.com").lower()
SUPERUSER_PHONE = _clean_env(os.getenv("SEED_SUPERUSER_PHONE"), "07037176436")
SUPERUSER_PASSWORD = _clean_env(os.getenv("SEED_SUPERUSER_PASSWORD"), DEFAULT_SAFE_SUPERUSER_PASSWORD)

DEFAULT_PROGRAM_CODE = _clean_env(os.getenv("SEED_DEFAULT_PROGRAM_CODE"), "COOP_MAIN")
DEFAULT_PROGRAM_NAME = _clean_env(os.getenv("SEED_DEFAULT_PROGRAM_NAME"), "Main Cooperative Program")
DEFAULT_PROGRAM_DESCRIPTION = _clean_env(
    os.getenv("SEED_DEFAULT_PROGRAM_DESCRIPTION"),
    "Default seeded cooperative program.",
)
DEFAULT_MEMBERSHIP_NO = _clean_env(os.getenv("SEED_SUPERUSER_MEMBERSHIP_NO"), "COOP-000001")
DEFAULT_MONTHLY_CONTRIBUTION_RAW = _clean_env(os.getenv("SEED_SUPERUSER_MONTHLY_CONTRIBUTION"), "0")


# ============================================================================
# ROLE DEFINITIONS
# ============================================================================

ROLE_SEEDS: Sequence[dict[str, str]] = [
    {
        "code": "SUPER_ADMIN",
        "name": "Super Admin",
        "description": "Full administrative access across the cooperative application.",
    },
    {
        "code": "NON_MEMBER_BORROWER",
        "name": "Non-Member Borrower",
        "description": "Borrower role for eligible non-contributing employee borrowers.",
    },
    {
        "code": "FINANCIAL_SECRETARY",
        "name": "Financial Secretary",
        "description": "Can verify contributions, loan repayments, and payment evidence.",
    },
    {
        "code": "TREASURER",
        "name": "Treasurer",
        "description": "Responsible for treasury oversight, approvals, and disbursement visibility.",
    },
    {
        "code": "PRESIDENT",
        "name": "President",
        "description": "Executive cooperative approval and governance role.",
    },
    {
        "code": "AUDITOR",
        "name": "Auditor",
        "description": "Can review transactions, requests, and financial audit trails.",
    },
    {
        "code": "FINANCE_OFFICER",
        "name": "Finance Officer",
        "description": "Handles financial processing, postings, and related operations.",
    },
    {
        "code": "LOAN_COMMITTEE_MEMBER",
        "name": "Loan Committee Member",
        "description": "Participates in loan review and committee decisions.",
    },
    {
        "code": "LOAN_COMMITTEE_CHAIR",
        "name": "Loan Committee Chair",
        "description": "Leads loan committee reviews and committee approvals.",
    },
    {
        "code": "KYC_OFFICER",
        "name": "KYC Officer",
        "description": "Responsible for contributor identity and KYC verification.",
    },
    {
        "code": "REPORT_OFFICER",
        "name": "Report Officer",
        "description": "Can access and generate reports and operational summaries.",
    },
    {
        "code": "NOTIFICATION_OFFICER",
        "name": "Notification Officer",
        "description": "Manages outbound contributor notifications and messaging workflows.",
    },
    {
        "code": "MEMBER_SERVICES",
        "name": "Member Services",
        "description": "Supports contributor onboarding, profile maintenance, and member support.",
    },
]


# ============================================================================
# HELPER NORMALIZERS
# ============================================================================

def _parse_decimal(value: str, default: str = "0") -> Decimal:
    """
    Parse Decimal safely from environment-like strings.
    """
    candidate = value or default
    try:
        return Decimal(candidate)
    except (InvalidOperation, ValueError):
        raise ValueError(
            f"Invalid decimal value '{candidate}' for DEFAULT_MONTHLY_CONTRIBUTION."
        )


DEFAULT_MONTHLY_CONTRIBUTION = _parse_decimal(DEFAULT_MONTHLY_CONTRIBUTION_RAW, "0")


def _normalize_password_for_bcrypt(password: str) -> tuple[str, bool]:
    """
    Normalize the password used during seed.

    Returns:
        (final_password, used_fallback)

    Behavior:
    - trims whitespace
    - strips surrounding quotes if present
    - uses a safe fallback if empty
    - uses a safe fallback if password exceeds bcrypt 72-byte limit
    """
    cleaned = _clean_env(password, DEFAULT_SAFE_SUPERUSER_PASSWORD)

    if not cleaned:
        return DEFAULT_SAFE_SUPERUSER_PASSWORD, True

    if len(cleaned.encode("utf-8")) > BCRYPT_MAX_PASSWORD_BYTES:
        return DEFAULT_SAFE_SUPERUSER_PASSWORD, True

    return cleaned, False


# ============================================================================
# HELPERS
# ============================================================================

def get_or_create_currency(
    db: Session,
    *,
    symbol: str,
    description: str,
) -> Currency:
    stmt = select(Currency).where(Currency.symbol == symbol)
    existing = db.execute(stmt).scalar_one_or_none()
    if existing:
        return existing

    currency = Currency(symbol=symbol, description=description)
    db.add(currency)
    db.flush()
    return currency


def get_or_create_role(
    db: Session,
    *,
    code: str,
    name: str,
    description: str | None = None,
) -> Role:
    stmt = select(Role).where(Role.code == code)
    existing = db.execute(stmt).scalar_one_or_none()

    if existing:
        existing.name = name
        existing.description = description
        existing.is_active = True
        existing.date_deleted = None
        db.add(existing)
        db.flush()
        return existing

    role = Role(
        code=code,
        name=name,
        description=description,
        is_active=True,
    )
    db.add(role)
    db.flush()
    return role


def get_or_create_user(
    db: Session,
    *,
    first_name: str,
    last_name: str,
    other_names: str | None,
    email: str,
    phone_number: str | None,
    raw_password: str,
    is_verified: bool = True,
    is_superuser: bool = True,
) -> tuple[User, bool, str]:
    """
    Create or update a user.

    Returns:
        (user, used_fallback_password, final_password_used)
    """
    stmt = select(User).where(User.email == email)
    existing = db.execute(stmt).scalar_one_or_none()

    final_password, used_fallback = _normalize_password_for_bcrypt(raw_password)
    password_hash = get_password_hash(final_password)

    if existing:
        existing.first_name = first_name
        existing.last_name = last_name
        existing.other_names = other_names or None
        existing.phone_number = phone_number or None
        existing.password_hash = password_hash
        existing.is_verified = is_verified
        existing.is_superuser = is_superuser
        existing.is_active = True
        existing.date_deleted = None
        db.add(existing)
        db.flush()
        return existing, used_fallback, final_password

    user = User(
        first_name=first_name,
        last_name=last_name,
        other_names=other_names or None,
        email=email,
        phone_number=phone_number or None,
        password_hash=password_hash,
        is_verified=is_verified,
        is_superuser=is_superuser,
        is_active=True,
    )
    db.add(user)
    db.flush()
    return user, used_fallback, final_password


def ensure_user_roles(
    db: Session,
    *,
    user: User,
    roles: Iterable[Role],
) -> None:
    existing_stmt = select(UserRoleAssociation).where(UserRoleAssociation.user_id == user.id)
    existing_links = db.execute(existing_stmt).scalars().all()
    existing_role_ids = {link.role_id for link in existing_links}

    for role in roles:
        if role.id in existing_role_ids:
            continue

        link = UserRoleAssociation(user_id=user.id, role_id=role.id)
        db.add(link)

    db.flush()


def get_or_create_program(
    db: Session,
    *,
    code: str,
    name: str,
    description: str | None,
    base_currency_id: int | None = None,
) -> CooperativeProgram:
    stmt = select(CooperativeProgram).where(CooperativeProgram.code == code)
    existing = db.execute(stmt).scalar_one_or_none()

    if existing:
        existing.name = name
        existing.description = description
        if base_currency_id is not None:
            existing.base_currency_id = base_currency_id
        existing.is_active = True
        existing.date_deleted = None
        db.add(existing)
        db.flush()
        return existing

    program = CooperativeProgram(
        code=code,
        name=name,
        description=description,
        base_currency_id=base_currency_id,
        is_active=True,
    )
    db.add(program)
    db.flush()
    return program


def get_or_create_superuser_contributor(
    db: Session,
    *,
    user: User,
    program: CooperativeProgram,
    membership_no: str,
) -> CooperativeContributor:
    stmt = select(CooperativeContributor).where(CooperativeContributor.user_id == user.id)
    existing = db.execute(stmt).scalar_one_or_none()

    if existing:
        existing.program_id = program.id
        existing.member_type = CooperativeMemberType.EMPLOYEE
        existing.member_status = CooperativeMemberStatus.ACTIVE
        existing.membership_class = CooperativeMembershipClass.CONTRIBUTING_MEMBER
        existing.membership_no = membership_no
        existing.joined_on = existing.joined_on or datetime.date.today()
        existing.monthly_contribution_amount = DEFAULT_MONTHLY_CONTRIBUTION
        existing.is_active = True
        existing.date_deleted = None
        db.add(existing)
        db.flush()
        return existing

    contributor = CooperativeContributor(
        program_id=program.id,
        user_id=user.id,
        member_type=CooperativeMemberType.EMPLOYEE,
        member_status=CooperativeMemberStatus.ACTIVE,
        membership_class=CooperativeMembershipClass.CONTRIBUTING_MEMBER,
        membership_no=membership_no,
        joined_on=datetime.date.today(),
        monthly_contribution_amount=DEFAULT_MONTHLY_CONTRIBUTION,
        address="Port Harcourt, Nigeria",
        organization_staff_code="SUPERADMIN-001",
        contribution_balance_cached=Decimal("0"),
        wallet_balance_cached=Decimal("0"),
        outstanding_loan_balance_cached=Decimal("0"),
        is_active=True,
    )
    db.add(contributor)
    db.flush()
    return contributor


# ============================================================================
# SEED OPERATIONS
# ============================================================================

def seed_roles(db: Session) -> list[Role]:
    typer.echo("Seeding roles...")
    roles: list[Role] = []

    for item in ROLE_SEEDS:
        role = get_or_create_role(
            db,
            code=item["code"],
            name=item["name"],
            description=item.get("description"),
        )
        roles.append(role)

    db.commit()
    typer.echo(f"Seeded/updated {len(roles)} roles.")
    return roles


def seed_superuser(
    db: Session,
    *,
    assign_all_roles: bool = True,
    create_contributor_profile: bool = True,
) -> tuple[User, CooperativeProgram | None, CooperativeContributor | None]:
    typer.echo("Seeding super user...")

    ngn = get_or_create_currency(db, symbol="₦", description="Naira")

    user, used_fallback_password, final_password_used = get_or_create_user(
        db,
        first_name=SUPERUSER_FIRST_NAME,
        last_name=SUPERUSER_LAST_NAME,
        other_names=SUPERUSER_OTHER_NAMES or None,
        email=SUPERUSER_EMAIL,
        phone_number=SUPERUSER_PHONE,
        raw_password=SUPERUSER_PASSWORD,
        is_verified=True,
        is_superuser=True,
    )

    program: CooperativeProgram | None = None
    contributor: CooperativeContributor | None = None

    if assign_all_roles:
        stmt = select(Role)
        all_roles = db.execute(stmt).scalars().all()
        ensure_user_roles(db, user=user, roles=all_roles)

    if create_contributor_profile:
        program = get_or_create_program(
            db,
            code=DEFAULT_PROGRAM_CODE,
            name=DEFAULT_PROGRAM_NAME,
            description=DEFAULT_PROGRAM_DESCRIPTION,
            base_currency_id=ngn.id,
        )
        contributor = get_or_create_superuser_contributor(
            db,
            user=user,
            program=program,
            membership_no=DEFAULT_MEMBERSHIP_NO,
        )

    db.commit()

    typer.echo(f"Super user ready: {user.email}")
    typer.echo(f"Phone: {user.phone_number}")

    if used_fallback_password:
        typer.secho(
            (
                "Provided SEED_SUPERUSER_PASSWORD was empty or exceeded bcrypt's 72-byte limit. "
                f"Fallback password was used instead: {final_password_used}"
            ),
            fg=typer.colors.YELLOW,
        )
    else:
        typer.echo("Super user password sourced successfully from environment/default configuration.")

    return user, program, contributor


# ============================================================================
# CLI COMMANDS
# ============================================================================

@app.callback()
def main() -> None:
    """
    Seed initial application data for the Cooperative App.
    """
    return None


@app.command("run")
def run(
    roles_only: bool = typer.Option(
        False,
        "--roles-only",
        help="Seed only roles.",
    ),
    skip_contributor_profile: bool = typer.Option(
        False,
        "--skip-contributor-profile",
        help="Do not create a contributor profile for the super user.",
    ),
    skip_superuser: bool = typer.Option(
        False,
        "--skip-superuser",
        help="Do not seed the super user.",
    ),
) -> None:
    """
    Seed initial cooperative data.

    Examples
    --------
    python -m app.seed_data run
    python -m app.seed_data run --roles-only
    """
    db = SessionLocal()
    try:
        seed_roles(db)

        if not roles_only and not skip_superuser:
            seed_superuser(
                db,
                assign_all_roles=True,
                create_contributor_profile=not skip_contributor_profile,
            )

        typer.secho("Seeding completed successfully.", fg=typer.colors.GREEN)
    except Exception as exc:
        db.rollback()
        typer.secho(f"Seeding failed: {exc}", fg=typer.colors.RED, err=True)
        raise
    finally:
        db.close()


if __name__ == "__main__":
    app()