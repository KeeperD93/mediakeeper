"""The plan worked out beside the server, on a real database: SQLite in memory is of one connection."""
import asyncio
import os
import sys
import threading
import time
from datetime import UTC, datetime

import pytest
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from core.database import engine_apart
from services.portal import full_recalc
from services.portal.achievements import seed_achievements
from services.portal.full_recalc import plan_all, plan_apart
from tests._full_recalc_helpers import hold, there_since, updated
from tests._other_program import BACKEND
from tests._portal_profile_helpers import make_portal_user
from tests._postgres_database import needs_postgres

pytestmark = needs_postgres
NOW = datetime(2026, 6, 15, 12, tzinfo=UTC)


async def _alice(db) -> int:
    await seed_achievements(db)
    alice = (await make_portal_user(db, username="alice"))[0].id
    await updated(db)
    await there_since(db)
    await hold(db, alice, "movie_buff_1")
    return alice


async def test_it_finds_what_it_would_have_found_here(db_session):
    alice, told = await _alice(db_session), []

    async with asyncio.timeout(60):
        apart = await plan_apart(NOW, progress=lambda done, total: told.append((done, total)))
        kept = await plan_apart(NOW, keep=[(alice, "movie_buff_1")])

    assert apart == await plan_all(db_session, NOW)
    assert [one.achievement_id for one in apart.players[0].taken] == ["movie_buff_1"]
    assert told == [(1, 1)] and kept.players[0].taken == ()


async def test_the_server_goes_on_meanwhile(db_session, monkeypatch):
    """A calculation that never gives its turn back: here it would stop everything."""
    await _alice(db_session)
    real, where = full_recalc._plan.plan_player, []

    async def long(db, ctx, user_id):
        where.append(threading.current_thread())
        time.sleep(0.5)  # noqa: ASYNC251 -- on purpose
        return await real(db, ctx, user_id)

    monkeypatch.setattr(full_recalc._plan, "plan_player", long)
    longest, last = 0.0, time.perf_counter()

    async with asyncio.timeout(60):
        plan = asyncio.create_task(plan_apart(NOW))
        while not plan.done():
            await asyncio.sleep(0.005)
            longest, last = max(longest, time.perf_counter() - last), time.perf_counter()

    assert where and threading.main_thread() not in where
    assert longest < 0.4


async def test_a_database_lost_on_the_way_makes_no_plan(db_session, monkeypatch):
    """Everybody after that would be of those nothing is to be written for, and never looked at again."""
    await _alice(db_session)
    for name in ("bob", "carol"):
        await make_portal_user(db_session, username=name)
    await there_since(db_session)
    real, asked = full_recalc._plan.plan_player, []

    async def cut_at_the_second(db, ctx, user_id):
        asked.append(user_id)
        if len(asked) == 2:
            theirs = await db.scalar(text("SELECT pg_backend_pid()"))
            async with engine_apart.connect() as other:  # a connection of this thread: those of the test have a loop of their own
                await other.execute(text("SELECT pg_terminate_backend(:pid)"), {"pid": theirs})
        return await real(db, ctx, user_id)

    monkeypatch.setattr(full_recalc._plan, "plan_player", cut_at_the_second)
    async with asyncio.timeout(60):
        with pytest.raises(SQLAlchemyError):
            await plan_apart(NOW)
    assert len(asked) == 2


async def test_the_rehearsal_still_goes_there_and_back():
    """Nothing else runs it before the day it is needed."""
    name = f"mk_tests_rehearsal_{os.getenv('PYTEST_XDIST_WORKER', 'main')}"
    rehearsal = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "scripts.rehearse_full_recalc", "--members", "3", "--plays", "300", "--database", name, "--no-backup",
        cwd=BACKEND, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
    )
    async with asyncio.timeout(100):
        told, trouble = await rehearsal.communicate()
    assert rehearsal.returncode == 0, trouble.decode()[-2000:]
    said = dict(line.split(": ", 1) for line in told.decode().splitlines() if ": " in line)
    assert ", 0 broken" in said["found"] and "'taken': 0" not in said["found"] and "'players': 3" in said["applied"]
    assert said["everybody has back what they had"] == "True"
