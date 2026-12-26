"""A title landing in the library tells the members waiting for it.

Two situations share one sweep over the Emby <-> TMDB index: a title sitting
in one of your lists, and a title of a genre you declared. Both are told once
per title, and both are capped so a library import cannot fill a bell.
"""
from __future__ import annotations

import pytest
from sqlalchemy import select

from constants.notifications import (
    LIBRARY_SEEN_INDEX_SETTING,
    NOTIF_AWAITED_FILM,
    NOTIF_FAVORITE_GENRE_ADDED,
    NOTIF_LIST_ITEM_AVAILABLE,
)
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.event import MKNotification
from models.portal.notification_settings import UserNotificationSettings
from models.portal.profile import UserProfile
from models.portal.social import UserList, UserListContributor, UserListItem
from models.user import User
from services.portal import library_notifications as lib
from services.scheduler._handlers import _handler_library_notifications
from services.scheduler._tasks import TASK_DEFINITIONS
from services.settings import get_setting, set_setting
from tests._follows_helpers import waits_for

ACTION = 28
COMEDY = 35


async def _indexed(db, tmdb_id: int, *, title: str = "", media_type: str = "movie") -> int:
    """Put a title in the index, as a library scan would, and return its row id."""
    row = EmbyTmdbIndex(
        emby_item_id=f"emby-{media_type}-{tmdb_id}",
        tmdb_id=tmdb_id,
        media_type=media_type,
        title=title or f"Test Movie {tmdb_id}",
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row.id


async def _list_with(
    db, owner_id: int, tmdb_id: int, *, added_by: int | None = None,
    media_type: str = "movie", deleted: bool = False, privacy: str = "private",
) -> UserList:
    lst = UserList(user_id=owner_id, name="Test list", is_deleted=deleted, privacy=privacy)
    db.add(lst)
    await db.commit()
    await db.refresh(lst)
    db.add(UserListItem(
        list_id=lst.id, tmdb_id=tmdb_id, media_type=media_type,
        title=f"Test Movie {tmdb_id}", added_by_user_id=added_by or owner_id,
    ))
    await db.commit()
    return lst


async def _caught_up(db) -> None:
    """Put the mark where a first pass would leave it."""
    await lib.announce_library_arrivals(db)


async def _bell(db, user_id: int, kind: str) -> list[MKNotification]:
    return list((await db.execute(
        select(MKNotification)
        .where(MKNotification.user_id == user_id, MKNotification.type == kind)
        .order_by(MKNotification.id)
    )).scalars().all())


def _genres(monkeypatch, mapping: dict[int, list[int]]) -> None:
    """Fake the TMDB genres of each tmdb_id; anything absent has none known."""
    async def genre_ids_of(_db, tmdb_id, _media_type):
        return mapping.get(tmdb_id, [])

    monkeypatch.setattr(lib, "genre_ids_of", genre_ids_of)


async def _likes(db, user: User, *genres: int) -> None:
    """Declare this member's favourite genres and let the line through."""
    profile = (await db.execute(
        select(UserProfile).where(UserProfile.user_id == user.id)
    )).scalar_one()
    profile.favorite_genres = list(genres)
    db.add(UserNotificationSettings(
        user_id=user.id, situations={NOTIF_FAVORITE_GENRE_ADDED: True},
    ))
    await db.commit()


@pytest.mark.asyncio
async def test_the_first_pass_takes_the_library_as_already_told(db_session, make_user):
    """A fresh install indexes its whole library at once: none of it is news."""
    user = await make_user("fresh_fan", role="viewer")
    newest = await _indexed(db_session, 100)
    await _list_with(db_session, user.id, 100)

    assert await lib.announce_library_arrivals(db_session) == 0

    assert await _bell(db_session, user.id, NOTIF_LIST_ITEM_AVAILABLE) == []
    assert await get_setting(db_session, LIBRARY_SEEN_INDEX_SETTING) == str(newest)


@pytest.mark.asyncio
async def test_an_empty_index_leaves_the_mark_alone(db_session):
    """The first scan is what fills the index: a mark set before it would make
    the whole library read as news."""
    assert await lib.announce_library_arrivals(db_session) == 0
    assert await get_setting(db_session, LIBRARY_SEEN_INDEX_SETTING) == ""


@pytest.mark.asyncio
async def test_a_title_from_a_list_is_told_with_its_name(db_session, make_user):
    user = await make_user("list_fan", role="viewer")
    await _list_with(db_session, user.id, 200)
    await _indexed(db_session, 199)  # Something to mark, so 200 reads as new.
    await _caught_up(db_session)
    landed = await _indexed(db_session, 200, title="Test Movie 200")

    assert await lib.announce_library_arrivals(db_session) == 1

    rows = await _bell(db_session, user.id, NOTIF_LIST_ITEM_AVAILABLE)
    assert len(rows) == 1
    assert rows[0].payload == {"tmdb_id": 200, "media_type": "movie", "title": "Test Movie 200"}
    assert await get_setting(db_session, LIBRARY_SEEN_INDEX_SETTING) == str(landed)


@pytest.mark.asyncio
async def test_the_member_who_put_the_title_there_is_told_too(db_session, make_user):
    """On a shared list, the contributor who added the title is the one
    waiting for it, and the owner keeps the list."""
    owner = await make_user("owner_fan", role="viewer")
    contributor = await make_user("contributor_fan", role="viewer")
    await _list_with(db_session, owner.id, 300, added_by=contributor.id, privacy="collaborative")
    await _indexed(db_session, 299)
    await _caught_up(db_session)
    await _indexed(db_session, 300)

    assert await lib.announce_library_arrivals(db_session) == 2

    assert len(await _bell(db_session, owner.id, NOTIF_LIST_ITEM_AVAILABLE)) == 1
    assert len(await _bell(db_session, contributor.id, NOTIF_LIST_ITEM_AVAILABLE)) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(("privacy", "shut_out"), [("private", False), ("collaborative", True)])
async def test_whoever_no_longer_reads_the_list_is_told_nothing_of_it(db_session, make_user, privacy, shut_out):
    owner = await make_user("owner_fan", role="viewer")
    former = await make_user("former_fan", role="viewer")
    shelf = await _list_with(db_session, owner.id, 300, added_by=former.id, privacy=privacy)
    db_session.add(UserListContributor(list_id=shelf.id, user_id=former.id, muted=shut_out))
    await _indexed(db_session, 299)
    await _caught_up(db_session)
    await _indexed(db_session, 300)

    assert await lib.announce_library_arrivals(db_session) == 1

    assert len(await _bell(db_session, owner.id, NOTIF_LIST_ITEM_AVAILABLE)) == 1
    assert await _bell(db_session, former.id, NOTIF_LIST_ITEM_AVAILABLE) == []


@pytest.mark.asyncio
async def test_several_titles_at_once_are_told_in_one_line(db_session, make_user):
    """A batch add must not fill a bell with one row per title."""
    user = await make_user("batch_fan", role="viewer")
    await _list_with(db_session, user.id, 400)
    await _list_with(db_session, user.id, 401)
    await _indexed(db_session, 399)
    await _caught_up(db_session)
    await _indexed(db_session, 400)
    await _indexed(db_session, 401)

    assert await lib.announce_library_arrivals(db_session) == 1

    rows = await _bell(db_session, user.id, NOTIF_LIST_ITEM_AVAILABLE)
    assert len(rows) == 1
    assert rows[0].payload == {"count": 2}


@pytest.mark.asyncio
async def test_a_title_is_told_once_and_the_next_pass_says_nothing(db_session, make_user):
    user = await make_user("once_fan", role="viewer")
    await _list_with(db_session, user.id, 500)
    await _indexed(db_session, 499)
    await _caught_up(db_session)
    await _indexed(db_session, 500)

    assert await lib.announce_library_arrivals(db_session) == 1
    assert await lib.announce_library_arrivals(db_session) == 0

    assert len(await _bell(db_session, user.id, NOTIF_LIST_ITEM_AVAILABLE)) == 1


@pytest.mark.asyncio
async def test_a_member_who_turned_the_line_off_hears_nothing(db_session, make_user):
    user = await make_user("quiet_list_fan", role="viewer")
    db_session.add(UserNotificationSettings(
        user_id=user.id, situations={NOTIF_LIST_ITEM_AVAILABLE: False},
    ))
    await _list_with(db_session, user.id, 600)
    await _indexed(db_session, 599)
    await _caught_up(db_session)
    await _indexed(db_session, 600)

    assert await lib.announce_library_arrivals(db_session) == 0
    assert await _bell(db_session, user.id, NOTIF_LIST_ITEM_AVAILABLE) == []


@pytest.mark.asyncio
async def test_a_deactivated_account_is_not_told(db_session, make_user):
    user = await make_user("gone_fan", role="viewer")
    await _list_with(db_session, user.id, 700)
    await _indexed(db_session, 699)
    await _caught_up(db_session)
    await _indexed(db_session, 700)
    (await db_session.execute(
        select(User).where(User.id == user.id)
    )).scalar_one().is_active = False
    await db_session.commit()

    assert await lib.announce_library_arrivals(db_session) == 0
    assert await _bell(db_session, user.id, NOTIF_LIST_ITEM_AVAILABLE) == []


@pytest.mark.asyncio
async def test_a_deleted_list_tells_nobody(db_session, make_user):
    user = await make_user("deleted_list_fan", role="viewer")
    await _list_with(db_session, user.id, 750, deleted=True)
    await _indexed(db_session, 749)
    await _caught_up(db_session)
    await _indexed(db_session, 750)

    assert await lib.announce_library_arrivals(db_session) == 0
    assert await _bell(db_session, user.id, NOTIF_LIST_ITEM_AVAILABLE) == []


@pytest.mark.asyncio
async def test_a_series_sharing_a_movie_id_is_not_mistaken_for_it(db_session, make_user):
    """TMDB numbers movies and series apart: a series indexed under the id of
    a movie in a list must not read as that movie arriving."""
    user = await make_user("type_list_fan", role="viewer")
    await _list_with(db_session, user.id, 800, media_type="movie")
    await _indexed(db_session, 799)
    await _caught_up(db_session)
    await _indexed(db_session, 800, media_type="tv")

    assert await lib.announce_library_arrivals(db_session) == 0
    assert await _bell(db_session, user.id, NOTIF_LIST_ITEM_AVAILABLE) == []


@pytest.mark.asyncio
async def test_a_genre_arrival_is_counted_once_for_the_pass(
    db_session, make_user, monkeypatch,
):
    """A member who likes Action gets the number, not one row per title."""
    user = await make_user("genre_fan", role="viewer")
    await _likes(db_session, user, ACTION)
    await _indexed(db_session, 899)
    await _caught_up(db_session)
    for tmdb_id in (900, 901, 902):
        await _indexed(db_session, tmdb_id)
    _genres(monkeypatch, {900: [ACTION], 901: [ACTION, COMEDY], 902: [COMEDY]})

    assert await lib.announce_library_arrivals(db_session) == 1

    rows = await _bell(db_session, user.id, NOTIF_FAVORITE_GENRE_ADDED)
    assert [row.payload for row in rows] == [{"count": 2}]


@pytest.mark.asyncio
async def test_a_genre_nobody_declared_tells_nobody(db_session, make_user, monkeypatch):
    user = await make_user("plain_fan", role="viewer")
    await _indexed(db_session, 949)
    await _caught_up(db_session)
    await _indexed(db_session, 950)
    _genres(monkeypatch, {950: [ACTION]})

    assert await lib.announce_library_arrivals(db_session) == 0
    assert await _bell(db_session, user.id, NOTIF_FAVORITE_GENRE_ADDED) == []


@pytest.mark.asyncio
async def test_a_title_told_by_a_list_is_not_counted_again_for_its_genre(
    db_session, make_user, monkeypatch,
):
    """One arrival, one notification: the list line is the precise one."""
    user = await make_user("both_fan", role="viewer")
    await _likes(db_session, user, ACTION)
    await _list_with(db_session, user.id, 1000)
    await _indexed(db_session, 999)
    await _caught_up(db_session)
    await _indexed(db_session, 1000)
    _genres(monkeypatch, {1000: [ACTION]})

    assert await lib.announce_library_arrivals(db_session) == 1

    assert len(await _bell(db_session, user.id, NOTIF_LIST_ITEM_AVAILABLE)) == 1
    assert await _bell(db_session, user.id, NOTIF_FAVORITE_GENRE_ADDED) == []


@pytest.mark.asyncio
async def test_a_list_line_turned_off_still_leaves_the_genre_line_intact(
    db_session, make_user, monkeypatch,
):
    """Nothing was said by the list, so the genre count still owes the title."""
    user = await make_user("half_quiet_fan", role="viewer")
    await _likes(db_session, user, ACTION)
    stored = (await db_session.execute(
        select(UserNotificationSettings).where(UserNotificationSettings.user_id == user.id)
    )).scalar_one()
    stored.situations = {
        NOTIF_FAVORITE_GENRE_ADDED: True, NOTIF_LIST_ITEM_AVAILABLE: False,
    }
    await _list_with(db_session, user.id, 1100)
    await _indexed(db_session, 1099)
    await _caught_up(db_session)
    await _indexed(db_session, 1100)
    _genres(monkeypatch, {1100: [ACTION]})

    assert await lib.announce_library_arrivals(db_session) == 1

    assert await _bell(db_session, user.id, NOTIF_LIST_ITEM_AVAILABLE) == []
    assert [r.payload for r in await _bell(db_session, user.id, NOTIF_FAVORITE_GENRE_ADDED)] == [
        {"count": 1}
    ]


@pytest.mark.asyncio
async def test_a_title_tmdb_says_nothing_about_is_left_out(
    db_session, make_user, monkeypatch,
):
    user = await make_user("unknown_genre_fan", role="viewer")
    await _likes(db_session, user, ACTION)
    await _indexed(db_session, 1199)
    await _caught_up(db_session)
    await _indexed(db_session, 1200)
    _genres(monkeypatch, {})

    assert await lib.announce_library_arrivals(db_session) == 0
    assert await _bell(db_session, user.id, NOTIF_FAVORITE_GENRE_ADDED) == []


@pytest.mark.asyncio
async def test_a_backlog_is_worked_through_a_batch_at_a_time(
    db_session, make_user, monkeypatch,
):
    """An instance back from a long stop must not ask TMDB about a whole
    library in one pass: the mark stops at the last title it looked at."""
    user = await make_user("backlog_list_fan", role="viewer")
    await _indexed(db_session, 1299)
    await _caught_up(db_session)
    monkeypatch.setattr(lib, "MAX_TITLES_PER_PASS", 1)
    await _list_with(db_session, user.id, 1300)
    await _list_with(db_session, user.id, 1301)
    first = await _indexed(db_session, 1300)
    second = await _indexed(db_session, 1301)

    assert await lib.announce_library_arrivals(db_session) == 1
    assert await get_setting(db_session, LIBRARY_SEEN_INDEX_SETTING) == str(first)

    assert await lib.announce_library_arrivals(db_session) == 1
    assert await get_setting(db_session, LIBRARY_SEEN_INDEX_SETTING) == str(second)
    assert [r.payload["tmdb_id"] for r in await _bell(
        db_session, user.id, NOTIF_LIST_ITEM_AVAILABLE,
    )] == [1300, 1301]


@pytest.mark.asyncio
async def test_a_mark_left_by_an_older_version_is_read_as_none(db_session):
    """Whatever is stored, an unreadable mark means "never swept"."""
    await set_setting(db_session, LIBRARY_SEEN_INDEX_SETTING, "not-a-number")
    newest = await _indexed(db_session, 1400)

    assert await lib.announce_library_arrivals(db_session) == 0
    assert await get_setting(db_session, LIBRARY_SEEN_INDEX_SETTING) == str(newest)


@pytest.mark.asyncio
async def test_the_scheduled_task_reports_what_it_told(monkeypatch):
    defn = TASK_DEFINITIONS["library_notifications"]
    assert defn["default_on"] is True
    assert defn["handler"] is _handler_library_notifications

    async def fake_sweep(_db):
        return 4

    monkeypatch.setattr(lib, "announce_library_arrivals", fake_sweep)
    monkeypatch.setattr("services.portal.follows.announce_new_episodes", fake_sweep)
    assert await _handler_library_notifications(None) == {"told": 4, "episodes": 4}


@pytest.mark.asyncio
@pytest.mark.parametrize("landed, told", [(3, 1), (4, 0)])
async def test_a_library_read_whole_at_last_is_no_arrival(db_session, make_user, monkeypatch, landed, told):
    """Told batch after batch, it would ring every five minutes for days."""
    monkeypatch.setattr(lib, "MAX_TITLES_WAITING", 3)
    user = await make_user("large_library_fan", role="viewer")
    await _list_with(db_session, user.id, 900)
    await _indexed(db_session, 899)
    await _caught_up(db_session)
    newest = [await _indexed(db_session, 900 + rank) for rank in range(landed)][-1]

    assert await lib.announce_library_arrivals(db_session) == told

    assert len(await _bell(db_session, user.id, NOTIF_LIST_ITEM_AVAILABLE)) == told
    assert await get_setting(db_session, LIBRARY_SEEN_INDEX_SETTING) == str(newest)


@pytest.mark.asyncio
async def test_a_library_read_whole_at_last_still_brings_the_film_somebody_waits_for(db_session, make_user, monkeypatch):
    monkeypatch.setattr(lib, "MAX_TITLES_WAITING", 3)
    user = await make_user("large_library_fan", role="viewer")
    await _list_with(db_session, user.id, 900)
    await _indexed(db_session, 899)
    await _caught_up(db_session)
    await waits_for(db_session, user.id, 902)
    for rank in range(4):
        await _indexed(db_session, 900 + rank)

    assert await lib.announce_library_arrivals(db_session) == 1

    assert len(await _bell(db_session, user.id, NOTIF_AWAITED_FILM)) == 1
    assert await _bell(db_session, user.id, NOTIF_LIST_ITEM_AVAILABLE) == []
