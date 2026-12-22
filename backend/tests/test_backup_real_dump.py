"""The database part of a backup: written by the real pg_dump, put back by the real psql.

Every other test fakes pg_dump. This one needs both tools and a PostgreSQL server.
"""
import asyncio
import os

from sqlalchemy import select

from core.database import DATABASE_URL
from models.user import User
from services.backup.pg_dump import dump_database, parse_pg_dsn
from tests._postgres_database import needs_postgres
from tests._real_tools import needs_tools

pytestmark = [needs_postgres, needs_tools("pg_dump", "psql")]


async def _replay(sql: bytes) -> None:
    dsn = parse_pg_dsn(DATABASE_URL)
    psql = await asyncio.create_subprocess_exec(
        "psql", "-q", "-h", dsn["host"], "-p", dsn["port"], "-U", dsn["user"], "-d", dsn["dbname"],
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.DEVNULL,
        env={**os.environ, "PGPASSWORD": dsn["password"]},
    )
    async with asyncio.timeout(60):
        await psql.communicate(sql)


async def test_a_deleted_account_comes_back_with_the_dump(db_session, admin_user):
    dump = await dump_database()
    await db_session.delete(admin_user)
    await db_session.commit()

    await _replay(dump)

    await db_session.bind.dispose()  # its connections remember the tables the dump replaced
    assert await db_session.scalar(select(User.username)) == "admin"
