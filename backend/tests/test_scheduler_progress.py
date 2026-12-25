"""The bar of a running task: the process that answers the screen is not the one that runs the task."""
import asyncio

import pytest
import pytest_asyncio
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from models.scheduler_task import SchedulerTask, TaskStatus
from services.scheduler import _progress
from services.scheduler._scheduler import Scheduler
from services.settings import get_setting, set_setting
from tests._session_tokens import session_token

KEY = "watchlist_scan"
STORED_UNDER = "scheduler.progress"
HALFWAY = {"current": 3, "total": 6, "label": "Test Series"}


@pytest_asyncio.fixture
async def screen(client, admin_user, db_session, monkeypatch):
    """What the page is answered."""
    monkeypatch.setattr(_progress, "SECONDS_BETWEEN_WRITES", 0.01, raising=False)
    db_session.add(SchedulerTask(key=KEY, label=KEY, interval_sec=900))
    await db_session.commit()
    client.cookies.set("mk_token", session_token(admin_user.username, "admin"))

    async def shown():
        rows = (await client.get("/api/scheduler/tasks")).json()
        return next(row["progress"] for row in rows if row["key"] == KEY)

    return shown


def _definition(handler) -> dict:
    return {"label": KEY, "default_sec": 900, "default_on": True, "handler": handler}


async def _written(db) -> dict:
    """In the database, where the other process reads it."""
    async with AsyncSession(db.bind) as another:
        return await _progress.load_progress(another)


@pytest.mark.asyncio
@pytest.mark.parametrize("ends_well", [True, False])
async def test_the_bar_moves_with_the_task_and_leaves_with_it(screen, db_session, monkeypatch, ends_well):
    # The tests have a single connection: nothing reads while the task writes.
    written, seen = asyncio.Event(), asyncio.Event()

    async def write(*args):
        await set_setting(*args)
        written.set()

    monkeypatch.setattr(_progress, "set_setting", write)

    async def scan(_db):
        _progress.update_progress(KEY, 3, 6, "Test Series")
        await seen.wait()
        if not ends_well:
            raise RuntimeError("cut short")

    run = asyncio.create_task(Scheduler(db_session.bind)._exec_task(KEY, _definition(scan)))
    await asyncio.wait_for(written.wait(), 5)
    assert await _written(db_session) == {KEY: HALFWAY}
    assert await screen() == HALFWAY
    seen.set()
    await asyncio.wait_for(run, 5)

    assert await _written(db_session) == {}
    assert await screen() is None


@pytest.mark.asyncio
async def test_what_a_stop_cut_short_shows_no_bar(screen, db_session):
    await set_setting(db_session, STORED_UNDER, f'{{"{KEY}": {{"current": 3, "total": 6, "label": "Test Series"}}}}')
    assert await screen() is None

    await db_session.execute(update(SchedulerTask).values(last_status=TaskStatus.RUNNING.value))
    await db_session.commit()
    assert await screen() == HALFWAY


@pytest.mark.asyncio
@pytest.mark.parametrize("stored", ["not json", "[]"])
async def test_a_value_nobody_wrote_shows_no_bar(screen, db_session, stored):
    await set_setting(db_session, STORED_UNDER, stored)
    await db_session.execute(update(SchedulerTask).values(last_status=TaskStatus.RUNNING.value))
    await db_session.commit()
    assert await screen() is None


@pytest.mark.asyncio
async def test_a_task_that_tells_nothing_writes_nothing(screen, db_session):
    async def quiet(_db):
        await asyncio.sleep(0.05)

    await Scheduler(db_session.bind)._exec_task(KEY, _definition(quiet))
    assert await get_setting(db_session, STORED_UNDER) == ""


@pytest.mark.asyncio
async def test_a_bar_that_cannot_be_written_never_stops_the_task(screen, db_session, monkeypatch):
    async def refused(*_args, **_kwargs):
        raise OSError("database out of reach")

    done = []

    async def scan(_db):
        _progress.update_progress(KEY, 3, 6)
        await asyncio.sleep(0.05)
        done.append(True)

    monkeypatch.setattr(_progress, "set_setting", refused)
    await Scheduler(db_session.bind)._exec_task(KEY, _definition(scan))

    row = await db_session.get(SchedulerTask, 1, populate_existing=True)
    assert done and row.last_status == TaskStatus.OK.value
