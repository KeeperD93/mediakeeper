"""Whoever waits for a film hears it is out, then that it is in the library, which ends the reminder."""
import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from constants.notification_timing import NOTICE_HOUR
from constants.notifications import (
    NOTIF_AWAITED_FILM,
    NOTIF_LIST_ITEM_AVAILABLE,
    NOTIF_REQUEST_AVAILABLE,
)
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.notification_settings import UserNotificationSettings
from models.portal.profile import UserProfile
from models.portal.request import MediaRequest
from models.portal.social import ReleaseReminder, UserList, UserListItem
from models.user import User
from services.portal import library_notifications, release_day
from services.portal.follows import _film_news, announce_releases
from services.portal.library_notifications import announce_library_arrivals
from services.scheduler._handlers import _handler_portal_announcements
from services.settings import set_setting
from tests._adult_marks_helpers import add_mark
from tests._follows_helpers import FILM, Tmdb, film_details, in_library, told, waits_for
from tests._postgres_database import needs_postgres

DAY = datetime(2027, 3, 10, tzinfo=UTC)
NOON = DAY + timedelta(hours=12)


@pytest.fixture
def tmdb(monkeypatch) -> Tmdb:
    tmdb = Tmdb()

    async def key(_db) -> str:
        return "test-key"

    monkeypatch.setattr(release_day, "get_external_client", lambda: tmdb)
    monkeypatch.setattr(_film_news, "_get_tmdb_key", key)
    monkeypatch.setattr(_film_news, "_last_silence", {}, raising=False)
    return tmdb


@pytest.fixture
def clock(monkeypatch):
    """Sets the time, noon of the day to begin with."""
    def at(moment: datetime) -> None:
        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return moment.astimezone(tz)

        monkeypatch.setattr(_film_news, "datetime", Clock)

    at(NOON)
    return at


@pytest.fixture
async def alice(make_user) -> int:
    return (await make_user("alice", role="viewer")).id


def _news(tmdb_id: int = FILM, **more) -> tuple[str, dict]:
    return NOTIF_AWAITED_FILM, {"tmdb_id": tmdb_id, "media_type": "movie", "title": f"Test Movie {tmdb_id}", **more}


async def _reminders(db) -> int:
    return await db.scalar(select(func.count(ReleaseReminder.id)))


async def _swept(db) -> None:
    """The library was looked at once: what lands from now on is new."""
    await in_library(db, 1)
    await announce_library_arrivals(db)


async def test_the_day_it_comes_out_is_told_once(db_session, alice, tmdb, clock):
    tmdb.titles[f"movie/{FILM}"] = film_details(day="2027-03-10")
    await waits_for(db_session, alice, day=DAY)

    clock(NOON - timedelta(days=1))
    assert await announce_releases(db_session) == 0
    clock(NOON)
    assert await announce_releases(db_session) == 1
    assert await announce_releases(db_session) == 0
    clock(NOON + timedelta(days=1))
    assert await announce_releases(db_session) == 0

    assert await told(db_session, alice) == [_news()]
    # It goes on until the film is in the library.
    assert await _reminders(db_session) == 1
    # Told, its date is nobody's question any more.
    assert tmdb.asked == [f"movie/{FILM}"] * 2


@pytest.mark.parametrize(("country", "count"), [("FR", 0), ("DE", 1), ("JP", 1)])
async def test_the_day_is_the_one_of_the_country_of_the_instance(db_session, alice, tmdb, clock, country, count):
    """In Japan nobody knows of a day: the first one anywhere does."""
    await set_setting(db_session, "portal.country", country)
    releases = [
        {"iso_3166_1": place, "release_dates": [{"type": 3, "release_date": f"{day}T00:00:00.000Z"}]}
        for place, day in (("FR", "2027-04-20"), ("DE", "2027-03-10"))
    ]
    tmdb.titles[f"movie/{FILM}"] = film_details(release_dates={"results": releases}, release_date="2027-03-10")
    await waits_for(db_session, alice, day=DAY)
    clock(NOON)

    assert await announce_releases(db_session) == count


@pytest.mark.parametrize(("zone", "at", "count"), [
    ("UTC", DAY + timedelta(hours=NOTICE_HOUR, minutes=-1), 0),
    ("UTC", DAY + timedelta(hours=NOTICE_HOUR), 1),
    # Already the tenth of March there, in the morning.
    ("Pacific/Auckland", DAY - timedelta(hours=2), 1),
    ("Pacific/Honolulu", DAY + timedelta(hours=12), 0),
    ("Pacific/Honolulu", DAY + timedelta(hours=20), 1),
])
async def test_it_is_told_by_day_on_the_clock_of_the_instance(db_session, alice, tmdb, clock, zone, at, count):
    await set_setting(db_session, "system.timezone", zone)
    tmdb.titles[f"movie/{FILM}"] = film_details(day="2027-03-10")
    await waits_for(db_session, alice, day=DAY)
    clock(at)

    assert await announce_releases(db_session) == count


