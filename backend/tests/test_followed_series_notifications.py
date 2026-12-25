"""New episodes of a followed series are told once, in one line that says how many."""
import asyncio
import json
from datetime import UTC, datetime, timedelta
from unittest.mock import ANY

import pytest
from sqlalchemy import delete, event, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from constants.notifications import (
    FOLLOWED_SERIES_READING_SETTING,
    NOTIF_FAVORITE_GENRE_ADDED,
    NOTIF_FOLLOWED_SERIES,
    NOTIF_LIST_ITEM_AVAILABLE,
    NOTIF_REQUEST_AVAILABLE,
    NOTIF_REQUEST_SEASON_AVAILABLE,
)
from models.library_title import LibraryTitle
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.event import MKNotification
from models.portal.follow import FollowedSeries, SeriesFollow
from models.portal.notification_settings import UserNotificationSettings
from models.portal.profile import UserProfile
from models.portal.request import MediaRequest
from models.portal.social import UserList, UserListItem
from models.user import User
from services.portal import library_notifications
from services.portal.follows import _new_episodes, announce_new_episodes
from services.portal.follows._episodes import account_for
from services.scheduler._handlers import _handler_library_notifications
from services.settings import get_setting, set_setting
from tests._adult_marks_helpers import add_mark
from tests._follows_helpers import (
    HOUR,
    READ_AT,
    SHOW,
    episodes_land,
    follows,
    in_library,
    known_episodes,
    library_read,
    told,
)
from tests._library_inventory_helpers import MediaServer, dealt_anew, episode, film, read
from tests._postgres_database import needs_postgres


@pytest.fixture
async def alice(db_session, make_user) -> int:
    """She followed the series before anything of it was in the library."""
    user = await make_user("alice", role="viewer")
    await library_read(db_session, READ_AT - HOUR)
    await account_for(db_session, SHOW)
    await follows(db_session, user.id)
    return user.id


def _news(count: int, tmdb_id: int = SHOW) -> tuple[str, dict]:
    return NOTIF_FOLLOWED_SERIES, {"tmdb_id": tmdb_id, "media_type": "tv", "title": f"Test Show {tmdb_id}", "count": count}


async def _off(db, user_id: int, *kinds: str) -> None:
    db.add(UserNotificationSettings(user_id=user_id, situations=dict.fromkeys(kinds, False)))
    await db.commit()


async def test_a_whole_season_makes_one_line(db_session, alice):
    await episodes_land(db_session, SHOW, 1, *range(1, 11))

    assert await announce_new_episodes(db_session) == 1
    assert await told(db_session, alice) == [_news(10)]
    # Neither the next pass, nor the next reading, says it again.
    assert await announce_new_episodes(db_session) == 0
    await library_read(db_session, READ_AT + HOUR)
    assert await announce_new_episodes(db_session) == 0
    assert len(await told(db_session, alice)) == 1


async def test_each_arrival_makes_its_own_line(db_session, alice):
    await episodes_land(db_session, SHOW, 1, 1, 2)
    await announce_new_episodes(db_session)
    await episodes_land(db_session, SHOW, 1, 3, at=READ_AT + HOUR)
    await announce_new_episodes(db_session)

    assert await told(db_session, alice) == [_news(2), _news(1)]


async def test_what_was_there_when_the_series_was_followed_is_no_news(db_session, make_user):
    bob = (await make_user("bob", role="viewer")).id
    await episodes_land(db_session, SHOW, 1, 1, 2)
    await account_for(db_session, SHOW)
    await follows(db_session, bob, since=READ_AT + timedelta(minutes=10))
    await library_read(db_session, READ_AT + HOUR)

    assert await announce_new_episodes(db_session) == 0

    await episodes_land(db_session, SHOW, 1, 3, at=READ_AT + 2 * HOUR)
    await announce_new_episodes(db_session)
    assert await told(db_session, bob) == [_news(1)]


