"""What a first answer pays, and how little its row in the XP history says."""
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from core.datetimes import assume_utc
from models.portal.profile import UserProfile
from models.portal.xp_boost import XpBoostEvent
from models.portal.xp_ledger import XpLedger
from services.instance_time import INSTANCE_TIMEZONE_KEY
from services.portal.xp import ACTIVITY_XP_ACTIONS, _grants
from services.settings import set_setting
from tests._polls_helpers import add_poll, answered
from tests._portal_profile_helpers import make_portal_user

pytestmark = pytest.mark.asyncio


async def _ledger(db_session) -> list[XpLedger]:
    return list(await db_session.scalars(select(XpLedger).where(XpLedger.action == "poll_answered").order_by(XpLedger.id)))


async def test_a_running_bonus_on_everything_counts(client, db_session):
    alice, _ = await make_portal_user(db_session, username="alice")
    now = datetime.now(UTC)
    for action, multiplier in ((None, 2.0), ("watch_movie", 5.0)):
        db_session.add(XpBoostEvent(
            name="Test Event", multiplier=multiplier, enabled=True, action_filter=action,
            starts_at=now - timedelta(hours=1), ends_at=now + timedelta(hours=1),
        ))
    await db_session.commit()

    assert (await answered(client, "alice", await add_poll(db_session), [0]))[1]["xp"] == 200
    assert await db_session.scalar(select(UserProfile.xp).where(UserProfile.user_id == alice.id)) == 200
    assert "poll_answered" not in ACTIVITY_XP_ACTIONS  # the month is ranked by what the members watch


async def test_an_account_that_earns_nothing_answers_all_the_same(client, db_session):
    _, profile = await make_portal_user(db_session, username="alice", emby_user_id=None)
    assert await answered(client, "alice", await add_poll(db_session), [0]) == (200, {"ok": True, "xp": 0})
    assert await _ledger(db_session) == []


@pytest.mark.parametrize(("zone", "moment", "day"), [
    ("Pacific/Kiritimati", datetime(2026, 7, 14, 12, 34, 56, 789, tzinfo=UTC), datetime(2026, 7, 14, 10, tzinfo=UTC)),
    ("America/New_York", datetime(2026, 7, 14, 2, 34, 56, tzinfo=UTC), datetime(2026, 7, 13, 4, tzinfo=UTC)),
])
async def test_the_history_keeps_the_day_and_nothing_of_the_poll(client, db_session, monkeypatch, zone, moment, day):
    class _Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return moment

    monkeypatch.setattr(_grants, "datetime", _Frozen)
    await set_setting(db_session, INSTANCE_TIMEZONE_KEY, zone)
    polls = [await add_poll(db_session), await add_poll(db_session, question="Another?")]
    for name in ("alice", "bob"):
        await make_portal_user(db_session, username=name)
        for poll_id in polls:
            assert (await answered(client, name, poll_id, [0]))[1]["xp"] == 100

    rows = await _ledger(db_session)
    assert {assume_utc(row.created_at) for row in rows} == {day}
    assert len({row.reference for row in rows}) == 4
    assert all(len(row.reference) == 32 and int(row.reference, 16) for row in rows)