async def test_a_film_put_off_is_told_on_its_new_day(db_session, alice, tmdb, clock):
    tmdb.titles[f"movie/{FILM}"] = film_details(day="2027-04-01")
    await waits_for(db_session, alice, day=DAY)
    assert await announce_releases(db_session) == 0

    clock(datetime(2027, 4, 1, 12, tzinfo=UTC))
    assert await announce_releases(db_session) == 1


async def test_a_film_with_no_date_gets_one(db_session, alice, tmdb, clock):
    tmdb.titles[f"movie/{FILM}"] = film_details()
    await waits_for(db_session, alice)
    assert await announce_releases(db_session) == 0

    tmdb.titles[f"movie/{FILM}"] = film_details(day="2027-03-11")
    clock(NOON + timedelta(days=1))
    assert await announce_releases(db_session) == 1


@pytest.mark.parametrize("answer", [500, None])
async def test_a_silent_tmdb_only_puts_it_off(db_session, alice, tmdb, clock, answer):
    """The date kept may have moved since: nothing is told before it is confirmed."""
    tmdb.titles[f"movie/{FILM}"] = answer
    await waits_for(db_session, alice, day=DAY, checked_on=(DAY - timedelta(days=1)).date())
    assert await announce_releases(db_session) == 0

    tmdb.titles[f"movie/{FILM}"] = film_details(day="2027-03-10")
    clock(NOON + timedelta(days=1))
    assert await announce_releases(db_session) == 1


async def test_a_film_tmdb_took_away_is_not_told(db_session, alice, tmdb, clock):
    await waits_for(db_session, alice, day=DAY)

    assert await announce_releases(db_session) == 0
    assert await db_session.scalar(select(ReleaseReminder.release_date)) is None
    assert await _reminders(db_session) == 1


async def test_tmdb_is_asked_once_a_day_for_each_film_the_soonest_first(db_session, make_user, alice, tmdb, clock, monkeypatch):
    monkeypatch.setattr(_film_news, "_FILMS_PER_PASS", 2)
    bob = (await make_user("bob", role="viewer")).id
    for film, day in ((701, None), (702, DAY + timedelta(days=9)), (703, DAY + timedelta(days=2))):
        tmdb.titles[f"movie/{film}"] = film_details(film, day="2027-05-01")
        for user_id in (alice, bob):
            await waits_for(db_session, user_id, film, day=day)

    await announce_releases(db_session)
    assert tmdb.asked == ["movie/703", "movie/702"]
    for _ in range(2):
        await announce_releases(db_session)

    assert tmdb.asked == ["movie/703", "movie/702", "movie/701"]


async def test_a_tmdb_that_is_down_is_not_asked_about_every_film(db_session, alice, tmdb, clock):
    for film in range(701, 711):
        tmdb.titles[f"movie/{film}"] = None
        await waits_for(db_session, alice, film)

    await announce_releases(db_session)

    assert len(tmdb.asked) == 3


async def _broken_ones(db, user_id: int, tmdb: Tmdb) -> None:
    """Three films TMDB never answers about, sooner than any other: it takes that many to call it down."""
    for film in (701, 702, 703):
        tmdb.titles[f"movie/{film}"] = 500
        await waits_for(db, user_id, film, day=DAY - timedelta(days=3))


async def test_films_tmdb_never_answers_about_do_not_hide_the_others(db_session, alice, tmdb, clock):
    await _broken_ones(db_session, alice, tmdb)
    tmdb.titles[f"movie/{FILM}"] = film_details(day="2027-03-10")
    await waits_for(db_session, alice, day=DAY)

    assert [await announce_releases(db_session) for _ in range(2)] == [0, 1]


async def test_nor_those_it_did_not_answer_about_while_it_was_down(db_session, alice, tmdb, clock, monkeypatch):
    monkeypatch.setattr(_film_news, "_FILMS_PER_PASS", 3)
    await _broken_ones(db_session, alice, tmdb)
    tmdb.titles[f"movie/{FILM}"] = None
    await waits_for(db_session, alice, day=DAY)
    for _ in range(2):
        await announce_releases(db_session)

    tmdb.titles[f"movie/{FILM}"] = film_details(day="2027-03-10")

    assert sum([await announce_releases(db_session) for _ in range(2)]) == 1


