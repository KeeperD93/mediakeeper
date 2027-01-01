"""The suite on PostgreSQL, the database of production, instead of in-memory SQLite.

``MK_TEST_POSTGRES_URL=postgresql://user:password@localhost:5432/postgres pytest`` asks for
it, as a CI job does. Name a server made for this: its ``mk_tests_*`` databases are dropped.
"""
import asyncio
import os

import asyncpg
import pytest
from sqlalchemy import MetaData, event, make_url, text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

SERVER_URL = os.getenv("MK_TEST_POSTGRES_URL", "")

needs_postgres = pytest.mark.skipif(not SERVER_URL, reason="MK_TEST_POSTGRES_URL names no PostgreSQL server")


async def somebody_waits(engine: AsyncEngine) -> None:
    """Until a session of this database waits for a lock another one holds."""
    waiting = text(
        "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() AND wait_event_type = 'Lock'"
    )
    blocked = 0
    while not blocked:
        await asyncio.sleep(0.01)
        # A new transaction each time: this view does not move within one.
        async with engine.connect() as connection:
            blocked = await connection.scalar(waiting)


class PostgresDatabase:
    """A database for this test process, copied before a test from a model that holds the tables."""

    def __init__(self, server_url: str) -> None:
        self._server = make_url(server_url)
        self._name = f"mk_tests_{os.getenv('PYTEST_XDIST_WORKER', 'main')}"
        self._model = f"{self._name}_model"
        self._has_model = False
        self._is_fresh = False
        self.url = self._url_of(self._name)

    def _url_of(self, database: str) -> str:
        url = self._server.set(drivername="postgresql+asyncpg", database=database)
        return url.render_as_string(hide_password=False)

    def watch(self, engine: AsyncEngine) -> None:
        """A database no session ever opened needs no new copy: many tests use none."""
        @event.listens_for(engine.sync_engine, "connect")
        def _opened(*_) -> None:
            self._is_fresh = False

    async def make_fresh(self, metadata: MetaData) -> None:
        if self._is_fresh:
            return
        server = await asyncpg.connect(
            self._server.set(drivername="postgresql").render_as_string(hide_password=False),
        )
        try:
            if not self._has_model:
                await self._make_model(server, metadata)
            await server.execute(f"DROP DATABASE IF EXISTS {self._name} WITH (FORCE)")
            await server.execute(f"CREATE DATABASE {self._name} TEMPLATE {self._model}")
            # A test that waits for a row it holds itself fails, instead of hanging the run.
            await server.execute(f"ALTER DATABASE {self._name} SET lock_timeout = '10s'")
        finally:
            await server.close()
        self._is_fresh = True

    async def _make_model(self, server: asyncpg.Connection, metadata: MetaData) -> None:
        await server.execute(f"DROP DATABASE IF EXISTS {self._model} WITH (FORCE)")
        # The encoding and locale entrypoint.sh gives production: lower() then only knows A to Z.
        await server.execute(f"CREATE DATABASE {self._model} TEMPLATE template0 ENCODING 'UTF8' LOCALE 'C'")
        engine = create_async_engine(self._url_of(self._model))
        async with engine.begin() as conn:
            await conn.run_sync(metadata.create_all)
        await engine.dispose()  # a database someone is connected to cannot be copied
        self._has_model = True


POSTGRES = PostgresDatabase(SERVER_URL) if SERVER_URL else None
