"""The index asks TMDB about the titles somebody watched first, and once each."""
import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select

from models.playback_stats import PlaybackSession
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from services.portal.emby_index import (
    _enrich,
    _sync,
    _upsert_index,
    sync_emby_tmdb_index,
)

SAGA = {"original_language": "en", "belongs_to_collection": {"id": 77, "name": "Test Saga"}}
ALONE = {"original_language": "fr", "belongs_to_collection": None}


@pytest.fixture
def tmdb(monkeypatch):
    """TMDB answering by title id: a payload, a status code, or an exception to raise."""
    answers: dict[int, object] = {}
    asked: list[str] = []

    async def get(url, **_kwargs):
        asked.append(url.split("/3/")[1])
        answer = answers.get(int(url.rsplit("/", 1)[1]), ALONE)
        if isinstance(answer, Exception):
            raise answer
        status = answer if isinstance(answer, int) else 200
        return SimpleNamespace(status_code=status, json=lambda: answer)

    monkeypatch.setattr(_enrich, "get_external_client", lambda: SimpleNamespace(get=AsyncMock(side_effect=get)))
    return SimpleNamespace(answers=answers, asked=asked)


def _title(item_id: str, tmdb_id: int, media_type: str = "movie", **fields) -> EmbyTmdbIndex:
    return EmbyTmdbIndex(emby_item_id=item_id, tmdb_id=tmdb_id, media_type=media_type, title="Test Movie", **fields)


def _play(item_id: str, series_id: str | None = None) -> PlaybackSession:
    return PlaybackSession(
        session_key=f"play-{item_id}", user_id="u1", user_name="Alice", item_id=item_id, item_name="Test Movie",
        item_type="Episode" if series_id else "Movie", series_id=series_id,
    )


async def _index(db) -> dict[str, EmbyTmdbIndex]:
    rows = (await db.execute(select(EmbyTmdbIndex).execution_options(populate_existing=True))).scalars()
    return {row.emby_item_id: row for row in rows}


@pytest.mark.asyncio
async def test_the_titles_somebody_watched_come_first(db_session, tmdb, monkeypatch, caplog):
    monkeypatch.setattr(_enrich, "MAX_TMDB_FETCHES_PER_SYNC", 2)
    db_session.add_all([
        _title("film-1", 1), _title("film-2", 2), _title("film-3", 3, original_language="en"),
        _title("series-4", 4, "tv"), _title("film-5", 5),
        _play("film-3"), _play("episode-1", series_id="series-4"), _play("film-5"),
    ])
    await db_session.commit()

    with caplog.at_level(logging.INFO, logger="mediakeeper.portal.emby_index"):
        counts = await _enrich.enrich_index(db_session, "key")

    assert tmdb.asked == ["tv/4", "movie/5"]  # their language is missing too
    assert counts == {"enriched": 2, "left_to_enrich": 3, "left_watched": 1}
    assert "2 done, 3 left, 1 of them watched" in caplog.text

    await _enrich.enrich_index(db_session, "key")
    counts = await _enrich.enrich_index(db_session, "key")
    assert tmdb.asked[2:] == ["movie/3", "movie/1", "movie/2"]
    assert counts == {"enriched": 1, "left_to_enrich": 0, "left_watched": 0}


@pytest.mark.asyncio
async def test_a_film_learns_its_collection_and_is_asked_about_once(db_session, tmdb):
    """One of no collection, or TMDB does not know, has nothing left to say either."""
    tmdb.answers |= {1: SAGA, 2: ALONE, 3: 404}
    db_session.add_all([_title("saga", 1), _title("alone", 2), _title("unknown", 3)])
    await db_session.commit()

    await _enrich.enrich_index(db_session, "key")

    index = await _index(db_session)
    assert (index["saga"].collection_id, index["saga"].original_language) == (77, "en")
    assert (index["alone"].collection_id, index["alone"].original_language) == (None, "fr")
    assert (index["unknown"].collection_id, index["unknown"].original_language) == (None, None)
    assert await _enrich.enrich_index(db_session, "key") == {"enriched": 0, "left_to_enrich": 0, "left_watched": 0}
    assert len(tmdb.asked) == 3


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", [429, 503, ConnectionError("Test TMDB down")])
async def test_a_title_tmdb_did_not_answer_for_stays_to_ask(db_session, tmdb, failure):
    tmdb.answers[1] = failure
    db_session.add(_title("film-1", 1))
    await db_session.commit()

    assert (await _enrich.enrich_index(db_session, "key"))["left_to_enrich"] == 1
    tmdb.answers[1] = SAGA
    assert (await _enrich.enrich_index(db_session, "key"))["left_to_enrich"] == 0
    assert (await _index(db_session))["film-1"].collection_id == 77