async def test_a_series_there_but_not_listed_yet_is_no_news(db_session, make_user):
    """The first reading after an update, or a series that came minutes before it was followed."""
    bob = (await make_user("bob", role="viewer")).id
    await in_library(db_session, SHOW, "tv")
    await account_for(db_session, SHOW)
    await follows(db_session, bob)
    # Read, but still without the episodes: they stay to be found.
    await library_read(db_session, READ_AT)
    assert await announce_new_episodes(db_session) == 0
    assert await known_episodes(db_session) is None

    await episodes_land(db_session, SHOW, 1, 1, 2, at=READ_AT + HOUR)
    assert await announce_new_episodes(db_session) == 0
    assert await known_episodes(db_session) == {"1": [1, 2]}

    await episodes_land(db_session, SHOW, 1, 3, at=READ_AT + 2 * HOUR)
    await announce_new_episodes(db_session)
    assert await told(db_session, bob) == [_news(1)]


async def test_whoever_follows_after_the_reading_saw_these_episodes_on_the_page(db_session, make_user, alice):
    late = (await make_user("late", role="viewer")).id
    await episodes_land(db_session, SHOW, 1, 1)
    await follows(db_session, late, since=READ_AT + timedelta(minutes=5))

    assert await announce_new_episodes(db_session) == 1
    assert await told(db_session, late) == []


async def test_an_episode_replaced_removed_or_listed_twice_is_not_new(db_session, alice):
    await episodes_land(db_session, SHOW, 1, 1, 2)
    await announce_new_episodes(db_session)

    # Gone for good, then made again in two libraries, under other ids.
    await db_session.execute(delete(LibraryTitle))
    await library_read(db_session, READ_AT + HOUR)
    await announce_new_episodes(db_session)
    for library in ("series-new", "series-4k"):
        await episodes_land(db_session, SHOW, 1, 1, 2, library=library, at=READ_AT + 2 * HOUR)

    assert await announce_new_episodes(db_session) == 0
    assert len(await told(db_session, alice)) == 1


async def test_what_is_gone_stays_known_when_others_land(db_session, alice):
    await episodes_land(db_session, SHOW, 1, 1, 2)
    await announce_new_episodes(db_session)
    await db_session.execute(delete(LibraryTitle).where(LibraryTitle.episode_number == 1))
    await episodes_land(db_session, SHOW, 1, 3, at=READ_AT + HOUR)
    await announce_new_episodes(db_session)
    await episodes_land(db_session, SHOW, 1, 1, at=READ_AT + 2 * HOUR)

    assert await announce_new_episodes(db_session) == 0
    assert await known_episodes(db_session) == {"1": [1, 2, 3]}


async def test_a_series_identified_late_is_told_then(db_session, alice):
    """Its episodes are listed before the index says which series it is."""
    await episodes_land(db_session, None, 1, 1, 2)
    assert await announce_new_episodes(db_session) == 0

    await db_session.execute(update(LibraryTitle).values(tmdb_id=SHOW))
    await library_read(db_session, READ_AT + HOUR)

    assert await announce_new_episodes(db_session) == 1
    assert await told(db_session, alice) == [_news(2)]


async def test_a_reading_is_left_to_settle(db_session, alice):
    """The requests tell first that a season is there."""
    now = datetime.now(UTC)
    await episodes_land(db_session, SHOW, 1, 1, at=now - timedelta(minutes=14))
    assert await announce_new_episodes(db_session) == 0
    assert await get_setting(db_session, FOLLOWED_SERIES_READING_SETTING) == ""

    await library_read(db_session, now - timedelta(minutes=15))
    assert await announce_new_episodes(db_session) == 1


async def test_nothing_happens_before_any_library_is_read(db_session, make_user):
    bob = (await make_user("bob", role="viewer")).id
    await follows(db_session, bob)

    assert await announce_new_episodes(db_session) == 0


async def _asked(db, user_id: int, kind: str, *, seasons: list | None = None, at: datetime = READ_AT, **more) -> None:
    """The bell told this member about a request of theirs."""
    request = MediaRequest(
        user_id=user_id, tmdb_id=SHOW, media_type="tv", title="Test Show", status="available", requested_seasons=seasons,
    )
    db.add(request)
    await db.flush()
    payload = {"tmdb_id": SHOW, "media_type": "tv", "title": "Test Show", "request_id": request.id, **more}
    db.add(MKNotification(user_id=user_id, type=kind, payload=payload, created_at=at))
    await db.commit()


