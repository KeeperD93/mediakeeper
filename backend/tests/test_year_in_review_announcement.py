"""The year just ended is announced once, on New Year's Day, to whoever has something to look back on."""
import asyncio
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.notifications import (
    ANNOUNCEMENT_MARKS,
    NOTIF_YEAR_IN_REVIEW,
    YEAR_IN_REVIEW_TOLD_SETTING,
)
from models.portal.event import MKNotification
from models.portal.notification_settings import UserNotificationSettings
from models.portal.profile import UserProfile
from models.user import User
from services.instance_time import get_instance_zone
from services.portal.year_in_review import _announcement, announce_year_in_review
from services.portal.year_in_review import _figures as figures
from services.portal.year_in_review._years import members_who_watched
from services.scheduler._handlers import _handler_progress_notifications
from services.settings import get_setting, set_setting
from tests._portal_profile_helpers import make_portal_user
from tests._postgres_database import needs_postgres, somebody_waits
from tests._trophy_history_helpers import EXCLUDED, make_history
from tests._year_in_review_helpers import (
    imported,
    in_paris,
    play,
    review_of,
    set_clock,
    utc,
)

NEW_YEARS_DAY = utc(2027, 1, 1, 9)  # ten in Paris


@pytest.fixture
def clock(monkeypatch):
    def at(moment: datetime) -> None:
        for module in (_announcement, figures):
            set_clock(monkeypatch, module, moment)

    at(NEW_YEARS_DAY)
    return at


@pytest.fixture
async def alice(db_session, clock) -> tuple[User, UserProfile]:
    """She watched in 2026, on an instance that already told the year before."""
    await in_paris(db_session)
    await set_setting(db_session, YEAR_IN_REVIEW_TOLD_SETTING, "2025")
    member = await make_portal_user(db_session, username="alice")
    play(db_session, utc(2026, 5, 1))
    await db_session.commit()
    return member


async def _told(db) -> list[tuple[int, int]]:
    rows = await db.execute(
        select(MKNotification.user_id, MKNotification.payload)
        .where(MKNotification.type == NOTIF_YEAR_IN_REVIEW).order_by(MKNotification.id)
    )
    return [(user_id, payload["year"]) for user_id, payload in rows]


async def test_the_year_is_told_once_on_new_years_day(db_session, alice, clock):
    clock(NEW_YEARS_DAY - timedelta(seconds=1))
    assert await announce_year_in_review(db_session) == 0  # nobody is woken up for a date

    clock(NEW_YEARS_DAY)
    assert await announce_year_in_review(db_session) == 1
    for later in (timedelta(hours=1), timedelta(days=3), timedelta(days=200)):
        clock(NEW_YEARS_DAY + later)
        assert await announce_year_in_review(db_session) == 0

    assert await _told(db_session) == [(alice[0].id, 2026)]
    clock(utc(2028, 1, 1, 12))
    play(db_session, utc(2027, 5, 1))
    await db_session.commit()
    assert await announce_year_in_review(db_session) == 1
    assert await _told(db_session) == [(alice[0].id, 2026), (alice[0].id, 2027)]


async def test_the_hourly_task_tells_it(db_session, alice):
    await _handler_progress_notifications(db_session)

    assert await _told(db_session) == [(alice[0].id, 2026)]


async def test_a_server_back_at_night_tells_it_in_the_morning(db_session, alice, clock):
    clock(utc(2027, 1, 4, 3))
    assert await announce_year_in_review(db_session) == 0
    clock(utc(2027, 1, 4, 14))
    assert await announce_year_in_review(db_session) == 1


@pytest.mark.parametrize(("back_at", "told"), [
    (utc(2027, 1, 31, 22, 59), 1),
    (utc(2027, 1, 31, 23, 0), 0),  # February in Paris
    (utc(2027, 6, 1, 3), 0),
])
async def test_a_server_down_for_long_tells_it_until_the_end_of_january(db_session, alice, clock, back_at, told):
    clock(back_at)

    assert await announce_year_in_review(db_session) == told

    # Too late, that year is over with: it does not come out the January after.
    assert await get_setting(db_session, YEAR_IN_REVIEW_TOLD_SETTING) == "2026"


async def test_nobody_hears_of_a_year_from_before_the_update(db_session, alice, clock):
    await set_setting(db_session, YEAR_IN_REVIEW_TOLD_SETTING, "")

    assert await announce_year_in_review(db_session) == 0
    assert await get_setting(db_session, YEAR_IN_REVIEW_TOLD_SETTING) == "2026"

    clock(utc(2028, 1, 1, 12))
    play(db_session, utc(2027, 5, 1))
    await db_session.commit()
    assert await announce_year_in_review(db_session) == 1
    assert await _told(db_session) == [(alice[0].id, 2027)]


async def test_a_zone_moved_west_that_day_tells_nothing_again(db_session, alice, clock):
    await announce_year_in_review(db_session)
    await set_setting(db_session, "system.timezone", "Pacific/Honolulu")

    clock(utc(2027, 1, 1, 9, 30))  # there, still the thirty-first
    assert await announce_year_in_review(db_session) == 0
    clock(utc(2027, 1, 1, 21))
    assert await announce_year_in_review(db_session) == 0
    assert len(await _told(db_session)) == 1


