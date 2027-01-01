"""The lock of a recalculation between two real programs: the one that follows the plays, and this one."""
import asyncio

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from models.portal.achievement import UserAchievement
from services.portal import recalc_lock
from services.portal.recalc_lock import (
    RecalculationRefused,
    outside_recalculation,
    recalculation,
)
from tests._other_program import other_program
from tests._postgres_database import needs_postgres, somebody_waits
from tests.test_recalculation_lock import alice_watched_a_film

pytestmark = needs_postgres

# Starting a program takes a few seconds, more on a busy machine.
IN_TIME = 100

# Those of this database: other suites run beside this one on the same server, each in its own.
_LOCKS_HERE = """
    pg_locks JOIN pg_database ON pg_database.oid = pg_locks.database
    WHERE datname = current_database() AND locktype = 'advisory'
"""


async def _held(db) -> int:
    """The connections that hold the lock, or wait for it."""
    return await db.scalar(text(f"SELECT count(*) FROM {_LOCKS_HERE}"))


async def _is_free(db) -> bool:
    async with outside_recalculation(db) as is_free:
        return is_free


async def test_a_recalculation_waits_for_the_other_program_then_keeps_it_out(db_session):
    alice = await alice_watched_a_film(db_session)
    begun, ended = asyncio.Event(), asyncio.Event()

    async def recalculate() -> None:
        async with recalculation(db_session):
            begun.set()
            await ended.wait()

    async with asyncio.timeout(IN_TIME):
        async with other_program("stays") as follows_the_plays, asyncio.TaskGroup() as tasks:
            assert await follows_the_plays.says() == "inside"
            tasks.create_task(recalculate())
            await somebody_waits(db_session.bind)
            assert not begun.is_set()
            # Those who come now are kept out already, or it could wait for ever.
            assert not await _is_free(db_session)
            await follows_the_plays.goes_on()
            await begun.wait()

            async with other_program(str(alice)) as checks:
                assert await checks.says() == "nothing"
            assert not (await db_session.scalars(select(UserAchievement.id))).all()
            ended.set()

        async with other_program(str(alice)) as checks:
            assert "secret_first_play" in await checks.says()


async def test_a_program_that_dies_lets_go_of_the_lock(db_session):
    async with asyncio.timeout(IN_TIME), other_program("stays") as dies:
        assert await dies.says() == "inside"
        with pytest.raises(RecalculationRefused):
            async with recalculation(db_session, patience=0.2):
                pytest.fail("it has begun")
        dies.process.kill()
        async with recalculation(db_session):
            assert not await _is_free(db_session)


async def test_a_program_takes_one_connection_however_many_need_it_and_none_after(db_session):
    everybody, all_in = asyncio.Event(), asyncio.Barrier(11)

    async def one() -> bool:
        async with AsyncSession(db_session.bind) as db, outside_recalculation(db) as is_free:
            await all_in.wait()
            await everybody.wait()
            return is_free

    async with asyncio.timeout(IN_TIME):
        async with asyncio.TaskGroup() as tasks:
            some = [tasks.create_task(one()) for _ in range(10)]
            await all_in.wait()
            assert await _held(db_session) == 1
            everybody.set()
        assert all(task.result() for task in some)
        assert await _held(db_session) == 0
        assert recalc_lock._shared is None


async def test_those_who_keep_coming_do_not_hold_a_recalculation_back(db_session):
    begun = asyncio.Event()

    async def recalculate() -> None:
        async with recalculation(db_session):
            begun.set()

    async with asyncio.timeout(IN_TIME), asyncio.TaskGroup() as tasks:
        async with outside_recalculation(db_session) as first:
            assert first and await _is_free(db_session)
            tasks.create_task(recalculate())
            await somebody_waits(db_session.bind)
            assert not await _is_free(db_session)
        await begun.wait()


async def test_somebody_cut_while_asking_leaves_the_others_their_share(db_session, monkeypatch):
    """A shutdown, a timeout: the question of one is cut, and one connection holds the lock for all."""
    asked, real = asyncio.Event(), recalc_lock._SOMEBODY_WAITS

    async with asyncio.timeout(IN_TIME), outside_recalculation(db_session):
        # Long enough to be cut in the middle.
        monkeypatch.setattr(recalc_lock, "_SOMEBODY_WAITS", text("SELECT pg_sleep(0.5)::text IS NULL OR :kind = 0"))

        async def asks() -> None:
            asked.set()
            await _is_free(db_session)

        cut = asyncio.create_task(asks())
        await asked.wait()
        await asyncio.sleep(0.1)
        cut.cancel()
        with pytest.raises(asyncio.CancelledError):
            await cut
        monkeypatch.setattr(recalc_lock, "_SOMEBODY_WAITS", real)
        assert await _is_free(db_session)
        with pytest.raises(RecalculationRefused):
            async with recalculation(db_session, patience=0.2):
                pytest.fail("it has begun")
    assert await _held(db_session) == 0


async def _cut(db) -> None:
    """The connection that holds the lock is lost."""
    await db.execute(text(f"SELECT pg_terminate_backend(pid) FROM {_LOCKS_HERE}"))
    await db.commit()


async def test_a_lost_connection_is_replaced_at_once_for_everybody_here(db_session):
    """Somebody imports for minutes: every check of that time would fail, and nothing would keep a recalculation out."""
    async with asyncio.timeout(IN_TIME):
        async with outside_recalculation(db_session):
            await _cut(db_session)
            async with AsyncSession(db_session.bind) as other:
                assert await _is_free(other) and await _is_free(other)
            with pytest.raises(RecalculationRefused):
                async with recalculation(db_session, patience=0.2):
                    pytest.fail("it has begun")
        assert await _held(db_session) == 0


async def test_a_lost_connection_does_not_let_anybody_in_beside_a_recalculation(db_session):
    """It took its turn as soon as the share was gone."""
    async with asyncio.timeout(IN_TIME), outside_recalculation(db_session):
        await _cut(db_session)
        async with AsyncSession(db_session.bind) as other, recalculation(other):
            assert not await _is_free(db_session) and not await _is_free(db_session)
        assert await _is_free(db_session)


async def test_a_lost_connection_is_replaced_once_nobody_needs_it(db_session):
    async with asyncio.timeout(IN_TIME):
        async with outside_recalculation(db_session):
            await _cut(db_session)
        assert await _is_free(db_session)
        assert await _held(db_session) == 0