@pytest.mark.parametrize(("kind", "seasons", "more", "left"), [
    (NOTIF_REQUEST_AVAILABLE, None, {}, 0),
    (NOTIF_REQUEST_AVAILABLE, [{"season": 1, "episodes": "all"}], {}, 1),
    (NOTIF_REQUEST_AVAILABLE, [{"season": 1, "episodes": [1, 2]}], {}, 2),
    (NOTIF_REQUEST_SEASON_AVAILABLE, None, {"season": 1}, 1),
    (NOTIF_REQUEST_AVAILABLE, None, {"tmdb_id": SHOW + 1}, 4),
    (NOTIF_REQUEST_AVAILABLE, None, {"media_type": "movie"}, 4),
])
async def test_what_a_request_already_said_is_not_said_again(db_session, make_user, alice, kind, seasons, more, left):
    """Alice asked for part of the series, Bob only follows it."""
    bob = (await make_user("bob", role="viewer")).id
    await follows(db_session, bob)
    await _asked(db_session, alice, kind, seasons=seasons, at=READ_AT - timedelta(minutes=20), **more)
    await episodes_land(db_session, SHOW, 1, 1, 2, 3)
    await episodes_land(db_session, SHOW, 2, 1)
    await set_setting(db_session, FOLLOWED_SERIES_READING_SETTING, json.dumps({"series": (READ_AT - HOUR).isoformat()}))

    await announce_new_episodes(db_session)

    assert (await told(db_session, alice))[1:] == ([_news(left)] if left else [])
    assert await told(db_session, bob) == [_news(4)]


async def test_what_a_request_said_of_older_episodes_hides_nothing(db_session, alice):
    await _asked(db_session, alice, NOTIF_REQUEST_AVAILABLE, at=READ_AT - 2 * HOUR)
    await episodes_land(db_session, SHOW, 1, 11)
    await set_setting(db_session, FOLLOWED_SERIES_READING_SETTING, json.dumps({"series": (READ_AT - HOUR).isoformat()}))

    await announce_new_episodes(db_session)

    assert (await told(db_session, alice))[1:] == [_news(1)]


async def test_the_first_pass_of_all_hears_what_a_request_said_the_day_before(db_session, alice):
    await _asked(db_session, alice, NOTIF_REQUEST_AVAILABLE, at=READ_AT - 20 * HOUR)
    await episodes_land(db_session, SHOW, 1, 1)

    assert await announce_new_episodes(db_session) == 0


async def test_a_member_who_turned_the_line_off_or_left_hears_nothing(db_session, make_user, alice):
    gone = (await make_user("gone", role="viewer")).id
    await follows(db_session, gone)
    await db_session.execute(update(User).where(User.id == gone).values(is_active=False))
    await _off(db_session, alice, NOTIF_FOLLOWED_SERIES)
    await episodes_land(db_session, SHOW, 1, 1)

    assert await announce_new_episodes(db_session) == 0
    assert await told(db_session, alice) == await told(db_session, gone) == []


@pytest.mark.parametrize("known_from", ["an administrator", "TMDB"])
async def test_an_adult_title_is_told_to_nobody_who_hides_them(db_session, make_user, alice, known_from):
    bob = (await make_user("bob", role="viewer")).id
    await follows(db_session, bob)
    await db_session.execute(update(UserProfile).where(UserProfile.user_id == bob).values(hide_adult=False))
    if known_from == "TMDB":  # As it was when they followed it.
        await db_session.execute(update(SeriesFollow).values(is_adult=True))
    else:
        await add_mark(db_session, SHOW, "tv")
    await episodes_land(db_session, SHOW, 1, 1)

    assert await announce_new_episodes(db_session) == 1
    assert await told(db_session, alice) == []
    assert await told(db_session, bob) == [_news(1)]


async def test_a_series_tmdb_had_no_genre_for_yet_is_told_to_whoever_followed_it_since(db_session, make_user, alice):
    """It counted as adult then: only a member who shows these could follow it."""
    await db_session.execute(update(UserProfile).values(hide_adult=False))
    await db_session.execute(update(SeriesFollow).values(is_adult=True))
    bob = (await make_user("bob", role="viewer")).id
    await follows(db_session, bob)
    await episodes_land(db_session, SHOW, 1, 1)

    assert await announce_new_episodes(db_session) == 2
    assert await told(db_session, bob) == [_news(1)]


async def test_a_series_nobody_follows_any_more_is_forgotten(db_session, alice):
    await db_session.execute(delete(SeriesFollow))
    await episodes_land(db_session, SHOW, 1, 1)
    await announce_new_episodes(db_session)

    assert await db_session.scalar(select(func.count()).select_from(FollowedSeries)) == 0
    assert await told(db_session, alice) == []


