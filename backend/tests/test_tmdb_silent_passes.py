"""TMDB that takes the question and never answers: each title waited for it in turn, hours of it on a large
library, and every other task of the queue behind.

The passes stop after a few silences in a row, keep what was known, and go on once it answers again.
"""
import asyncio
import json
from collections import Counter
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from sqlalchemy import func, select

from constants.tmdb_status import SILENCES_BEFORE_STOPPING
from constants.watchlist import SCAN_RESULTS_KEY
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.request import MediaRequest
from services.portal import requests_fulfill
from services.portal.emby_index import _enrich, _match, _sync, sync_emby_tmdb_index
from services.settings import set_watchlist_data
from services.watchlist_scanner import (
    TmdbSilent,
    _analyze,
    _state,
    _tmdb,
    full_scan,
    incremental_scan,
)
from services.watchlist_scanner import scan as scan_mod
from tests._trophy_inventory_helpers import held_episode, shelve

MANY = 40
SILENT = httpx.ReadTimeout("no answer")


@pytest.fixture(autouse=True)
def _nothing_remembered():
    def forget():
        for memory in (_sync._unanswered, _analyze._unanswered, requests_fulfill._unanswered,
                       _tmdb._tmdb_series_cache, _tmdb._tmdb_season_cache):
            memory.clear()
        _state.set_cache(None)
        _state.finish_scan()

    forget()
    yield
    forget()


@pytest.fixture
def tmdb(monkeypatch):
    """``silent``: about which paths it says nothing; ``says``: what it answers to the others."""
    tmdb = SimpleNamespace(asked=[], silent=lambda _asked: True, says=lambda _asked: {}, refuses=Counter(), waited=[])
    takes_a_moment = asyncio.sleep

    async def get(url, params=None, **_kwargs):
        about = url.split("/3", 1)[1] + (f"?{params['query']}" if params and "query" in params else "")
        tmdb.asked.append(about)
        await takes_a_moment(0.005)
        if tmdb.refuses[about]:
            tmdb.refuses[about] -= 1
            return SimpleNamespace(status_code=429, headers={"Retry-After": "2"})
        if tmdb.silent(about):
            raise SILENT
        answer = tmdb.says(about)
        return SimpleNamespace(status_code=answer if isinstance(answer, int) else 200, json=lambda: answer, headers={})

    async def sleep(seconds):
        tmdb.waited.append(seconds)

    client = SimpleNamespace(get=get)
    for module in (_match, _enrich, _tmdb):
        monkeypatch.setattr(module, "get_external_client", lambda: client)
        monkeypatch.setattr(module.asyncio, "sleep", sleep)
    tmdb.key = AsyncMock(return_value="key")
    for module in (_sync, _tmdb, scan_mod):
        monkeypatch.setattr(module, "_get_tmdb_key", tmdb.key)
    return tmdb


# The index of the library


def _found(about: str) -> dict:
    """The film of this name, by its number at the end of it."""
    title = about.partition("?")[2]
    return {"results": [{"id": int(title.split()[-1]), "title": title}]} if title else {}


@pytest.fixture
def library(monkeypatch):
    """Films the media server gives no number of, but for the last one."""
    films = [{"Id": f"film-{n}", "Name": f"Test Movie {n}", "ProviderIds": {}} for n in range(1, MANY + 1)]
    films.append({"Id": "numbered", "Name": "Test Movie", "ProviderIds": {"Tmdb": "999"}})

    async def get(_url, params, headers):
        items = films if params["IncludeItemTypes"] == "Movie" and params["StartIndex"] == "0" else []
        return SimpleNamespace(status_code=200, json=lambda: {"Items": items, "TotalRecordCount": len(items)})

    monkeypatch.setattr(_sync, "get_internal_client", lambda: SimpleNamespace(get=get))
    monkeypatch.setattr(_sync, "get_active_media_source", AsyncMock(
        return_value={"source": "emby", "url": "http://emby.test", "api_key": "k"},
    ))
    return films


async def _indexed(db) -> set[str]:
    return set(await db.scalars(select(EmbyTmdbIndex.emby_item_id)))


