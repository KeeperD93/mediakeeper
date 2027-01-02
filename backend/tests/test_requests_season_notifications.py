"""A season of a requested series landing in the library is told on its own.

``fulfill_open_requests`` only flips a request once everything it asked for is
there; a series asked for in full stays open for months. The sweep therefore
tells the requester about each requested season Emby comes to hold in full,
while the request itself stays open, and remembers which ones it has said.
"""
from __future__ import annotations

import pytest
from sqlalchemy import select

from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.event import MKNotification
from models.portal.notification_settings import UserNotificationSettings
from models.portal.request import MediaRequest
from services.portal import requests_fulfill as fulfill
from services.watchlist_scanner._emby import EmbyUnavailable

AIRED = "2020-01-01"
UPCOMING = "2999-01-01"


async def _series_request(db, user_id: int | None, tmdb_id: int, seasons: list | None):
    req = MediaRequest(
        user_id=user_id, tmdb_id=tmdb_id, media_type="tv",
        title=f"Test Show {tmdb_id}", status="approved", requested_seasons=seasons,
    )
    db.add(req)
    db.add(EmbyTmdbIndex(emby_item_id=f"emby-{tmdb_id}", tmdb_id=tmdb_id, media_type="tv"))
    await db.commit()
    return req


def _library(
    monkeypatch, *, seasons: dict[int, list[tuple[int, str | None]]],
    present: set[tuple[int, int]], emby_down: bool = False,
) -> None:
    """Fake TMDB (season -> [(episode, air date)]) and what Emby holds."""
    async def tmdb_series(_db, _tmdb_id, **_how):
        return {
            "status": "Returning Series",
            "seasons": [{"season_number": n} for n in (0, *seasons)],
        }

    async def tmdb_season(_db, _tmdb_id, number, **_how):
        episodes = seasons.get(number)
        if episodes is None:
            return None
        return {"episodes": [{"episode_number": n, "air_date": d} for n, d in episodes]}

    async def emby_episodes(_db, _series_id, *, present_only=False, strict=False):
        # Answers like the real one: an outage is silence unless the caller
        # asked to be told about it.
        if emby_down:
            if strict:
                raise EmbyUnavailable("emby_unreachable")
            return {}
        return {key: [] for key in present}

    async def get_ignored(_db):
        return []

    monkeypatch.setattr(fulfill, "_tmdb_series", tmdb_series)
    monkeypatch.setattr(fulfill, "_tmdb_season", tmdb_season)
    monkeypatch.setattr(fulfill, "_get_emby_episodes", emby_episodes)
    monkeypatch.setattr(fulfill, "get_ignored", get_ignored)


def _aired(*numbers: int) -> list[tuple[int, str]]:
    return [(n, AIRED) for n in numbers]


async def _announced_seasons(db, req_id: int) -> list[int] | None:
    return (await db.execute(
        select(MediaRequest.notified_seasons).where(MediaRequest.id == req_id)
    )).scalar_one()


async def _bell(db, user_id: int, kind: str) -> list[MKNotification]:
    return list((await db.execute(
        select(MKNotification)
        .where(MKNotification.user_id == user_id, MKNotification.type == kind)
        .order_by(MKNotification.id)
    )).scalars().all())


# Two seasons asked for, the second still airing: the request cannot be served
# as a whole, which is the only state where a season is news of its own.
TWO_SEASONS = [{"season": 1, "episodes": "all"}, {"season": 2, "episodes": "all"}]
SEASON_ONE_DONE_TWO_AIRING = {1: _aired(1, 2), 2: [(1, AIRED), (2, UPCOMING)]}


@pytest.mark.asyncio
async def test_a_season_that_lands_is_announced_while_the_request_stays_open(
    db_session, make_user, monkeypatch,
):
    user = await make_user("season_fan", role="viewer")
    req = await _series_request(db_session, user.id, 9100, TWO_SEASONS)

    # First pass: nothing of season one is there yet, so there is nothing to
    # write down either.
    _library(monkeypatch, seasons=SEASON_ONE_DONE_TWO_AIRING, present=set())
    await fulfill.fulfill_open_requests(db_session)
    assert await _announced_seasons(db_session, req.id) == []

    _library(monkeypatch, seasons=SEASON_ONE_DONE_TWO_AIRING, present={(1, 1), (1, 2)})
    await fulfill.fulfill_open_requests(db_session)

    rows = await _bell(db_session, user.id, "request_season_available")
    assert [row.payload["season"] for row in rows] == [1]
    assert rows[0].payload["title"] == "Test Show 9100"
    assert rows[0].payload["tmdb_id"] == 9100
    assert rows[0].payload["request_id"] == req.id
    assert await _announced_seasons(db_session, req.id) == [1]
    # The request itself is still waiting for its second season.
    assert (await db_session.execute(
        select(MediaRequest.status).where(MediaRequest.id == req.id)
    )).scalar_one() == "approved"


@pytest.mark.asyncio
async def test_the_first_look_writes_down_what_is_already_there_without_a_word(
    db_session, make_user, monkeypatch,
):
    """A request open since before this shipped must not empty its whole run
    of seasons into one bell."""
    user = await make_user("backlog_fan", role="viewer")
    req = await _series_request(db_session, user.id, 9200, TWO_SEASONS)

    _library(monkeypatch, seasons=SEASON_ONE_DONE_TWO_AIRING, present={(1, 1), (1, 2)})
    await fulfill.fulfill_open_requests(db_session)

    assert await _bell(db_session, user.id, "request_season_available") == []
    assert await _announced_seasons(db_session, req.id) == [1]