async def test_a_film_it_answers_about_again_takes_its_place_back(db_session, alice, tmdb, clock):
    for film, days in ((701, 5), (702, 9)):
        tmdb.titles[f"movie/{film}"] = film_details(film, day="2027-04-01")
        await waits_for(db_session, alice, film, day=DAY + timedelta(days=days))
    answer, tmdb.titles["movie/701"] = tmdb.titles["movie/701"], None
    await announce_releases(db_session)
    tmdb.titles["movie/701"] = answer
    await announce_releases(db_session)
    tmdb.asked.clear()

    clock(NOON + timedelta(days=1))
    await announce_releases(db_session)

    assert tmdb.asked == ["movie/701", "movie/702"]


async def test_no_connection_waits_for_tmdb(db_session, alice, tmdb, clock, monkeypatch):
    held = []

    async def asked(key: str, tmdb_id: int):
        held.append(db_session.in_transaction())
        return await release_day.ask_for_dates(key, tmdb_id)

    monkeypatch.setattr(_film_news, "ask_for_dates", asked)
    for film in (701, 702):
        await waits_for(db_session, alice, film)

    await announce_releases(db_session)

    assert held == [False, False]


async def test_a_silence_here_and_there_does_not_stop_the_pass(db_session, alice, tmdb, clock):
    for film in range(701, 707):
        tmdb.titles[f"movie/{film}"] = 500 if film % 2 else film_details(film, day="2027-03-10")
        await waits_for(db_session, alice, film, day=DAY)

    assert await announce_releases(db_session) == 3


async def test_it_is_told_when_it_lands_and_the_reminder_ends(db_session, alice):
    await _swept(db_session)
    await waits_for(db_session, alice, day=DAY, notified=True)
    assert await announce_library_arrivals(db_session) == 0
    await in_library(db_session, FILM)

    assert await announce_library_arrivals(db_session) == 1
    assert await announce_library_arrivals(db_session) == 0

    assert await told(db_session, alice) == [_news(in_library=True)]
    assert await _reminders(db_session) == 0


async def test_a_film_past_this_pass_waits_for_the_one_that_reaches_it(db_session, alice, monkeypatch):
    """Told before its row is looked at, it would be told again then, by the list it is in."""
    monkeypatch.setattr(library_notifications, "MAX_TITLES_PER_PASS", 1)
    await _swept(db_session)
    shelf = UserList(user_id=alice, name="Test list")
    db_session.add(shelf)
    await db_session.flush()
    db_session.add(UserListItem(list_id=shelf.id, tmdb_id=FILM, media_type="movie", title="Test Movie", added_by_user_id=alice))
    await waits_for(db_session, alice)
    for film in (2, FILM):
        await in_library(db_session, film)

    assert [await announce_library_arrivals(db_session) for _ in range(2)] == [0, 1]
    assert await told(db_session, alice) == [_news(in_library=True)]


async def test_a_film_here_before_its_day_is_told_as_such_only(db_session, alice, tmdb, clock):
    """Landed the very day it comes out: one line, whichever task runs first."""
    tmdb.titles[f"movie/{FILM}"] = film_details(day="2027-03-10")
    await _swept(db_session)
    await waits_for(db_session, alice, day=DAY)
    await in_library(db_session, FILM)

    assert await announce_releases(db_session) == 0
    await announce_library_arrivals(db_session)
    await announce_releases(db_session)

    assert await told(db_session, alice) == [_news(in_library=True)]


async def test_a_title_identified_again_as_the_film_ends_the_reminder(db_session, alice):
    """Its row of the index is an old one: nothing new came in."""
    await _swept(db_session)
    await waits_for(db_session, alice)
    await db_session.execute(update(EmbyTmdbIndex).values(tmdb_id=FILM))
    await db_session.commit()

    assert await announce_library_arrivals(db_session) == 1


async def test_a_series_under_the_same_number_is_not_the_film(db_session, alice):
    await _swept(db_session)
    await waits_for(db_session, alice)
    await in_library(db_session, FILM, "tv")

    assert await announce_library_arrivals(db_session) == 0
    assert await _reminders(db_session) == 1


@pytest.mark.parametrize("status", ["pending", "approved", "available"])
async def test_whoever_asked_for_the_film_hears_it_from_the_request(db_session, make_user, alice, status):
    bob = (await make_user("bob", role="viewer")).id
    await _swept(db_session)
    db_session.add(MediaRequest(user_id=alice, tmdb_id=FILM, media_type="movie", title="Test Movie", status=status))
    for user_id in (alice, bob):
        await waits_for(db_session, user_id)
    await in_library(db_session, FILM)

    assert await announce_library_arrivals(db_session) == 1
    assert await told(db_session, alice) == []
    assert await told(db_session, bob) == [_news(in_library=True)]
    assert await _reminders(db_session) == 0


