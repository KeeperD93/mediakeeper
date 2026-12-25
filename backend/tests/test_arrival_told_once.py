"""One arrival, one line in the bell: the request speaks first, then the follow or the reminder, then a list, then a genre."""
import itertools
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import update

from constants.requests import REQUEST_APPROVED, REQUEST_AVAILABLE
from models.portal.event import MKNotification
from models.portal.notification_settings import UserNotificationSettings
from models.portal.profile import UserProfile
from models.portal.request import MediaRequest
from models.portal.social import UserList, UserListItem
from services.portal import library_notifications, requests_fulfill
from services.portal.follows import announce_new_episodes
from services.portal.follows._episodes import account_for
from services.portal.library_notifications import announce_library_arrivals
from tests._follows_helpers import (
    FILM,
    HOUR,
    READ_AT,
    SHOW,
    episodes_land,
    follows,
    in_library,
    library_read,
    told,
    waits_for,
)

DRAMA = 18
KINDS = pytest.mark.parametrize("kind", ["movie", "tv"])


@pytest.fixture(autouse=True)
def _tmdb_and_emby(monkeypatch):
    """Every title is a drama, and a series asked for is complete as soon as it lands."""
    def always(answer):
        async def ask(*_args, **_kwargs):
            return answer
        return ask

    monkeypatch.setattr(library_notifications, "genre_ids_of", always([DRAMA]))
    monkeypatch.setattr(requests_fulfill, "_series_ready", always(True))
    monkeypatch.setattr(requests_fulfill, "safe_check_all_achievements", always(None))


async def _caught_up(db) -> None:
    await library_read(db, READ_AT - HOUR)
    await in_library(db, 1)
    await announce_library_arrivals(db)
    await account_for(db, SHOW)


async def _asks(db, user_id: int, kind: str, status: str = REQUEST_APPROVED) -> None:
    tmdb_id = FILM if kind == "movie" else SHOW
    db.add(MediaRequest(user_id=user_id, tmdb_id=tmdb_id, media_type=kind, title="Test Title", status=status))
    await db.commit()


async def _lists(db, user_id: int, kind: str) -> None:
    shelf = UserList(user_id=user_id, name="Test List")
    db.add(shelf)
    await db.flush()
    db.add(UserListItem(
        list_id=shelf.id, tmdb_id=FILM if kind == "movie" else SHOW, media_type=kind, title="Test Title", added_by_user_id=user_id,
    ))
    await db.commit()


async def _likes_dramas(db, user_id: int) -> None:
    db.add(UserNotificationSettings(user_id=user_id, situations={"favorite_genre_added": True}))
    await db.execute(update(UserProfile).where(UserProfile.user_id == user_id).values(favorite_genres=[DRAMA]))
    await db.commit()


async def _lands(db, kind: str) -> None:
    if kind == "movie":
        await in_library(db, FILM)
        return
    await in_library(db, SHOW, "tv")
    await episodes_land(db, SHOW, 1, *range(1, 11))


@KINDS
@pytest.mark.parametrize("request_first", [True, False])
async def test_every_mix_gets_one_line(db_session, make_user, kind, request_first):
    await _caught_up(db_session)
    members = {}
    for mix in itertools.product([False, True], repeat=4):
        asked, awaited, listed, genre = mix
        user = await make_user("member" + "".join("01"[one] for one in mix), role="viewer")
        members[mix] = user.id
        if asked:
            await _asks(db_session, user.id, kind)
        if awaited:
            await (waits_for if kind == "movie" else follows)(db_session, user.id)
        if listed:
            await _lists(db_session, user.id, kind)
        if genre:
            await _likes_dramas(db_session, user.id)

    await _lands(db_session, kind)
    passes = [requests_fulfill.fulfill_open_requests, announce_library_arrivals]
    for tell in passes if request_first else reversed(passes):
        await tell(db_session)
    # The bell is read at the time of the pass that found the episodes.
    await db_session.execute(update(MKNotification).values(created_at=READ_AT))
    await db_session.commit()
    await announce_new_episodes(db_session)

    assert {mix: len(await told(db_session, user_id)) for mix, user_id in members.items()} == {
        mix: int(any(mix)) for mix in members
    }


@KINDS
async def test_a_member_who_turned_the_requests_off_hears_of_their_list(db_session, make_user, kind):
    await _caught_up(db_session)
    user = await make_user("alice", role="viewer")
    db_session.add(UserNotificationSettings(user_id=user.id, situations={"request_available": False}))
    await _asks(db_session, user.id, kind)
    await _lists(db_session, user.id, kind)

    await _lands(db_session, kind)
    await announce_library_arrivals(db_session)

    assert [line for line, _ in await told(db_session, user.id)] == ["list_item_available"]


async def test_a_title_that_comes_back_is_told_by_the_list(db_session, make_user):
    """Its request was served long ago, and says nothing this time."""
    await _caught_up(db_session)
    user = await make_user("alice", role="viewer")
    await _asks(db_session, user.id, "movie", REQUEST_AVAILABLE)
    await _lists(db_session, user.id, "movie")
    db_session.add(MKNotification(
        user_id=user.id, type="request_available", payload={"tmdb_id": FILM, "media_type": "movie"},
        created_at=datetime.now(UTC) - timedelta(days=30),
    ))
    await db_session.commit()

    await _lands(db_session, "movie")
    await announce_library_arrivals(db_session)

    assert "list_item_available" in [line for line, _ in await told(db_session, user.id)]
