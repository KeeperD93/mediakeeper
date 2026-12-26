"""What everybody had before the last recalculation is kept thirty days, then leaves on its own."""
import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from constants.full_recalc import UNDO_KEPT_FOR
from models.portal.full_recalc_undo import FullRecalcUndo
from services.background_tasks import BackgroundTaskManager
from tests._full_recalc_helpers import erase_account
from tests._portal_profile_helpers import make_portal_user

NOW = datetime.now(UTC)


async def _copy_of(db, name: str, age: timedelta) -> int:
    user_id = (await make_portal_user(db, username=name))[0].id
    db.add(FullRecalcUndo(user_id=user_id, as_of=NOW - age, written_at=NOW - age, xp_removed=[], xp_added=[], trophies={}, decorations={}))
    await db.commit()
    return user_id


async def _copies(db) -> list[int]:
    return list(await db.scalars(select(FullRecalcUndo.user_id).order_by(FullRecalcUndo.user_id)))


async def _a_day_of_purges(db, monkeypatch) -> None:
    waits = []

    async def slept(seconds: float) -> None:
        waits.append(seconds)
        if len(waits) == 2:
            raise asyncio.CancelledError

    monkeypatch.setattr("services.background_tasks.asyncio.sleep", slept)
    with pytest.raises(asyncio.CancelledError):
        await BackgroundTaskManager(db.bind)._periodic_notification_purge()


async def test_the_copies_too_old_leave_with_the_old_notifications(db_session, monkeypatch):
    """A day after the button is gone: whoever had just asked for it is given everything back."""
    assert UNDO_KEPT_FOR == timedelta(days=30)
    await _copy_of(db_session, "alice", timedelta(days=31, minutes=1))
    bob = await _copy_of(db_session, "bob", timedelta(days=30, hours=23))

    await _a_day_of_purges(db_session, monkeypatch)

    assert await _copies(db_session) == [bob]


async def test_a_purge_of_the_notifications_that_fails_holds_the_copies_back_no_more(db_session, monkeypatch):
    await _copy_of(db_session, "alice", timedelta(days=32))

    async def failing(_):
        raise RuntimeError("Test table locked")

    monkeypatch.setattr("services.portal.notifications.delete_old", failing)
    await _a_day_of_purges(db_session, monkeypatch)
    assert await _copies(db_session) == []


async def test_the_copy_of_an_account_leaves_with_it(db_session):
    alice = await _copy_of(db_session, "alice", timedelta(days=1))
    bob = await _copy_of(db_session, "bob", timedelta(days=1))
    await erase_account(db_session, alice)
    assert await _copies(db_session) == [bob]