@pytest.mark.parametrize(("status", "situations"), [
    ("rejected", {}), ("pending", {NOTIF_REQUEST_AVAILABLE: False}),
])
async def test_a_request_that_will_say_nothing_leaves_it_to_the_reminder(db_session, alice, status, situations):
    await _swept(db_session)
    db_session.add_all([
        MediaRequest(user_id=alice, tmdb_id=FILM, media_type="movie", title="Test Movie", status=status),
        UserNotificationSettings(user_id=alice, situations=situations),
    ])
    await waits_for(db_session, alice)
    await in_library(db_session, FILM)

    await announce_library_arrivals(db_session)

    assert await told(db_session, alice) == [_news(in_library=True)]


@pytest.mark.parametrize(("situations", "expected"), [
    ({}, [_news(in_library=True)]),
    # The reminder says nothing: the list still does.
    ({NOTIF_AWAITED_FILM: False}, [(NOTIF_LIST_ITEM_AVAILABLE, {"tmdb_id": FILM, "media_type": "movie", "title": f"Indexed {FILM}"})]),
])
async def test_a_film_awaited_and_in_a_list_is_told_once(db_session, alice, situations, expected):
    await _swept(db_session)
    shelf = UserList(user_id=alice, name="Test list")
    db_session.add_all([shelf, UserNotificationSettings(user_id=alice, situations=situations)])
    await db_session.flush()
    db_session.add(UserListItem(list_id=shelf.id, tmdb_id=FILM, media_type="movie", title="Test Movie", added_by_user_id=alice))
    await waits_for(db_session, alice)
    await in_library(db_session, FILM)

    await announce_library_arrivals(db_session)

    assert await told(db_session, alice) == expected
    assert await _reminders(db_session) == 0


@pytest.mark.parametrize("known_from", ["an administrator", "TMDB"])
async def test_nobody_hears_who_left_or_who_hides_adult_titles(db_session, make_user, alice, tmdb, clock, known_from):
    gone, bob = [(await make_user(name, role="viewer")).id for name in ("gone", "bob")]
    await db_session.execute(update(User).where(User.id == gone).values(is_active=False))
    await db_session.execute(update(UserProfile).where(UserProfile.user_id == bob).values(hide_adult=False))
    if known_from == "an administrator":
        await add_mark(db_session, FILM, "movie")
    tmdb.titles[f"movie/{FILM}"] = film_details(day="2027-03-10")
    for user_id in (alice, bob, gone):
        await waits_for(db_session, user_id, day=DAY, is_adult=known_from == "TMDB")

    assert await announce_releases(db_session) == 1
    assert await told(db_session, bob) == [_news()]


async def test_a_film_tmdb_had_no_genre_for_yet_is_told_to_whoever_awaited_it_since(db_session, make_user, alice, tmdb, clock):
    """It counted as adult then: only a member who shows these could wait for it."""
    await db_session.execute(update(UserProfile).values(hide_adult=False))
    bob = (await make_user("bob", role="viewer")).id
    tmdb.titles[f"movie/{FILM}"] = film_details(day="2027-03-10")
    await waits_for(db_session, alice, day=DAY, is_adult=True)
    await waits_for(db_session, bob, day=DAY)

    assert await announce_releases(db_session) == 2
    assert await told(db_session, bob) == [_news()]


async def test_the_scheduled_task_tells_of_the_films_that_come_out(db_session, alice, tmdb, clock):
    tmdb.titles[f"movie/{FILM}"] = film_details(day="2027-03-10")
    await waits_for(db_session, alice, day=DAY)

    assert (await _handler_portal_announcements(db_session))["releases"] == 1


@needs_postgres
async def test_passes_that_meet_tell_each_thing_once(db_session, alice, tmdb, clock, monkeypatch):
    def together_after(module, step: str) -> None:
        """Has the four passes wait for one another there, just before the reminder is taken."""
        done, everybody = getattr(module, step), asyncio.Barrier(4)

        async def then_wait(*args):
            result = await done(*args)
            await everybody.wait()
            return result

        monkeypatch.setattr(module, step, then_wait)

    tmdb.titles[f"movie/{FILM}"] = film_details(day="2027-03-10")
    await _swept(db_session)
    await waits_for(db_session, alice, day=DAY)
    together_after(_film_news, "_ask_again")
    together_after(library_notifications, "confirmed_marks")

    async def four_times(announce) -> list[int]:
        async def alone(_):
            async with AsyncSession(db_session.bind, expire_on_commit=False) as db:
                return await announce(db)

        async with asyncio.timeout(30):
            return sorted(await asyncio.gather(*map(alone, range(4))))

    assert await four_times(announce_releases) == [0, 0, 0, 1]
    await in_library(db_session, FILM)
    assert await four_times(announce_library_arrivals) == [0, 0, 0, 1]
    assert await told(db_session, alice) == [_news(), _news(in_library=True)]
