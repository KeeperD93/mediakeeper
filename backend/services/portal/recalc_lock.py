"""A recalculation of everybody's trophies and XP works alone on what it rewrites.

One program follows the plays, another serves the administration (``entrypoint.sh``): the lock is one
of the database. Whatever gives or takes a trophy, or the plays it rests on, holds it shared, side by
side; a recalculation holds it alone. A check does not wait for it: it is skipped, as the next one reads
everything again.

Each program holds it by a single connection of its own, out of the pool: what works under it commits as
it goes, which would let go of a lock of the transaction. The database drops it with a program that dies.
"""
import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession

from constants.db_locks import LOCK_RECALCULATION
from constants.full_recalc import RECALCULATION_WAITED
from core.database import engine_apart
from core.errors import CodedError

logger = logging.getLogger("mediakeeper.portal.recalc_lock")

# One of the tools of the debug page that rewrite many players at a time, whichever it is. One web process
# serves the admin, so a lock of that process suffices; a second apply waits for nothing, it is refused.
RECALC_LOCK = asyncio.Lock()

# How long a recalculation waits for what had begun before it.
PATIENCE_SECONDS = 60
_LOCK_NOT_AVAILABLE = "55P03"
_KIND = {"kind": LOCK_RECALCULATION}
_TRY_SHARED = text("SELECT pg_try_advisory_lock_shared(:kind, 0)")
_TAKE_ALONE = text("SELECT pg_advisory_lock(:kind, 0)")
_LET_GO = text("SELECT pg_advisory_unlock_all()")
_SOMEBODY_WAITS = text("""
    SELECT EXISTS (
        SELECT FROM pg_locks JOIN pg_database ON pg_database.oid = pg_locks.database
        WHERE datname = current_database() AND locktype = 'advisory' AND classid = :kind AND objid = 0 AND NOT granted
    )
""")


class RecalculationRefused(CodedError):
    """Something it cannot run beside was not over in time: nothing was begun."""


async def _give_back(connection: AsyncConnection) -> None:
    """At once: the end of a connection reaches the database a little later than this program."""
    try:
        await connection.execute(_LET_GO)
    except (SQLAlchemyError, OSError):
        logger.warning("[RECALC_LOCK] the connection holding the lock was lost", exc_info=True)
    finally:
        await connection.close()


class _Shared:
    """The share of this program, held as long as anything here relies on it."""

    def __init__(self) -> None:
        self.users = 0
        # A connection answers one question at a time.
        self._turn = asyncio.Lock()
        self._connection: AsyncConnection | None = None
        self._is_held = False

    async def obtain(self) -> bool:
        async with self._turn:
            if self._connection is not None:
                try:
                    return await self._ask(self._connection)
                except (SQLAlchemyError, OSError):
                    # Lost, and the share of everybody here with it: another takes it again, for them as well.
                    await self._drop()
            self._connection = await engine_apart.connect()
            return await self._ask(self._connection)

    async def _ask(self, connection: AsyncConnection) -> bool:
        if self._is_held:
            # The share is there already, but those who keep coming must not hold a recalculation back.
            return not await connection.scalar(_SOMEBODY_WAITS, _KIND)
        self._is_held = await connection.scalar(_TRY_SHARED, _KIND)
        return self._is_held

    async def _drop(self) -> None:
        connection, self._connection, self._is_held = self._connection, None, False
        if connection is not None:
            await _give_back(connection)

    async def give_back(self) -> None:
        async with self._turn:
            await self._drop()


class _OnePlace:
    """The same on the SQLite of the tests, that a single program opens."""

    def __init__(self) -> None:
        self.users = 0
        self.is_alone = False


_shared: _Shared | None = None
_in_memory = _OnePlace()


def _is_postgres(db: AsyncSession) -> bool:
    return db.get_bind().dialect.name == "postgresql"


@asynccontextmanager
async def outside_recalculation(db: AsyncSession) -> AsyncIterator[bool]:
    """Whether everything is not being recalculated, nor about to be. When it is not, no recalculation
    begins before the end of the block."""
    global _shared
    if not _is_postgres(db):
        _in_memory.users += 1
        try:
            yield not _in_memory.is_alone
        finally:
            _in_memory.users -= 1
        return
    share = _shared = _shared or _Shared()
    share.users += 1
    try:
        # Cut in the middle of its question, a connection is lost, and the lock of all the others with it.
        yield await asyncio.shield(share.obtain())
    finally:
        share.users -= 1
        if not share.users:
            _shared = None
            await share.give_back()


@asynccontextmanager
async def recalculation(db: AsyncSession, patience: float = PATIENCE_SECONDS) -> AsyncIterator[AsyncSession]:
    """Alone, once what had begun is over: ``RecalculationRefused`` when it lasts more than ``patience``.

    Yields the session to write with: it goes by the very connection that holds the lock. Should that one be lost on
    the way, and somebody else be let in, what it was writing is lost with it."""
    if not _is_postgres(db):
        if _in_memory.users or _in_memory.is_alone:
            raise RecalculationRefused(RECALCULATION_WAITED)
        _in_memory.is_alone = True
        try:
            yield db
        finally:
            _in_memory.is_alone = False
        return
    connection = await engine_apart.connect()
    try:
        await connection.execute(text(f"SET lock_timeout = {int(patience * 1000)}"))
        try:
            await connection.execute(_TAKE_ALONE, _KIND)
        except DBAPIError as exc:
            if getattr(exc.orig, "sqlstate", None) != _LOCK_NOT_AVAILABLE:
                raise
            raise RecalculationRefused(RECALCULATION_WAITED) from exc
        await connection.commit()  # of nothing, as each question is answered for good so far: a transaction at last
        await connection.execution_options(isolation_level="READ COMMITTED")
        async with AsyncSession(connection, expire_on_commit=False) as alone:
            yield alone
    finally:
        await _give_back(connection)