@pytest.mark.parametrize("recent_limit", [None, 50])
async def test_the_index_stops_asking_a_silent_tmdb_and_loses_nothing(db_session, library, tmdb, recent_limit):
    db_session.add(EmbyTmdbIndex(emby_item_id="film-30", tmdb_id=30, media_type="movie", title="Test Movie 30"))
    await db_session.commit()

    result = await sync_emby_tmdb_index(db_session, recent_limit=recent_limit)

    # Then a few more, at the full scan, about what it adds to the titles it holds.
    assert len([about for about in tmdb.asked if "/search/" in about]) == SILENCES_BEFORE_STOPPING
    assert len(tmdb.asked) <= 2 * SILENCES_BEFORE_STOPPING
    assert await _indexed(db_session) == {"film-30", "numbered"}
    assert (result["synced"], result["purged"]) == (1, 0)

    tmdb.silent, tmdb.says = lambda _about: False, _found
    assert (await sync_emby_tmdb_index(db_session))["synced"] == MANY + 1


async def test_titles_that_never_get_an_answer_do_not_keep_the_others_waiting(db_session, library, tmdb):
    hopeless = {f"/search/movie?Test Movie {n}" for n in range(1, SILENCES_BEFORE_STOPPING + 1)}
    tmdb.silent, tmdb.says = hopeless.__contains__, _found
    await sync_emby_tmdb_index(db_session)
    await sync_emby_tmdb_index(db_session)
    assert len(await _indexed(db_session)) == MANY + 1 - len(hopeless)
    # Nor what TMDB says of the titles that are known.
    enriched = select(func.count()).where(EmbyTmdbIndex.enriched_at.is_not(None))
    assert await db_session.scalar(enriched) == MANY + 1 - len(hopeless)


@pytest.mark.parametrize("answer", [{}, 404, 422])
async def test_a_title_tmdb_does_not_know_is_no_silence(db_session, library, tmdb, answer):
    tmdb.silent, tmdb.says = lambda _about: False, lambda _about: answer
    await sync_emby_tmdb_index(db_session, recent_limit=50)
    assert len(tmdb.asked) == MANY


async def test_a_tmdb_asked_too_fast_is_waited_for(db_session, library, tmdb):
    tmdb.silent, tmdb.says = lambda _about: False, _found
    tmdb.refuses.update({f"/search/movie?Test Movie {n}": 1 for n in range(1, 11)})
    assert (await sync_emby_tmdb_index(db_session, recent_limit=50))["synced"] == MANY + 1
    assert tmdb.waited == [2] * 10


# The scan of the series


def _series(about: str) -> dict:
    if "/season/" in about:
        return {"episodes": [{"episode_number": 1, "air_date": "2040-01-01"}]}
    return {"name": "Test Series", "seasons": [{"season_number": 1}]}


@pytest.fixture
async def watchlist(db_session, monkeypatch):
    """Series that all lack an episode to come, half of them known from the last scan."""
    numbers = range(1, MANY + 1)
    known = [{"tmdb_id": n, "series_id": f"s{n}", "missing_count": 0, "upcoming_count": 1, "seasons": [
        {"season": 1, "episodes": [{"episode": 1, "air_date": "2040-01-01", "status": "upcoming"}]},
    ]} for n in numbers if n % 2]
    await shelve(db_session, *(held_episode(1, series=f"Test Series {n}", tmdb_id=n) for n in numbers))
    await set_watchlist_data(db_session, SCAN_RESULTS_KEY, json.dumps({"series": known, "told_at": 1.0}))
    monkeypatch.setattr(scan_mod, "_get_all_emby_series", AsyncMock(
        side_effect=lambda *_, **__: [{"Id": f"s{n}", "ProviderIds": {"Tmdb": str(n)}} for n in numbers],
    ))
    for module in (scan_mod, _analyze):
        monkeypatch.setattr(module, "_get_emby_episodes", AsyncMock(return_value={}))
    return {one["tmdb_id"] for one in known}


async def _shown(db) -> set[int]:
    return {one["tmdb_id"] for one in (await _state._load_from_db(db))["series"]}


async def test_the_scan_of_the_series_stops_keeps_what_was_known_and_is_to_be_tried_again(db_session, watchlist, tmdb):
    with pytest.raises(TmdbSilent):
        await full_scan(db_session)
    # Four at once: some were asked already when the fifth silence came.
    assert len(tmdb.asked) <= SILENCES_BEFORE_STOPPING + 2 * _analyze._SCAN_CONCURRENCY
    assert await _shown(db_session) == watchlist
    assert not _state.get_scan_status()["running"]

    tmdb.silent, tmdb.says = lambda _about: False, _series
    await full_scan(db_session)
    assert await _shown(db_session) == set(range(1, MANY + 1))


