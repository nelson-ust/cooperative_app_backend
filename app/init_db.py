

"""
Initialize the database with Typer.

Usage:
    python -m app.init_db run
    python -m app.init_db run --mode drop
    python -m app.init_db run --mode truncate
    python -m app.init_db run --mode create

Examples:
    python -m app.init_db run
    python -m app.init_db run --mode drop
    python -m app.init_db run --mode truncate
    python -m app.init_db run --mode create
"""

from enum import Enum

import typer

from app.db.database import reset_database

# Ensure all model classes are imported so Base.metadata is populated
import app.models.all_models  

app = typer.Typer(
    help="Database initialization and reset utilities for the Cooperative app."
)


class InitMode(str, Enum):
    drop = "drop"
    truncate = "truncate"
    create = "create"


DEFAULT_MODE = InitMode.drop


@app.command()
def run(
    mode: InitMode = typer.Option(
        DEFAULT_MODE,
        "--mode",
        "-m",
        help="Database init mode: drop, truncate, or create.",
        case_sensitive=False,
    )
) -> None:
    """
    Initialize the database in the selected mode.
    """
    typer.echo(f"[INIT] Starting database initialization in mode='{mode.value}' ...")

    try:
        reset_database(mode=mode.value)
    except Exception as exc:
        typer.secho(f"[INIT] Failed: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1)

    typer.secho(
        "[INIT] Database initialization completed successfully.",
        fg=typer.colors.GREEN,
    )


@app.command()
def drop() -> None:
    """
    Drop and recreate all tables.
    """
    run(mode=InitMode.drop)


@app.command()
def truncate() -> None:
    """
    Truncate all tables but keep schema structure.
    """
    run(mode=InitMode.truncate)


@app.command()
def create() -> None:
    """
    Create missing tables only.
    """
    run(mode=InitMode.create)


if __name__ == "__main__":
    app()