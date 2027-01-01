"""What the admin looks at before a recalculation: line by line, whether it would see everything (fictitious data)."""
from datetime import UTC, datetime, timedelta

import pytest

from constants.full_recalc import RECALC_AWAITED_KEY
from constants.libraries import SETTLED_READINGS
from models.playback_stats import LibraryCache, PlaybackSession
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.removed_title import RemovedTitle
from services.portal.emby_index import _outlines
from services.portal.named_series import name_gone_series
from services.settings import set_setting
from services.watchlist_scanner import _state as scan
from tests._full_recalc_apply_helpers import closed_portal
from tests._full_recalc_job_helpers import ROUTE, signed_in
from tests._named_series_helpers import (  # noqa: F401 -- a fixture among them
    SEA,
    as_sessions,
    tmdb_of_series,
    watch,
)
from tests._trophy_inventory_helpers import held_episode, shelve

NOW = datetime.now(UTC)


@pytest.fixture
async def ready(client, db_session, monkeypatch):
    """Reads the list, or one line of it."""
    monkeypatch.setattr("services.tmdb._cached_key", None)
    monkeypatch.delenv("TMDB_API_KEY", raising=False)
    monkeypatch.setattr(scan, "_cache", None)
    monkeypatch.setattr(scan, "_written_at", None)
    await signed_in(client, db_session)

    async def ask(line: str | None = None):
        answer = await client.get(f"{ROUTE}/readiness")
        assert answer.status_code == 200, answer.text
        return answer.json()[line] if line else answer.json()

    return ask


async def _library(db, readings: int = SETTLED_READINGS) -> LibraryCache:
    library = LibraryCache(
        lib_id="shows", name="Shows", collection_type="tvshows", listed_at=NOW, updated_at=NOW, complete_readings=readings, quiet_readings=readings,
    )
    db.add(library)
    await db.commit()
    return library


def _play(item_id: str, **fields) -> PlaybackSession:
    return PlaybackSession(**{
        "session_key": f"play-{item_id}", "user_id": "u1", "user_name": "Alice", "item_id": item_id, "item_name": "Test Movie",
        "item_type": "Movie", "started_at": NOW - timedelta(days=90), "is_active": False, **fields,
    })


async def test_an_installation_nothing_was_told_yet(ready):
    assert await ready() == {
        "zone_chosen": False, "portal_closed": False, "libraries_known": False, "has_tmdb": False, "series_scanned": False,
        "watched_left": 0, "languages_left": 0, "gone_series_left": None,
    }


async def test_the_two_it_is_refused_without(ready, db_session):
    await closed_portal(db_session)
    assert await ready("portal_closed")
    await set_setting(db_session, "system.timezone", "Europe/Paris")
    assert await ready("zone_chosen")


async def test_the_libraries_are_known_once_read_often_enough(ready, db_session):
    library = await _library(db_session, SETTLED_READINGS - 1)
    assert not await ready("libraries_known") and await ready("gone_series_left") is None
    library.complete_readings = SETTLED_READINGS
    await db_session.commit()
    assert await ready("libraries_known") and await ready("gone_series_left") == 0


@pytest.mark.parametrize(("hours_ago", "stands"), [(1, True), (47, True), (49, False)])
async def test_the_scan_of_the_series_stands_for_two_days(ready, monkeypatch, hours_ago, stands):
    monkeypatch.setattr(scan, "_cache", {"series": [], "told_at": (NOW - timedelta(hours=hours_ago)).timestamp()})
    assert await ready("series_scanned") is stands


async def test_what_is_still_to_be_asked_about_what_was_watched(ready, db_session, monkeypatch):
    monkeypatch.setattr("services.tmdb._cached_key", "key")
    db_session.add_all([
        EmbyTmdbIndex(emby_item_id="film-1", tmdb_id=1, media_type="movie", title="Test Movie"),
        EmbyTmdbIndex(emby_item_id="film-2", tmdb_id=2, media_type="movie", title="Never Watched"),
        _play("film-1", audio_language="fre"), _play("film-3", audio_language="fre", file_name="Test Movie.mkv"),
    ])
    await db_session.commit()
    found = await ready()
    assert (found["has_tmdb"], found["watched_left"], found["languages_left"]) == (True, 1, 1)


async def test_a_gone_series_is_looked_for_then_asked_about(ready, db_session, tmdb_of_series):  # noqa: F811
    """One that left with its number, and one that nothing but its name is left of."""
    await _library(db_session)
    await shelve(db_session, held_episode(1, series="On The Shelf", tmdb_id=99))
    await set_setting(db_session, RECALC_AWAITED_KEY, NOW.isoformat())
    db_session.add_all([
        RemovedTitle(emby_item_id="series-8", tmdb_id=8, media_type="tv", title="Another Series", production_year=1999),
        _play("8-1-1", item_type="Episode", series_id="series-8", series_name="Another Series", season_number=1, episode_number=1),
        *as_sessions(watch("alice", SEA)),
    ])
    await db_session.commit()
    tmdb_of_series.add(7, "Test Series", SEA)
    assert await ready("gone_series_left") == 2

    await name_gone_series(db_session)
    assert await ready("gone_series_left") == 2  # by its number now
    await _outlines.outline_gone_series(db_session, 100)
    assert await ready("gone_series_left") == 0


async def test_it_is_for_admins(client, db_session):
    assert (await client.get(f"{ROUTE}/readiness")).status_code == 401
    await signed_in(client, db_session, "viewer")
    assert (await client.get(f"{ROUTE}/readiness")).status_code == 403