async def test_an_outage_that_lasts_stays_a_failure(db_session, watchlist, tmdb):
    """Silent about all of them by now, TMDB answers about none."""
    for _ in range(MANY):
        with pytest.raises(TmdbSilent):
            await full_scan(db_session)


async def test_without_a_key_the_scan_of_the_series_is_no_failure(db_session, watchlist, tmdb):
    """An installation that has none would see its task in error for ever."""
    tmdb.key.return_value = ""
    await full_scan(db_session)
    assert tmdb.asked == []
    assert await _shown(db_session) == watchlist
    assert _state.get_scan_status()["error"] is None


async def test_a_scan_that_stops_cuts_off_no_series_under_way(db_session, watchlist, tmdb, monkeypatch):
    """They share its session: cut while one reads the database, the connection closed for them all, and
    nothing of what came could be stored."""
    cut_off, asks = [], _analyze._analyze_one

    async def one(db, item):
        try:
            return await asks(db, item)
        except asyncio.CancelledError:
            cut_off.append(item["Id"])
            raise

    monkeypatch.setattr(_analyze, "_analyze_one", one)
    with pytest.raises(TmdbSilent):
        await full_scan(db_session)
    assert cut_off == []


async def test_a_scan_that_asks_too_fast_waits_and_reads_every_series(db_session, watchlist, tmdb):
    """Taken for silences, these refusals would stop it at each try."""
    tmdb.silent, tmdb.says = lambda _about: False, _series
    tmdb.refuses.update({f"/tv/{n}": 1 for n in range(1, MANY + 1)})
    await full_scan(db_session)
    assert await _shown(db_session) == set(range(1, MANY + 1))


async def test_series_that_never_get_an_answer_do_not_stop_every_scan(db_session, watchlist, tmdb):
    hopeless = {f"/tv/{n}" for n in range(1, SILENCES_BEFORE_STOPPING + 1)}
    tmdb.silent, tmdb.says = hopeless.__contains__, _series
    with pytest.raises(TmdbSilent):
        await full_scan(db_session)
    for _ in range(3):  # all the others are told of: it is no failure, and would be one for ever
        await full_scan(db_session)
    assert await _shown(db_session) == watchlist | set(range(SILENCES_BEFORE_STOPPING + 1, MANY + 1))


async def test_the_quick_scan_leaves_the_new_series_for_the_next_one(db_session, watchlist, tmdb):
    await incremental_scan(db_session)
    assert len(tmdb.asked) == SILENCES_BEFORE_STOPPING
    assert await _shown(db_session) == watchlist

    tmdb.silent, tmdb.says = lambda _about: False, _series
    await incremental_scan(db_session)
    assert await _shown(db_session) == set(range(1, MANY + 1))


# The requests


@pytest.fixture
async def requests(db_session, monkeypatch):
    """Series asked for and in the library, then a film."""
    monkeypatch.setattr(requests_fulfill, "safe_check_all_achievements", AsyncMock())
    monkeypatch.setattr(requests_fulfill, "_get_emby_episodes", AsyncMock(return_value={(1, 1): []}))
    kinds = {n: "tv" for n in range(1, MANY + 1)} | {500: "movie"}
    for number, kind in kinds.items():
        db_session.add_all([
            MediaRequest(tmdb_id=number, media_type=kind, title=f"Title {number}", status="pending"),
            EmbyTmdbIndex(emby_item_id=f"emby-{number}", tmdb_id=number, media_type=kind),
        ])
    await db_session.commit()


async def _served(db) -> set[int]:
    return set(await db.scalars(select(MediaRequest.tmdb_id).where(MediaRequest.status == "available")))


def _aired(about: str) -> dict:
    if "/season/" in about:
        return {"episodes": [{"episode_number": 1, "air_date": "2020-01-01"}]}
    return {"status": "Ended", "seasons": [{"season_number": 1}]}


async def test_the_requests_stop_asking_a_silent_tmdb_and_the_films_are_served(db_session, requests, tmdb):
    await requests_fulfill.fulfill_open_requests(db_session)
    assert len(tmdb.asked) == SILENCES_BEFORE_STOPPING
    assert await _served(db_session) == {500}

    hopeless = {f"/tv/{n}" for n in range(1, SILENCES_BEFORE_STOPPING + 1)}
    tmdb.silent, tmdb.says = hopeless.__contains__, _aired
    await requests_fulfill.fulfill_open_requests(db_session)
    assert await _served(db_session) == {500, *range(SILENCES_BEFORE_STOPPING + 1, MANY + 1)}
