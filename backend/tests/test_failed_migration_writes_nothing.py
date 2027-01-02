"""An update whose migration fails leaves the database as it was, version included: the guides send
back to the previous image, without restoring a backup."""
import asyncio

import asyncpg
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import make_url
from sqlalchemy.exc import ProgrammingError

from tests._migration_helpers import BACKEND_ROOT
from tests._postgres_database import POSTGRES, SERVER_URL, needs_postgres

pytestmark = needs_postgres

BEFORE = "005_scheduler_tasks"
# Made by the migration 009, once 007 and 008 have made theirs.
IN_THE_WAY = "media_requests"


def _ask(question: str, database: str | None = None) -> list:
    async def ask() -> list:
        url = make_url(SERVER_URL).set(drivername="postgresql")
        url = url.set(database=database) if database else url
        connection = await asyncpg.connect(url.render_as_string(hide_password=False))
        try:
            return [row[0] for row in await connection.fetch(question)]
        finally:
            await connection.close()

    return asyncio.run(asyncio.wait_for(ask(), 60))


@pytest.fixture
def database(monkeypatch):
    name = f"{make_url(POSTGRES.url).database}_update"
    _ask(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")
    _ask(f"CREATE DATABASE {name} TEMPLATE template0 ENCODING 'UTF8' LOCALE 'C'")
    url = make_url(SERVER_URL).set(drivername="postgresql", database=name)
    monkeypatch.setenv("DATABASE_URL", url.render_as_string(hide_password=False))
    yield name
    _ask(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")


def test_the_database_is_as_it_was(database):
    config = Config(BACKEND_ROOT / "alembic.ini")
    config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    command.upgrade(config, BEFORE)
    _ask(f"CREATE TABLE {IN_THE_WAY} (id int)", database)
    tables = "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY 1"
    before = _ask(tables, database)

    with pytest.raises(ProgrammingError, match=f'"{IN_THE_WAY}" already exists'):
        command.upgrade(config, "head")

    assert _ask("SELECT version_num FROM alembic_version", database) == [BEFORE]
    assert _ask(tables, database) == before
