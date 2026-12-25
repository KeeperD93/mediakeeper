"""A member is told their access is ending 30, 7 and 1 day before: once for each,
at a decent hour, and all over again when the access is extended."""
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.dialects import postgresql

from constants.notification_timing import NOTICE_HOUR
from constants.notifications import NOTIF_ACCESS_ENDING
from services.portal import account_notifications
from services.portal.account_notifications import warn_of_ending_access
from services.scheduler import Scheduler
from services.scheduler._handlers import _handler_portal_announcements
from services.scheduler._tasks import TASK_DEFINITIONS
from services.settings import set_setting
from tests._detached_notices_helpers import told
from tests._portal_profile_helpers import make_portal_user

NOON = datetime(2026, 3, 2, 12, 0, tzinfo=UTC)


@pytest.fixture
def clock(monkeypatch):
    """Sets the moment a pass runs at."""
    class _Clock(datetime):
        moment = NOON

        @classmethod
        def now(cls, tz=None):
            return cls.moment.astimezone(tz)

    monkeypatch.setattr(account_notifications, "datetime", _Clock)

    def set_to(moment: datetime) -> None:
        _Clock.moment = moment

    return set_to


async def _member(db, *, ends_in: float | None, username: str = "alice"):
    _, profile = await make_portal_user(db, username=username)
    if ends_in is not None:
        profile.access_end_date = NOON + timedelta(days=ends_in)
        await db.commit()
    return profile


async def _milestones(db) -> list[tuple[int, int]]:
    return [(n.payload["days_left"], n.payload["milestone"]) for n in await told(db, NOTIF_ACCESS_ENDING)]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("ends_in", "expected"),
    [(31, []), (30, [(30, 30)]), (8, [(8, 30)]), (7, [(7, 7)]), (2, [(2, 7)]), (1, [(1, 1)]),
     (0.2, [(0, 1)]), (-1, []), (None, [])],
)
async def test_an_end_is_told_at_the_milestone_it_stands_in(db_session, clock, ends_in, expected):
    await _member(db_session, ends_in=ends_in)

    assert await warn_of_ending_access(db_session) == len(expected)
    assert await _milestones(db_session) == expected


@pytest.mark.asyncio
async def test_each_milestone_is_told_once_over_the_whole_month(db_session, clock):
    profile = await _member(db_session, ends_in=30)
    ends_at = profile.access_end_date.replace(tzinfo=UTC).isoformat()

    for day in range(31):
        for hour in (0, 1):
            clock(NOON + timedelta(days=day, hours=hour))
            await warn_of_ending_access(db_session)
            # Saved each time: a rollback after the pass undoes nothing of it.
            await db_session.rollback()

    assert await _milestones(db_session) == [(30, 30), (7, 7), (1, 1)]
    assert {n.payload["ends_at"] for n in await told(db_session, NOTIF_ACCESS_ENDING)} == {ends_at}


@pytest.mark.asyncio
async def test_an_extended_access_starts_its_milestones_over(db_session, clock):
    profile = await _member(db_session, ends_in=1)
    await warn_of_ending_access(db_session)

    profile.access_end_date = NOON + timedelta(days=31)
    await db_session.commit()
    assert await warn_of_ending_access(db_session) == 0

    clock(NOON + timedelta(days=30))
    assert await warn_of_ending_access(db_session) == 1
    assert await _milestones(db_session) == [(1, 1), (1, 1)]


@pytest.mark.asyncio
async def test_the_hour_is_read_on_the_clock_of_the_instance(db_session, clock):
    await _member(db_session, ends_in=7)
    await set_setting(db_session, "system.timezone", "America/New_York")

    # Noon in UTC is seven in the morning there: too early to say it.
    assert await warn_of_ending_access(db_session) == 0

    clock(NOON.replace(hour=NOTICE_HOUR + 5))
    assert await warn_of_ending_access(db_session) == 1


@pytest.mark.asyncio
async def test_an_account_that_cannot_get_in_is_told_nothing(db_session, clock):
    switched_off = await _member(db_session, ends_in=5, username="alice")
    switched_off.account_active = False
    await _member(db_session, ends_in=5, username="bob")
    await db_session.commit()

    assert await warn_of_ending_access(db_session) == 1


@pytest.mark.asyncio
async def test_two_passes_at_once_wait_for_each_other(db_session, clock, monkeypatch):
    await _member(db_session, ends_in=7)
    seen = []
    scalars = db_session.scalars

    async def spy(statement, *args, **kwargs):
        seen.append(statement)
        return await scalars(statement, *args, **kwargs)

    monkeypatch.setattr(db_session, "scalars", spy)
    await warn_of_ending_access(db_session)

    compiled = str(seen[0].compile(dialect=postgresql.dialect()))
    assert "FOR UPDATE OF user_profiles" in compiled


@pytest.mark.asyncio
async def test_the_task_is_planned_on_and_never_waits_behind_a_long_scan(db_session, clock):
    await _member(db_session, ends_in=7)

    assert TASK_DEFINITIONS["portal_announcements"]["default_on"] is True
    assert "portal_announcements" in Scheduler._LIGHTWEIGHT_TASKS
    assert (await _handler_portal_announcements(db_session))["endings"] == 1
