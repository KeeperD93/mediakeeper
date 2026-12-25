"""How long an imported film lasts when it left the library: only TMDB can still say it, and the index keeps it."""
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from models.playback_stats import PlaybackSession
from models.portal.removed_title import RemovedTitle
from services.portal.emby_index import _enrich
from services.portal.emby_index._purge import purge_removed
from services.portal.trophy_rules import RULES, load_player
from services.stats_aggregator import give_lengths_of_gone_films
from services.stats_import._orchestrator import (
    import_jellystats_backup,
    purge_jellystats_import,
)
from tests._play_titles_helpers import TICK, a_known_film, an_import, by_key
from tests._portal_profile_helpers import make_portal_user

pytestmark = pytest.mark.asyncio
HOUR = 3600
ENDED = datetime(2024, 5, 4, 22, tzinfo=UTC)


@pytest.fixture
def tmdb(monkeypatch):
    """TMDB, the same of every title: what it says, and the questions."""
    said = {"runtime": 120, "original_language": "en", "release_date": "1972-03-14"}
    client = SimpleNamespace(get=AsyncMock(return_value=SimpleNamespace(status_code=200, json=lambda: said)))
    monkeypatch.setattr(_enrich, "get_external_client", lambda: client)
    return SimpleNamespace(said=said, asked=client.get)


async def _pass(db) -> int:
    """TMDB is asked, then the hourly pass."""
    await _enrich.enrich_index(db, "key")
    return await give_lengths_of_gone_films(db)


def _gone(item_id: str, name: str = "Test Movie", tmdb_id: int = 1, **fields) -> RemovedTitle:
    return RemovedTitle(**{
        "emby_item_id": item_id, "tmdb_id": tmdb_id, "media_type": "movie", "title": name, "production_year": 1999, **fields,
    })


def _film(key: str, item_id: str = "MOVIE-1", seconds: int = 2 * HOUR, name: str = "Test Movie", **fields) -> PlaybackSession:
    return an_import(key, item_id, seconds, item_name=name, user_id="emby-alice", user_name="alice", ended_at=ENDED, **fields)


async def _lengths(db) -> dict[str, int]:
    """In minutes, of the plays that have one."""
    lengths = await by_key(db, PlaybackSession.runtime_ticks)
    return {key.removeprefix("js_"): length // (60 * TICK) for key, length in lengths.items() if length}


async def test_a_film_watched_before_it_left_counts_for_the_trophies(db_session, tmdb):
    """Watched to the end, or left half way: until then nothing told them apart."""
    alice = (await make_portal_user(db_session, username="alice"))[0].id
    db_session.add_all([
        _gone("MOVIE-1", production_year=1972), _film("whole"), _gone("MOVIE-2", "Another Movie", 2), _film("left", "MOVIE-2", HOUR, "Another Movie"),
    ])
    await db_session.commit()

    async def counted() -> list[int]:
        player = await load_player(db_session, alice, RULES)
        return [RULES[rule].read(player).value for rule in ("watch_movies", "secret_classic")]
    assert await counted() == [0, 0]

    assert await _pass(db_session) == 2
    assert await _lengths(db_session) == {"whole": 120, "left": 120}
    assert await counted() == [1, 1]


@pytest.mark.parametrize("told", ["another name", "no name", "another film of that name", "a series", "found by its name alone"])
async def test_a_length_in_doubt_stays_unknown(db_session, tmdb, told):
    """An import says nothing of a film but its name, and an id goes to another title on a server installed again. A film without
    a year was found on TMDB by its name alone: the length can be that of another one."""
    db_session.add(_gone(
        "MOVIE-1", {"another name": "Renamed", "no name": None}.get(told, "Test Movie"), media_type="tv" if told == "a series" else "movie",
        production_year=None if told == "found by its name alone" else 1999,
    ))
    db_session.add(_film("play", name="" if told == "no name" else "Test Movie"))
    if told == "another film of that name":
        db_session.add(a_known_film("MOVIE-9", "Test Movie", 9))
    await db_session.commit()
    assert await _pass(db_session) == 0
    assert await _lengths(db_session) == {}


async def test_only_what_nobody_else_can_say_is_taken_from_tmdb(db_session, tmdb):
    """The media server knows to the second how long the films it still holds last."""
    db_session.add_all([
        _gone("MOVIE-1"), a_known_film("MOVIE-2", "Another Movie", 2),
        _film("missing"), _film("known", runtime_ticks=90 * 60 * TICK), _film("still here", "MOVIE-2", name="Another Movie"),
        _film("opened", seconds=0), _film("collected", session_key="collected"),
        _film("an episode", item_type="Episode", series_name="Test Series"),
    ])
    await db_session.commit()
    assert await _pass(db_session) == 1
    assert await _lengths(db_session) == {"missing": 120, "known": 90}


@pytest.mark.parametrize("runtime", [0, None])
async def test_a_film_tmdb_gives_no_length_of_stays_unknown(db_session, tmdb, runtime):
    tmdb.said["runtime"] = runtime
    db_session.add_all([_gone("MOVIE-1"), _film("play")])
    await db_session.commit()
    for _ in range(2):
        assert await _pass(db_session) == 0
    assert await by_key(db_session, PlaybackSession.runtime_ticks) == {"js_play": None}
    assert tmdb.asked.await_count == 1


def _history(*films: str) -> dict:
    return {"jf_playback_activity": [{
        "Id": item_id, "UserId": "emby-alice", "UserName": "alice", "NowPlayingItemId": item_id, "NowPlayingItemName": f"The {item_id}",
        "PlaybackDuration": 2 * HOUR, "ActivityDateInserted": "2023-05-04T22:00:00Z",
    } for item_id in films]}


async def test_a_history_imported_later_gets_its_lengths_too(db_session, tmdb):
    """The first one, or the same again, taken away since: TMDB has answered by then, before a film left or after."""
    alice = (await make_portal_user(db_session, username="alice"))[0].id
    db_session.add_all([
        a_known_film("MOVIE-1", "The MOVIE-1", 1, production_year=1999), _gone("MOVIE-2", "The MOVIE-2", 2),
        *(_film(f"bob-{n}", f"MOVIE-{n}", name=f"The MOVIE-{n}", session_key=f"bob-{n}") for n in (1, 2)),
    ])
    await db_session.commit()
    await _pass(db_session)
    await purge_removed(db_session, "movie", {"another"})
    await db_session.commit()

    for _ in range(2):
        await import_jellystats_backup(db_session, _history("MOVIE-1", "MOVIE-2"))
        assert await _pass(db_session) == 2
        assert await _lengths(db_session) == {"MOVIE-1": 120, "MOVIE-2": 120}
        assert RULES["watch_movies"].read(await load_player(db_session, alice, RULES)).value == 2
        await purge_jellystats_import(db_session)
    assert tmdb.asked.await_count == 2
