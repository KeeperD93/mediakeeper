"""Shared setup for the migration tests: a database built from the current models
and stamped at the revision before the one under test."""
import asyncio
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from sqlalchemy.ext.asyncio import create_async_engine

from services.portal.help_known_texts import KNOWN_TEXTS
from services.portal.help_sanitize import fingerprint, sanitize_html
from tests._empty_schema import empty_schema
from tests._postgres_database import POSTGRES

BACKEND_ROOT = Path(__file__).resolve().parents[1]


def _config() -> Config:
    cfg = Config(str(BACKEND_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    return cfg


@contextmanager
def alembic_db_at(previous: str, tmp_dir: Path, monkeypatch) -> Iterator[tuple[Config, sa.Engine]]:
    """Yield the Alembic config and engine of a fresh SQLite file stamped at ``previous``."""
    db_path = tmp_dir / "alembic.sqlite"
    db_path.write_bytes(empty_schema())
    sync_url = f"sqlite:///{db_path.as_posix()}"
    engine = sa.create_engine(sync_url, future=True)
    monkeypatch.setenv("DATABASE_URL", sync_url)
    cfg = _config()
    command.stamp(cfg, previous)
    try:
        yield cfg, engine
    finally:
        engine.dispose()


def postgres_db_at(previous: str) -> tuple[Config, Callable]:
    """The same on the PostgreSQL database of the test, for a test marked ``needs_postgres``.

    Returns the Alembic config, and what runs a function on a connection, in a transaction:
    the server has no synchronous driver to give an engine for."""
    async def _run(step):
        engine = create_async_engine(POSTGRES.url)
        POSTGRES.watch(engine)
        try:
            async with engine.begin() as conn:
                return await conn.run_sync(step)
        finally:
            await engine.dispose()

    cfg = _config()
    command.stamp(cfg, previous)
    return cfg, lambda step: asyncio.run(_run(step))


def is_a_known_starter_text(slug: str, lang: str, title: str, body: str) -> bool:
    """Whether the start of the server knows this text of the help, and so brings it up to date: what a
    migration once wrote is not what the article says today."""
    return fingerprint(title, sanitize_html(body)) in KNOWN_TEXTS[slug][lang]