@pytest.mark.asyncio
async def test_a_season_is_never_announced_twice(db_session, make_user, monkeypatch):
    user = await make_user("repeat_season_fan", role="viewer")
    req = await _series_request(db_session, user.id, 9300, TWO_SEASONS)

    _library(monkeypatch, seasons=SEASON_ONE_DONE_TWO_AIRING, present=set())
    await fulfill.fulfill_open_requests(db_session)
    _library(monkeypatch, seasons=SEASON_ONE_DONE_TWO_AIRING, present={(1, 1), (1, 2)})
    await fulfill.fulfill_open_requests(db_session)
    await fulfill.fulfill_open_requests(db_session)
    await fulfill.fulfill_open_requests(db_session)

    assert len(await _bell(db_session, user.id, "request_season_available")) == 1
    assert await _announced_seasons(db_session, req.id) == [1]


@pytest.mark.asyncio
async def test_a_request_served_in_full_says_available_and_not_its_seasons(
    db_session, make_user, monkeypatch,
):
    """One notification per event: the flip already tells the requester."""
    user = await make_user("whole_fan", role="viewer")
    req = await _series_request(db_session, user.id, 9400, [{"season": 1, "episodes": "all"}])

    _library(monkeypatch, seasons={1: _aired(1, 2)}, present={(1, 1), (1, 2)})
    assert await fulfill.fulfill_open_requests(db_session) == 1

    assert await _bell(db_session, user.id, "request_season_available") == []
    assert len(await _bell(db_session, user.id, "request_available")) == 1
    assert await _announced_seasons(db_session, req.id) is None


@pytest.mark.asyncio
async def test_a_silent_tmdb_writes_nothing_down(db_session, make_user, monkeypatch):
    """An outage must not read as an empty library: writing "no season is
    there" would announce the whole run as soon as TMDB answers again."""
    user = await make_user("tmdb_down_fan", role="viewer")
    req = await _series_request(db_session, user.id, 9500, TWO_SEASONS)
    _library(monkeypatch, seasons=SEASON_ONE_DONE_TWO_AIRING, present={(1, 1), (1, 2)})

    async def no_tmdb(_db, _tmdb_id, **_how):
        return None

    monkeypatch.setattr(fulfill, "_tmdb_series", no_tmdb)
    await fulfill.fulfill_open_requests(db_session)

    assert await _announced_seasons(db_session, req.id) is None
    assert await _bell(db_session, user.id, "request_season_available") == []


@pytest.mark.asyncio
async def test_a_season_tmdb_cannot_answer_for_settles_nothing(
    db_session, make_user, monkeypatch,
):
    """One unreadable season leaves the whole request unknown: counting it as
    holding no episode would serve the request on its other seasons alone."""
    user = await make_user("missing_season_fan", role="viewer")
    req = await _series_request(db_session, user.id, 9550, TWO_SEASONS)

    # TMDB answers for season one and knows nothing of season two.
    _library(monkeypatch, seasons={1: _aired(1, 2)}, present={(1, 1), (1, 2)})
    assert await fulfill.fulfill_open_requests(db_session) == 0

    assert await _announced_seasons(db_session, req.id) is None
    assert await _bell(db_session, user.id, "request_season_available") == []
    assert (await db_session.execute(
        select(MediaRequest.status).where(MediaRequest.id == req.id)
    )).scalar_one() == "approved"


@pytest.mark.asyncio
async def test_a_silent_emby_writes_nothing_down(db_session, make_user, monkeypatch):
    user = await make_user("emby_down_fan", role="viewer")
    req = await _series_request(db_session, user.id, 9600, TWO_SEASONS)

    _library(
        monkeypatch, seasons=SEASON_ONE_DONE_TWO_AIRING,
        present={(1, 1), (1, 2)}, emby_down=True,
    )
    await fulfill.fulfill_open_requests(db_session)

    assert await _announced_seasons(db_session, req.id) is None
    assert await _bell(db_session, user.id, "request_season_available") == []


@pytest.mark.asyncio
async def test_a_member_who_turned_the_line_off_hears_nothing_of_it(
    db_session, make_user, monkeypatch,
):
    """The season is still written down: turning a line off means silence, not
    a backlog waiting to be let out."""
    user = await make_user("quiet_fan", role="viewer")
    db_session.add(UserNotificationSettings(
        user_id=user.id, situations={"request_season_available": False},
    ))
    req = await _series_request(db_session, user.id, 9700, TWO_SEASONS)

    _library(monkeypatch, seasons=SEASON_ONE_DONE_TWO_AIRING, present=set())
    await fulfill.fulfill_open_requests(db_session)
    _library(monkeypatch, seasons=SEASON_ONE_DONE_TWO_AIRING, present={(1, 1), (1, 2)})
    await fulfill.fulfill_open_requests(db_session)

    assert await _bell(db_session, user.id, "request_season_available") == []
    assert await _announced_seasons(db_session, req.id) == [1]


@pytest.mark.asyncio
async def test_a_purged_requester_records_the_season_without_a_bell(
    db_session, monkeypatch,
):
    req = await _series_request(db_session, None, 9800, TWO_SEASONS)

    _library(monkeypatch, seasons=SEASON_ONE_DONE_TWO_AIRING, present={(1, 1), (1, 2)})
    await fulfill.fulfill_open_requests(db_session)

    assert (await db_session.execute(select(MKNotification))).scalars().all() == []
    assert await _announced_seasons(db_session, req.id) == [1]
