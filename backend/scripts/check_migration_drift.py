"""Fail the build when the SQLAlchemy models drift from the Alembic migrations.

A fresh production install builds its schema from the migrations, never from
``create_all``. A model column added without a matching migration therefore
ships green in the SQLite unit suite yet breaks a real PostgreSQL boot (the
rc.1 ``selected_title`` class of bug). This replays the whole migration chain
against a real PostgreSQL (``DATABASE_URL``) and compares the result against the
models, exiting non-zero on any table/column the migrations do not produce.

Given a revision, the last one of the published version, it fills the database once
there: an update meets rows, which an empty chain says nothing about. Whatever stops a
migration, loses one of these rows or changes a value of theirs that ``ON_PURPOSE`` does
not name fails the build too.

Run by the CI ``migration-drift`` job, which provides a throwaway PostgreSQL
service. It is deliberately NOT a pytest test: the suite builds its tables from
the models, on PostgreSQL as on SQLite, which cannot replay the pre-040 chain
anyway.
"""
import asyncio
import os
import secrets
import sys
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))
os.chdir(BACKEND_ROOT)
# Asked for by core/security, which the models import: it signs nothing here.
os.environ.setdefault("JWT_SECRET_KEY", secrets.token_hex(32))

from alembic import command  # noqa: E402
from alembic.autogenerate import compare_metadata  # noqa: E402
from alembic.config import Config  # noqa: E402
from alembic.migration import MigrationContext  # noqa: E402
from sqlalchemy import Connection  # noqa: E402
from sqlalchemy.ext.asyncio import create_async_engine  # noqa: E402

# compare_metadata also reports index / constraint / nullable nuances that are
# NOT real drift: an index for ``index=True`` on a primary key, model-named vs
# migration-named indexes, a ``unique=True`` rendered as a unique index vs a
# unique constraint, and nullable-with-server-default timestamps. Only an
# added/removed table or column means a migration is genuinely missing.
_DRIFT_OPS = {"add_table", "remove_table", "add_column", "remove_column"}


async def _on_database(async_url: str, step: Callable[[Connection], Any]) -> Any:
    engine = create_async_engine(async_url)
    try:
        async with engine.begin() as conn:
            return await conn.run_sync(step)
    finally:
        await engine.dispose()


def _upgrade_filled(cfg: Config, async_url: str, published: str) -> list[str]:
    """Upgrade a database filled at the ``published`` revision, and return what it lost."""
    # Imported here: the tests are not in the image, unlike this folder. The models fill
    # "Base.metadata" once env.py loads them, for the first migration.
    from models.base import Base
    from tests._filled_database import fill, fill_what_rests, losses, snapshot

    everything = partial(snapshot, every_column=True)
    command.upgrade(cfg, published)
    asyncio.run(_on_database(async_url, fill))
    asyncio.run(_on_database(async_url, partial(fill_what_rests, models=Base.metadata)))
    before = asyncio.run(_on_database(async_url, everything))
    command.upgrade(cfg, "head")
    # No server ran: whatever changed is the work of a migration.
    return losses(before, asyncio.run(_on_database(async_url, everything)), free={"alembic_version"})


def main(published: str | None = None) -> int:
    url = os.getenv("DATABASE_URL", "")
    if not url.startswith("postgresql"):
        print(f"[drift] needs a PostgreSQL DATABASE_URL, got {url or '(unset)'!r}", file=sys.stderr)
        return 2

    cfg = Config(str(BACKEND_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    async_url = url if "+asyncpg" in url else url.replace("postgresql://", "postgresql+asyncpg://", 1)
    # Replays the full chain; env.py loads every model.
    if published:
        if lost := _upgrade_filled(cfg, async_url, published):
            print(f"[drift] FAIL - the update from {published} does not keep:", *lost, sep="\n    ")
            return 1
        print(f"[drift] OK - a database filled at {published} keeps its rows and their values.")
    else:
        command.upgrade(cfg, "head")

    from models.base import Base  # after upgrade so Base.metadata is fully populated

    diff = asyncio.run(_on_database(async_url, lambda c: compare_metadata(MigrationContext.configure(c), Base.metadata)))
    drift = [d for d in diff if isinstance(d, tuple) and d[0] in _DRIFT_OPS]

    print(f"[drift] compare_metadata: {len(diff)} diffs, {len(drift)} structural (add/remove table/column)")
    if drift:
        print("[drift] FAIL - a model table/column has no migration (or vice-versa):")
        for d in drift:
            print(f"    {d}")
        return 1
    print("[drift] OK - models and migrations agree.")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