@pytest.mark.asyncio
async def test_tmdb_down_is_left_alone_and_what_it_said_before_is_kept(db_session, tmdb):
    tmdb.answers |= {1: SAGA, **dict.fromkeys(range(2, 40), ConnectionError("Test TMDB down"))}
    db_session.add_all([_title(f"film-{n}", n) for n in range(1, 40)])
    await db_session.commit()

    counts = await _enrich.enrich_index(db_session, "key")
    await db_session.rollback()

    assert tmdb.asked == [f"movie/{n}" for n in range(1, 7)]
    assert counts == {"enriched": 1, "left_to_enrich": 38, "left_watched": 0}
    assert (await _index(db_session))["film-1"].collection_id == 77


@pytest.mark.asyncio
async def test_titles_tmdb_never_answers_for_do_not_hold_the_others_back(db_session, tmdb):
    tmdb.answers |= dict.fromkeys(range(1, 7), 500)
    db_session.add_all([_title(f"film-{n}", n) for n in range(1, 9)])
    await db_session.commit()

    assert (await _enrich.enrich_index(db_session, "key"))["enriched"] == 0
    assert (await _enrich.enrich_index(db_session, "key"))["enriched"] == 2
    assert tmdb.asked[5:8] == ["movie/6", "movie/7", "movie/8"]


@pytest.mark.asyncio
async def test_no_connection_is_held_while_tmdb_is_asked(db_session, tmdb, monkeypatch):
    held = []
    ask = _enrich._ask_tmdb

    async def note(*args):
        held.append(db_session.in_transaction())
        return await ask(*args)

    monkeypatch.setattr(_enrich, "_ask_tmdb", note)
    monkeypatch.setattr(_enrich, "_BATCH", 2)
    db_session.add_all([_title(f"film-{n}", n) for n in range(1, 6)])

    assert (await _enrich.enrich_index(db_session, "key"))["enriched"] == 5
    assert held == [False] * 5


@pytest.mark.asyncio
async def test_an_answer_is_not_given_to_a_title_identified_again_meanwhile(db_session, tmdb, monkeypatch):
    tmdb.answers[1] = SAGA
    db_session.add(_title("film-1", 1))
    await db_session.commit()
    ask = _enrich._ask_tmdb

    async def identified_again(*args):
        await _upsert_index(db_session, "film-1", 2, "movie", "Test Movie")
        await db_session.commit()
        return await ask(*args)

    monkeypatch.setattr(_enrich, "_ask_tmdb", identified_again)
    assert (await _enrich.enrich_index(db_session, "key"))["left_to_enrich"] == 1
    title = (await _index(db_session))["film-1"]
    assert (title.tmdb_id, title.collection_id, title.enriched_at) == (2, None, None)


@pytest.mark.asyncio
async def test_a_language_already_there_is_never_overwritten(db_session, tmdb):
    tmdb.answers[1] = SAGA
    db_session.add(_title("film-1", 1, original_language="ja"))
    await db_session.commit()

    await _enrich.enrich_index(db_session, "key")

    title = (await _index(db_session))["film-1"]
    assert (title.original_language, title.collection_id) == ("ja", 77)


@pytest.mark.asyncio
async def test_a_title_identified_again_is_asked_about_again(db_session, tmdb):
    tmdb.answers[1] = SAGA
    db_session.add(_title("film-1", 1))
    await db_session.commit()
    await _enrich.enrich_index(db_session, "key")

    await _upsert_index(db_session, "film-1", 1, "movie", "Test Movie")
    await db_session.commit()
    assert (await _index(db_session))["film-1"].collection_id == 77

    await _upsert_index(db_session, "film-1", 2, "movie", "Test Movie")
    await db_session.commit()
    assert (await _index(db_session))["film-1"].collection_id is None
    await _enrich.enrich_index(db_session, "key")
    assert tmdb.asked == ["movie/1", "movie/2"]


@pytest.mark.asyncio
async def test_a_full_scan_enriches_and_says_what_is_left(db_session, tmdb, monkeypatch):
    items = {"Movie": [{"Id": "film-1", "Name": "Test Movie", "ProviderIds": {"Tmdb": "1"}}], "Series": []}

    async def get(_url, params=None, **_kwargs):
        found = items[params["IncludeItemTypes"]]
        return SimpleNamespace(status_code=200, json=lambda: {"Items": found, "TotalRecordCount": len(found)})

    monkeypatch.setattr(_sync, "get_internal_client", lambda: SimpleNamespace(get=AsyncMock(side_effect=get)))
    monkeypatch.setattr(_sync, "get_active_media_source", AsyncMock(
        return_value={"source": "emby", "url": "http://emby.test", "api_key": "k"},
    ))
    monkeypatch.setattr(_sync, "_get_tmdb_key", AsyncMock(return_value="key"))

    recent = await sync_emby_tmdb_index(db_session, recent_limit=50)
    assert "enriched" not in recent and tmdb.asked == []

    full = await sync_emby_tmdb_index(db_session)
    assert (full["synced"], full["enriched"], full["left_to_enrich"], full["left_watched"]) == (1, 1, 0, 0)