async def test_a_backup_put_back_does_not_bring_the_announcement_back():
    """What the members were told is not part of what a backup restores."""
    assert YEAR_IN_REVIEW_TOLD_SETTING in ANNOUNCEMENT_MARKS


async def test_a_pass_that_breaks_leaves_the_year_to_the_next_one(db_session, alice, monkeypatch):
    async def breaks(*_args):
        raise RuntimeError("database gone")

    with monkeypatch.context() as patch:
        patch.setattr(_announcement.notifs, "create_many", breaks)
        with pytest.raises(RuntimeError):
            await announce_year_in_review(db_session)
        await db_session.rollback()

    assert await _told(db_session) == []
    assert await announce_year_in_review(db_session) == 1


async def test_only_whoever_can_open_the_portal_and_has_a_year_is_told(db_session, alice):
    """The same members, and those alone, whose page has that year."""
    members = {"alice": alice}
    for name, account in (
        ("bob", None), ("carol", "emby-shared"), ("dave", "emby-shared"), ("erin", None), ("frank", None),
        ("grace", None), ("heidi", None), ("ivan", ""),
    ):
        members[name] = await make_portal_user(
            db_session, username=name, **({} if account is None else {"emby_user_id": account}),
        )
    members["admin"] = await make_portal_user(db_session, username="admin", role="admin", emby_user_id=None)
    day = utc(2026, 3, 1)
    play(db_session, utc(2025, 12, 31, 22, 30), who="bob")  # the year before, in Paris
    play(db_session, utc(2026, 12, 31, 23, 30), who="bob")  # the year after
    play(db_session, day, who="carol", user_id="emby-shared")
    imported(db_session, day, who="dave", user_id="emby-shared", user_name="DAVE")
    play(db_session, day, who="erin", seconds=59)
    play(db_session, day, who="frank")
    play(db_session, day, who="grace")
    play(db_session, day, who="heidi", item_name="Test Intro")
    play(db_session, day, who="ivan", user_id="", user_name="ivan")
    play(db_session, day, who="nobody", user_id="")
    await set_setting(db_session, "stats.exclusions", '[{"mode": "exact", "value": "Test Intro"}]')
    members["frank"][0].is_active = False
    members["grace"][1].account_active = False
    await db_session.commit()

    await announce_year_in_review(db_session)

    names = {user.id: name for name, (user, _) in members.items()}
    told = {names[user_id] for user_id, _ in await _told(db_session)}
    assert told == {"alice", "carol", "dave"}
    has_that_year = {
        name for name, member in members.items() if await review_of(db_session, member, 2026) is not None
    }
    assert has_that_year - {"frank", "grace"} == told


@pytest.mark.parametrize("empty_id_held", [True, False])
@pytest.mark.parametrize("seed", [1, 2])
async def test_whoever_watched_is_whoever_has_the_year_on_their_page(db_session, clock, seed, empty_id_held):
    """Shared accounts, a server installed again, names of another case, plays without an account."""
    await in_paris(db_session)
    await set_setting(db_session, "stats.exclusions", EXCLUDED)
    ids = await make_history(db_session, seed, plays=60, days=700)
    if empty_id_held:
        ids["kim"] = (await make_portal_user(db_session, username="kim", emby_user_id=""))[0].id
        play(db_session, utc(2024, 3, 1), who="kim", user_id="")
    ids["leo"] = (await make_portal_user(db_session, username="leo"))[0].id
    play(db_session, utc(2025, 3, 1), who="leo", user_id="", user_name="LEO")
    await db_session.commit()

    for year in (2023, 2024, 2025):
        has_that_year = {
            user_id for user_id in ids.values()
            if await review_of(db_session, (await db_session.get(User, user_id), await db_session.scalar(
                select(UserProfile).where(UserProfile.user_id == user_id)
            )), year) is not None
        }
        assert await members_who_watched(db_session, year, await get_instance_zone(db_session)) == has_that_year, year
    assert (ids["leo"] in has_that_year) is not empty_id_held


async def test_whoever_turned_it_off_hears_nothing_and_keeps_the_page(db_session, alice):
    db_session.add(UserNotificationSettings(user_id=alice[0].id, situations={NOTIF_YEAR_IN_REVIEW: False}))
    await db_session.commit()

    assert await announce_year_in_review(db_session) == 0

    assert await _told(db_session) == []
    assert (await review_of(db_session, alice, 2026))["year"] == 2026


@needs_postgres
async def test_two_processes_at_once_tell_it_once(db_session, alice):
    engine = db_session.bind
    async with AsyncSession(engine) as first, AsyncSession(engine) as second:
        real_commit, may_commit = first.commit, asyncio.Event()

        async def commit_late():
            await may_commit.wait()
            await real_commit()

        first.commit = commit_late
        ahead = asyncio.create_task(announce_year_in_review(first))
        await asyncio.sleep(0.2)
        behind = asyncio.create_task(announce_year_in_review(second))
        await asyncio.wait_for(somebody_waits(engine), 10)
        may_commit.set()
        assert await asyncio.wait_for(asyncio.gather(ahead, behind), 10) == [1, 0]

    assert len(await _told(db_session)) == 1