async def test_a_series_whose_known_episodes_are_missing_starts_from_what_is_there(db_session, alice):
    await db_session.execute(delete(FollowedSeries))
    await episodes_land(db_session, SHOW, 1, 1)

    assert await announce_new_episodes(db_session) == 0
    assert await known_episodes(db_session) == {"1": [1]}


async def test_five_hundred_followers_cost_what_one_does(db_session, alice, placeholder_password_hash):
    async def queries(season: int, at: datetime) -> int:
        await episodes_land(db_session, SHOW, season, 1, at=at)
        sent = []
        engine = db_session.bind.sync_engine
        event.listen(engine, "before_cursor_execute", count := lambda *query: sent.append(query[2]))
        try:
            await announce_new_episodes(db_session)
        finally:
            event.remove(engine, "before_cursor_execute", count)
        # The lines of the bell go in one INSERT, which SQLite is given row by row.
        return sum(not statement.startswith("INSERT INTO mk_notifications") for statement in sent)

    for_one = await queries(1, READ_AT)
    fans = [User(username=f"fan{n}", hashed_password=placeholder_password_hash, is_active=True) for n in range(499)]
    db_session.add_all(fans)
    await db_session.flush()
    db_session.add_all(UserProfile(user_id=fan.id, display_name=fan.username, role="viewer", account_active=True) for fan in fans)
    await follows(db_session, *(fan.id for fan in fans))

    assert await queries(2, READ_AT + HOUR) <= for_one
    assert await db_session.scalar(select(func.count(MKNotification.id))) == 501


async def test_a_list_tells_of_a_series_followed_once_it_was_there(db_session, alice):
    """Its episodes will be no news to her: without the list, nothing would say it landed."""
    await db_session.execute(update(FollowedSeries).values(known_episodes=None))
    shelf = UserList(user_id=alice, name="Test list")
    db_session.add(shelf)
    await db_session.flush()
    db_session.add(UserListItem(list_id=shelf.id, tmdb_id=SHOW, media_type="tv", title="Test Show", added_by_user_id=alice))
    await in_library(db_session, 1)
    await library_notifications.announce_library_arrivals(db_session)
    await in_library(db_session, SHOW, "tv")

    await library_notifications.announce_library_arrivals(db_session)

    assert [kind for kind, _ in await told(db_session, alice)] == [NOTIF_LIST_ITEM_AVAILABLE]


async def test_a_list_leaves_a_followed_series_to_its_episodes(db_session, make_user, alice, monkeypatch):
    """The series lands: the index sees it at once, its episodes are listed within the hour."""
    async def drama(*_args):
        return [18]

    monkeypatch.setattr(library_notifications, "genre_ids_of", drama)
    quiet = (await make_user("quiet", role="viewer")).id
    await follows(db_session, quiet)
    for user_id, situations in ((alice, {}), (quiet, {NOTIF_FOLLOWED_SERIES: False})):
        shelf = UserList(user_id=user_id, name="Test list")
        db_session.add_all([
            shelf, UserNotificationSettings(user_id=user_id, situations={NOTIF_FAVORITE_GENRE_ADDED: True, **situations}),
        ])
        await db_session.flush()
        db_session.add(UserListItem(list_id=shelf.id, tmdb_id=SHOW, media_type="tv", title="Test Show", added_by_user_id=user_id))
    await db_session.execute(update(UserProfile).values(favorite_genres=[18]))
    await in_library(db_session, 1)
    await library_notifications.announce_library_arrivals(db_session)
    await in_library(db_session, SHOW, "tv")

    await library_notifications.announce_library_arrivals(db_session)

    # Whoever turned the followed series off still has their list to tell them.
    assert await told(db_session, alice) == []
    assert [kind for kind, _ in await told(db_session, quiet)] == [NOTIF_LIST_ITEM_AVAILABLE]


