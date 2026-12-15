"""Repair of the episodes stored without any genre: candidates, batches, fallback."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from models.playback_stats import PlaybackSession
from services.stats_aggregator import repair_episode_genres

AGGREGATOR_CLIENT = "services.stats_aggregator.episode_genres.get_internal_client"
COLLECTOR_CLIENT = "services.stats_collector._series_genres.get_internal_client"
SOURCE = "services.stats_aggregator.episode_genres.get_active_media_source"
EMBY = {"source": "emby", "url": "http://emby.test", "api_key": "k"}


def _fake_emby(*, series_of=None, genres_of=None, by_name=None, status_code=200):
    """Stand-in Emby: episode ids answer with their series, series ids with their
    genres, and a name search with whatever series match that name."""
    series_of, genres_of, by_name = series_of or {}, genres_of or {}, by_name or {}

    async def _get(_url, params=None, **_kwargs):
        params = params or {}
        if params.get("SearchTerm"):
            items = by_name.get(params["SearchTerm"], [])
        else:
            items = []
            for one in (i for i in str(params.get("Ids", "")).split(",") if i):
                if one in series_of:
                    items.append({"Id": one, "SeriesId": series_of[one]})
                elif one in genres_of:
                    items.append({"Id": one, "Genres": genres_of[one]})
        return SimpleNamespace(status_code=status_code, json=lambda: {"Items": items})

    return SimpleNamespace(get=AsyncMock(side_effect=_get))


def _row(key, item_id, *, item_type="Episode", series_name="Test Series", genres=None):
    return PlaybackSession(
        session_key=key,
        user_id="u1",
        user_name="Alice",
        item_id=item_id,
        item_name="An episode",
        item_type=item_type,
        series_name=series_name,
        genres=genres,
    )


async def _run(db, client):
    """The repair, with one stand-in Emby answering both modules."""
    with patch(SOURCE, AsyncMock(return_value=EMBY)), \
         patch(AGGREGATOR_CLIENT, return_value=client), \
         patch(COLLECTOR_CLIENT, return_value=client):
        return await repair_episode_genres(db)


async def _genres_by_key(db) -> dict[str, str | None]:
    rows = (await db.execute(select(PlaybackSession))).scalars().all()
    return {row.session_key: row.genres for row in rows}


@pytest.mark.asyncio
async def test_only_episodes_without_genre_are_candidates(db_session):
    """A film without genre and an episode that already has one are left alone."""
    db_session.add_all([
        _row("k1", "EP-1"),
        _row("k2", "EP-2", genres="Comedy"),
        _row("k3", "MOVIE-1", item_type="Movie", series_name=None),
    ])
    await db_session.commit()

    client = _fake_emby(series_of={"EP-1": "SERIES-1"}, genres_of={"SERIES-1": ["Drama"]})
    result = await _run(db_session, client)

    assert result == {"candidates": 1, "migrated": 1, "unresolved": 0, "errors": 0}
    assert await _genres_by_key(db_session) == {"k1": "Drama", "k2": "Comedy", "k3": None}


@pytest.mark.asyncio
async def test_every_row_of_a_series_is_filled_in_with_one_lookup(db_session):
    """Three episodes of one series cost one series call, not three."""
    db_session.add_all([_row(f"k{n}", f"EP-{n}") for n in (1, 2, 3)])
    await db_session.commit()

    client = _fake_emby(
        series_of={"EP-1": "SERIES-1", "EP-2": "SERIES-1", "EP-3": "SERIES-1"},
        genres_of={"SERIES-1": ["Drama", "Comedy"]},
    )
    result = await _run(db_session, client)

    assert result["migrated"] == 3
    assert set((await _genres_by_key(db_session)).values()) == {"Drama,Comedy"}
    assert client.get.await_count == 2  # one batch of episodes + one series


@pytest.mark.asyncio
async def test_episodes_are_asked_for_in_batches_of_fifty(db_session):
    """A long history must not go to Emby as one oversized query string."""
    db_session.add_all([_row(f"k{n}", f"EP-{n:03d}") for n in range(120)])
    await db_session.commit()

    client = _fake_emby(
        series_of={f"EP-{n:03d}": "SERIES-1" for n in range(120)},
        genres_of={"SERIES-1": ["Drama"]},
    )
    result = await _run(db_session, client)

    assert result["migrated"] == 120
    batches = [
        call.kwargs["params"]["Ids"].split(",")
        for call in client.get.await_args_list
        if "Ids" in call.kwargs["params"] and call.kwargs["params"]["Ids"].startswith("EP-")
    ]
    assert [len(b) for b in batches] == [50, 50, 20]
    assert len({one for b in batches for one in b}) == 120  # every episode asked once


@pytest.mark.asyncio
async def test_an_episode_gone_from_emby_falls_back_to_its_series_name(db_session):
    db_session.add(_row("k1", "EP-GONE", series_name="Test Series"))
    await db_session.commit()

    client = _fake_emby(by_name={"Test Series": [{"Name": "Test Series", "Genres": ["Drama"]}]})
    result = await _run(db_session, client)

    assert result["migrated"] == 1
    assert (await _genres_by_key(db_session))["k1"] == "Drama"


@pytest.mark.asyncio
async def test_the_name_fallback_refuses_a_namesake(db_session):
    """A search term matches loosely: only the exact name may hand over genres."""
    db_session.add(_row("k1", "EP-GONE", series_name="Test Series"))
    await db_session.commit()

    client = _fake_emby(
        by_name={"Test Series": [{"Name": "Test Series Origins", "Genres": ["Horror"]}]},
    )
    result = await _run(db_session, client)

    assert result == {"candidates": 1, "migrated": 0, "unresolved": 1, "errors": 0}
    assert (await _genres_by_key(db_session))["k1"] is None


@pytest.mark.asyncio
async def test_a_series_really_without_genre_is_not_an_error(db_session):
    db_session.add(_row("k1", "EP-1"))
    await db_session.commit()

    client = _fake_emby(series_of={"EP-1": "SERIES-1"}, genres_of={"SERIES-1": []})
    result = await _run(db_session, client)

    assert result == {"candidates": 1, "migrated": 0, "unresolved": 1, "errors": 0}


@pytest.mark.asyncio
async def test_nothing_to_repair_costs_no_emby_call(db_session):
    """Steady state and fresh install: the routine must be free."""
    db_session.add(_row("k1", "EP-1", genres="Drama"))
    await db_session.commit()

    client = _fake_emby()
    result = await _run(db_session, client)

    assert result == {"candidates": 0, "migrated": 0, "unresolved": 0, "errors": 0}
    client.get.assert_not_awaited()


@pytest.mark.asyncio
async def test_an_unreachable_emby_touches_nothing(db_session):
    db_session.add(_row("k1", "EP-1"))
    await db_session.commit()

    client = SimpleNamespace(get=AsyncMock(side_effect=RuntimeError("connection refused")))
    result = await _run(db_session, client)

    assert result == {"candidates": 1, "migrated": 0, "unresolved": 0, "errors": 1}
    assert (await _genres_by_key(db_session))["k1"] is None


@pytest.mark.asyncio
async def test_no_media_source_is_a_no_op(db_session):
    with patch(SOURCE, AsyncMock(return_value=None)):
        assert await repair_episode_genres(db_session) == {"error": "no_active_media_source"}


@pytest.mark.asyncio
async def test_details_report_one_line_per_series_with_its_row_count(db_session):
    db_session.add_all([
        _row("k1", "EP-1", series_name="Test Series"),
        _row("k2", "EP-2", series_name="Test Series"),
        _row("k3", "EP-3", series_name="Other Series"),
    ])
    await db_session.commit()

    client = _fake_emby(
        series_of={"EP-1": "SERIES-1", "EP-2": "SERIES-1", "EP-3": "SERIES-2"},
        genres_of={"SERIES-1": ["Drama"], "SERIES-2": []},
    )
    with patch(SOURCE, AsyncMock(return_value=EMBY)), \
         patch(AGGREGATOR_CLIENT, return_value=client), \
         patch(COLLECTOR_CLIENT, return_value=client):
        result = await repair_episode_genres(db_session, collect_details=True)

    assert result["details"] == [
        {"series_name": "Test Series", "genres": "Drama", "status": "migrated", "rows": 2},
        {"series_name": "Other Series", "genres": "", "status": "unresolved", "rows": 1},
    ]


@pytest.mark.asyncio
async def test_the_admin_endpoint_runs_the_repair(authed_client, db_session):
    db_session.add(_row("k1", "EP-1"))
    await db_session.commit()

    client = _fake_emby(series_of={"EP-1": "SERIES-1"}, genres_of={"SERIES-1": ["Drama"]})
    with patch(SOURCE, AsyncMock(return_value=EMBY)), \
         patch(AGGREGATOR_CLIENT, return_value=client), \
         patch(COLLECTOR_CLIENT, return_value=client):
        res = await authed_client.post("/api/stats/migrate/episode-genres")

    assert res.status_code == 200
    body = res.json()
    assert (body["candidates"], body["migrated"]) == (1, 1)
    assert body["details"][0]["series_name"] == "Test Series"
