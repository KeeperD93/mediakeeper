"""TMDB numbers movies and series apart: a request for one says nothing of the other that bears its number."""
import pytest

from models.portal.request import MediaRequest
from services.portal.mk_events_marathon import compute_marathon_progress
from tests._portal_profile_helpers import PORTAL_COOKIE, make_portal_user, portal_token
from tests.test_marathon_progress import (
    TICKS,
    _accept_and_seat,
    _index_tmdb,
    _make_event,
    _record_playback,
)

ROUTE = "/api/portal/requests/batch-status"
MOVIE, SERIES = ({"media_type": kind, "tmdb_id": 12345} for kind in ("movie", "tv"))


async def _statuses(client, db, *requested: tuple[str, str]) -> dict[str, str]:
    """What a member is told of the movie and of the series, once these are requested."""
    alice, _ = await make_portal_user(db, username="alice")
    db.add_all([
        MediaRequest(user_id=alice.id, tmdb_id=12345, media_type=kind, title="Test Title", status=status)
        for kind, status in requested
    ])
    await db.commit()
    client.cookies.set(PORTAL_COOKIE, portal_token("alice"))
    answer = await client.post(ROUTE, json={"items": [MOVIE, SERIES]})
    assert answer.status_code == 200, answer.text
    return {title: entry["status"] for title, entry in answer.json()["results"].items()}


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["movie", "tv"])
async def test_only_the_title_requested_is_said_to_be(client, db_session, kind):
    assert await _statuses(client, db_session, (kind, "pending")) == {f"{kind}:12345": "pending"}


@pytest.mark.asyncio
async def test_each_keeps_its_own_status(client, db_session):
    assert await _statuses(client, db_session, ("movie", "approved"), ("tv", "rejected")) == {
        "movie:12345": "approved", "tv:12345": "rejected",
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("body", [
    {"items": [{"tmdb_id": 12345}]},
    {"items": [{"media_type": "person", "tmdb_id": 12345}]},
    {"tmdb_ids": [12345]},
])
async def test_a_number_without_its_kind_is_refused(client, db_session, body):
    await make_portal_user(db_session, username="alice")
    client.cookies.set(PORTAL_COOKIE, portal_token("alice"))
    assert (await client.post(ROUTE, json=body)).status_code == 422


@pytest.mark.asyncio
async def test_a_movie_night_does_not_take_the_movie_for_the_series(db_session):
    """Both of one number: the movie seen during the evening moves the bar of the movie alone."""
    alice, _ = await make_portal_user(db_session, username="alice")
    event = await _make_event(db_session, creator=alice, tmdb_items=[
        {**SERIES, "title": "Test Series"}, {**MOVIE, "title": "Test Movie"},
    ])
    invitation = await _accept_and_seat(db_session, event=event, user=alice, seat=0)
    await _index_tmdb(db_session, emby_item_id="emby-movie", tmdb_id=12345)
    await _record_playback(
        db_session, user=alice, emby_item_id="emby-movie", position_ticks=5400 * TICKS, duration_ticks=6000 * TICKS,
    )

    async def ratio() -> float:
        progress = await compute_marathon_progress(db_session, event.id, alice.id)
        return progress["participants"][0]["ratio"]

    assert await ratio() == 0
    invitation.user_step = 1
    await db_session.commit()
    assert await ratio() == 0.9
