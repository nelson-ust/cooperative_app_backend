import os
from typing import Generator
from urllib.parse import urlparse

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


# =============================================================================
# DATABASE URL
# =============================================================================
#
# Priority:
# 1. POSTGRES_DATABASE_URL
# 2. DATABASE_URL
# 3. LOCAL_POSTGRES_URL
# 4. local fallback
#
# Examples:
# - postgresql+psycopg2://postgres:password@localhost/cooperative_db
# - postgresql://user:password@host:5432/dbname
#


def _get_database_url() -> str:
    database_url = (
        os.getenv("POSTGRES_DATABASE_URL")
        or os.getenv("DATABASE_URL")
        or os.getenv("LOCAL_POSTGRES_URL")
        or "postgresql+psycopg2://postgres:Admin123@localhost/cooperative_db"
    )

    # Normalize Render / plain postgres URLs if needed
    if database_url.startswith("postgres://"):
        database_url = database_url.replace("postgres://", "postgresql://", 1)

    return database_url


DATABASE_URL = _get_database_url()


# =============================================================================
# SAFETY FLAG
# =============================================================================
#
# If True, destructive operations like reset/drop are allowed ONLY on localhost.
# Recommended: keep True in development unless you intentionally want otherwise.
#
REQUIRE_LOCAL_HOST = os.getenv("REQUIRE_LOCAL_HOST", "true").lower() == "true"


# =============================================================================
# ENGINE OPTIONS
# =============================================================================
ENGINE_OPTIONS = {
    "echo": os.getenv("DB_ECHO", "false").lower() == "true",
    "pool_size": int(os.getenv("DB_POOL_SIZE", 20)),
    "max_overflow": int(os.getenv("DB_MAX_OVERFLOW", 10)),
    "pool_timeout": int(os.getenv("DB_POOL_TIMEOUT", 30)),
    "pool_recycle": int(os.getenv("DB_POOL_RECYCLE", 1800)),
    "pool_pre_ping": True,
    "future": True,
}


# SQLite compatibility safeguard if ever used locally
if DATABASE_URL.startswith("sqlite"):
    ENGINE_OPTIONS.pop("pool_size", None)
    ENGINE_OPTIONS.pop("max_overflow", None)
    ENGINE_OPTIONS.pop("pool_timeout", None)
    ENGINE_OPTIONS.pop("pool_recycle", None)


engine: Engine = create_engine(DATABASE_URL, **ENGINE_OPTIONS)

SessionLocal = sessionmaker(
    bind=engine,
    autocommit=False,
    autoflush=False,
    future=True,
)


# =============================================================================
# DECLARATIVE BASE
# =============================================================================
#
# IMPORTANT:
# Your models in app/models/all_models.py should import Base from here:
#
#     from app.db.database import Base
#
# so that Base.metadata.create_all(...) works correctly.
#


class Base(DeclarativeBase):
    pass


# =============================================================================
# SAFETY CHECKS
# =============================================================================


def _assert_local_host() -> None:
    """
    Prevent destructive DB operations on non-local databases unless explicitly allowed.
    """
    if not REQUIRE_LOCAL_HOST:
        return

    parsed = urlparse(str(engine.url))
    host = parsed.hostname or ""

    if host not in ("localhost", "127.0.0.1"):
        raise RuntimeError(
            f"[ABORT] Destructive operation blocked. Host '{host}' is not local.\n"
            "Set REQUIRE_LOCAL_HOST=false only if you intentionally want to allow this."
        )


# =============================================================================
# FASTAPI DB DEPENDENCY
# =============================================================================


def get_db() -> Generator[Session, None, None]:
    """
    FastAPI dependency that provides a SQLAlchemy session.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# =============================================================================
# HEALTH CHECK / CONNECTION CHECK
# =============================================================================


def check_database_connection() -> bool:
    """
    Returns True if the database is reachable, otherwise raises an exception.
    """
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    return True


# =============================================================================
# TABLE / SCHEMA HELPERS
# =============================================================================


def create_all_tables() -> None:
    """
    Create all tables registered under Base.metadata.
    """
    print("[DB] Creating tables ...")
    Base.metadata.create_all(bind=engine)
    print("[DB] Tables created.")


def drop_all_tables() -> None:
    """
    Drop and recreate the public schema (PostgreSQL) to remove all tables,
    constraints, indexes, views, etc.

    Protected by _assert_local_host().
    """
    _assert_local_host()

    print("[DB] Dropping all tables (via DROP SCHEMA public CASCADE) ...")

    with engine.connect() as conn:
        conn = conn.execution_options(isolation_level="AUTOCOMMIT")
        conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))

    print("[DB] All tables dropped.")


def truncate_all_tables() -> None:
    """
    Truncate all tables in the public schema and restart identities.
    Useful when you want to preserve schema but clear data.

    Protected by _assert_local_host().
    """
    _assert_local_host()

    print("[DB] Truncating all tables ...")

    with engine.connect() as conn:
        conn = conn.execution_options(isolation_level="AUTOCOMMIT")

        table_names = conn.execute(
            text(
                """
                SELECT tablename
                FROM pg_tables
                WHERE schemaname = 'public'
                """
            )
        ).scalars().all()

        if table_names:
            quoted_tables = ", ".join(f'"public"."{table}"' for table in table_names)
            conn.execute(
                text(
                    f"TRUNCATE TABLE {quoted_tables} RESTART IDENTITY CASCADE"
                )
            )

    print("[DB] All tables truncated.")


def reset_database(mode: str = "drop") -> None:
    """
    Reset database in one of the supported modes.

    Supported modes:
    - drop: drop schema and recreate all tables
    - create: create tables only
    - truncate: clear data but keep schema, then recreate metadata if needed
    """
    mode = mode.lower().strip()

    if mode == "drop":
        drop_all_tables()
        create_all_tables()
    elif mode == "create":
        create_all_tables()
    elif mode == "truncate":
        truncate_all_tables()
    else:
        raise ValueError("Invalid mode. Use 'drop', 'create', or 'truncate'.")

    print(f"[DB] reset_database completed (mode='{mode}').")


# =============================================================================
# OPTIONAL SESSION HELPERS
# =============================================================================


def get_session() -> Session:
    """
    Returns a plain SQLAlchemy session for scripts or background jobs.
    Caller is responsible for closing it.
    """
    return SessionLocal()


def run_sql(sql: str) -> None:
    """
    Execute raw SQL text directly.
    Intended for admin/debug scripts.
    """
    with engine.connect() as conn:
        conn = conn.execution_options(isolation_level="AUTOCOMMIT")
        conn.execute(text(sql))


# =============================================================================
# DEBUG ENTRY
# =============================================================================

if __name__ == "__main__":
    print(f"[DB] DATABASE_URL = {DATABASE_URL}")
    check_database_connection()
    print("[DB] Connection successful.")