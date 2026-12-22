"""Shared setup for the migration tests: a SQLite file built from the current
models and stamped at the revision before the one under test."""
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import sqlalchemy as sa
from alembic import command
from alembic.config import Config

from tests._empty_schema import empty_schema

BACKEND_ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def alembic_db_at(previous: str, tmp_dir: Path, monkeypatch) -> Iterator[tuple[Config, sa.Engine]]:
    """Yield the Alembic config and engine of a fresh database stamped at ``previous``."""
    db_path = tmp_dir / "alembic.sqlite"
    db_path.write_bytes(empty_schema())
    sync_url = f"sqlite:///{db_path.as_posix()}"
    engine = sa.create_engine(sync_url, future=True)
    monkeypatch.setenv("DATABASE_URL", sync_url)
    cfg = Config(str(BACKEND_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    command.stamp(cfg, previous)
    try:
        yield cfg, engine
    finally:
        engine.dispose()