async def test_what_the_media_server_holds_reaches_the_bell(db_session, make_user):
    """From its answers, through the hourly pass over the libraries, to the line of the bell."""
    bob = (await make_user("bob", role="viewer")).id
    db_session.add(EmbyTmdbIndex(emby_item_id="s1", tmdb_id=SHOW, media_type="tv", title="Test Series s1"))
    server = MediaServer(series=[episode(1), episode(2)])
    due = await read(db_session, server)
    await account_for(db_session, SHOW)
    await follows(db_session, bob, since=due - timedelta(minutes=30))

    # One of them is announced by its catalogue only: no file holds it.
    server.titles["series"] += [episode(3), episode(4), episode(5, LocationType="Virtual")]
    due = await read(db_session, server, due)
    assert await announce_new_episodes(db_session) == 1

    # Installed again, the media server deals every id anew, and the series bears a new name.
    server.titles["series"] = [
        item | {"SeriesId": "new-s1", "SeriesName": "Test Series renamed"}
        for item in dealt_anew(*(episode(number) for number in (1, 2, 3, 4)))
    ]
    db_session.add(EmbyTmdbIndex(emby_item_id="new-s1", tmdb_id=SHOW, media_type="tv", title="Test Series renamed"))
    await read(db_session, server, due, times=2)
    assert await announce_new_episodes(db_session) == 0

    assert await told(db_session, bob) == [_news(2)]


@pytest.mark.parametrize("hours", [1, 3])
async def test_a_library_that_does_not_answer_for_hours_makes_no_second_line(db_session, make_user, hours):
    """Its season was announced through the request, before the films were read without it."""
    bob = (await make_user("bob", role="viewer")).id
    server = MediaServer(films=[film(1)], series=[], series4k=[])
    due = await read(db_session, server)
    await account_for(db_session, SHOW)
    await follows(db_session, bob, since=due - timedelta(minutes=30))
    due = await read(db_session, server, due)
    await announce_new_episodes(db_session)
    db_session.add(EmbyTmdbIndex(emby_item_id="s1", tmdb_id=SHOW, media_type="tv", title="Test Series s1"))
    server.titles["series"] = [episode(number) for number in range(1, 11)]
    await _asked(db_session, bob, NOTIF_REQUEST_AVAILABLE, at=due - timedelta(minutes=2))

    server.refuses = lambda params: params.get("ParentId") == "series"
    for _ in range(hours):
        due = await read(db_session, server, due)
        assert await announce_new_episodes(db_session) == 0
    server.refuses = lambda params: False
    server.titles["series4k"] = [episode(11)]
    due = await read(db_session, server, due)

    # The one that lands since in a library read every hour is news.
    assert await announce_new_episodes(db_session) == 1
    assert await told(db_session, bob) == [ANY, _news(1)]


async def test_the_season_that_lands_in_an_empty_series_is_told(db_session, make_user):
    """The media server shows the series for days, without an episode, before the first ones land."""
    bob = (await make_user("bob", role="viewer")).id
    server = MediaServer(series=[episode(1, series="s2")])
    due = await read(db_session, server)
    db_session.add(EmbyTmdbIndex(
        emby_item_id="s1", tmdb_id=SHOW, media_type="tv", title="Test Series s1", updated_at=due - timedelta(days=9),
    ))
    await account_for(db_session, SHOW)
    await follows(db_session, bob, since=due - timedelta(minutes=30))

    server.titles["series"] += [episode(1), episode(2)]
    await read(db_session, server, due)

    assert await announce_new_episodes(db_session) == 1
    assert await told(db_session, bob) == [_news(2)]


async def test_the_scheduled_task_tells_of_the_episodes_too(db_session, alice):
    await episodes_land(db_session, SHOW, 1, 1)

    assert (await _handler_library_notifications(db_session))["episodes"] == 1
    assert await told(db_session, alice) == [_news(1)]


@needs_postgres
async def test_passes_that_found_the_same_episodes_tell_them_once(db_session, make_user, alice, monkeypatch):
    bob = (await make_user("bob", role="viewer")).id
    await follows(db_session, bob)
    await episodes_land(db_session, SHOW, 1, 1, 2)
    found, everybody = _new_episodes.episodes_held, asyncio.Barrier(4)

    async def found_by_all(db, series):
        held = await found(db, series)
        await everybody.wait()
        return held

    monkeypatch.setattr(_new_episodes, "episodes_held", found_by_all)

    async def one_pass(_):
        async with AsyncSession(db_session.bind, expire_on_commit=False) as db:
            return await announce_new_episodes(db)

    async with asyncio.timeout(30):
        counts = await asyncio.gather(*map(one_pass, range(4)))

    assert sorted(counts) == [0, 0, 0, 2]
    assert await told(db_session, alice) == await told(db_session, bob) == [_news(2)]
