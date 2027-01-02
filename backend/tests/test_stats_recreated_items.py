"""Relinking the history of a title the media server recreated.

A folder rename gives the title a new internal id, and the fresh identification
sometimes corrects its official name. These tests pin what the repair pairs,
what it refuses to guess, and that it writes nothing unless asked.
"""
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from models.playback_stats import PlaybackCompletion, PlaybackPauseEvent, PlaybackSession
from services.stats_aggregator.recreated import repair_recreated_items
from tests._stats_recreated_helpers import (
    CLIENT,
    EMBY,
    SOURCE,
    _client,
    _episode,
    _movie,
    _run,
)


@pytest.mark.asyncio
async def test_nothing_to_do_when_every_id_is_still_known(db_session):
    db_session.add(_episode("k1", "old-1", 1, 1))
    await db_session.commit()

    out = await _run(db_session, _client(alive=("old-1",)), apply=True)

    assert out["candidates"] == 0
    assert out["paired"] == 0


@pytest.mark.asyncio
async def test_a_recreated_series_pairs_its_episodes_by_number(db_session):
    db_session.add(_episode("k1", "old-1", 1, 1))
    db_session.add(_episode("k2", "old-2", 1, 2))
    await db_session.commit()
    client = _client(
        alive=("new-1", "new-2", "series-new"),
        series=({"Id": "series-new", "Name": "Test-Series"},),
        episodes=(
            {"Id": "new-1", "ParentIndexNumber": 1, "IndexNumber": 1},
            {"Id": "new-2", "ParentIndexNumber": 1, "IndexNumber": 2},
        ),
        names={"series-new": "Test-Series"},
    )

    out = await _run(db_session, client)

    assert out["candidates"] == 2
    assert out["paired"] == 2
    assert out["applied"] is False
    assert out["renamed_series"] == [{"from": "Test Series", "to": "Test-Series"}]
    # Nothing written without ``apply``.
    kept = (await db_session.execute(select(PlaybackSession.item_id))).scalars().all()
    assert sorted(kept) == ["old-1", "old-2"]


@pytest.mark.asyncio
async def test_applying_moves_every_table_and_the_series_title(db_session):
    db_session.add(_episode("k1", "old-1", 1, 1))
    db_session.add(PlaybackPauseEvent(
        session_key="k1", user_id="u1", user_name="User One",
        item_id="old-1", item_name="Episode 1", item_type="Episode",
        pause_started_at=__import__("datetime").datetime(2026, 1, 1, tzinfo=__import__("datetime").UTC),
    ))
    await db_session.commit()
    session_id = (await db_session.execute(select(PlaybackSession.id))).scalar_one()
    db_session.add(PlaybackCompletion(
        session_id=session_id, user_id="u1", user_name="User One",
        item_id="old-1", item_type="Episode", item_name="Episode 1",
        series_name="Test Series", runtime_seconds=1400, watched_seconds=1400,
        completed_at=__import__("datetime").datetime(2026, 1, 1, tzinfo=__import__("datetime").UTC),
    ))
    await db_session.commit()
    client = _client(
        alive=("new-1", "series-new"),
        series=({"Id": "series-new", "Name": "Test-Series"},),
        episodes=({"Id": "new-1", "ParentIndexNumber": 1, "IndexNumber": 1},),
        names={"series-new": "Test-Series"},
    )

    out = await _run(db_session, client, apply=True)

    assert out["applied"] is True
    assert out["rewritten"]["playback_sessions"] == 1
    assert out["rewritten"]["playback_completions"] == 1
    assert out["rewritten"]["playback_pause_events"] == 1
    assert out["rewritten"]["series_name"] == 2
    assert (await db_session.execute(select(PlaybackSession.item_id))).scalar_one() == "new-1"
    assert (await db_session.execute(select(PlaybackCompletion.item_id))).scalar_one() == "new-1"
    assert (await db_session.execute(select(PlaybackPauseEvent.item_id))).scalar_one() == "new-1"
    assert (await db_session.execute(select(PlaybackSession.series_name))).scalar_one() == "Test-Series"
    assert (await db_session.execute(select(PlaybackSession.series_id))).scalar_one() == "series-new"
    assert (await db_session.execute(select(PlaybackCompletion.series_id))).scalar_one() == "series-new"


@pytest.mark.asyncio
async def test_a_series_that_cannot_be_found_is_left_alone(db_session):
    db_session.add(_episode("k1", "old-1", 1, 1))
    await db_session.commit()

    out = await _run(db_session, _client(alive=()), apply=True)

    assert out["paired"] == 0
    assert out["skipped"] == 1
    assert out["skipped_titles"][0]["reason"] == "series_not_found"
    assert (await db_session.execute(select(PlaybackSession.item_id))).scalar_one() == "old-1"


@pytest.mark.asyncio
async def test_two_series_sharing_a_name_are_never_guessed(db_session):
    db_session.add(_episode("k1", "old-1", 1, 1))
    await db_session.commit()
    client = _client(
        alive=("series-a", "series-b"),
        series=(
            {"Id": "series-a", "Name": "Test Series"},
            {"Id": "series-b", "Name": "Test-Series"},
        ),
    )

    out = await _run(db_session, client, apply=True)

    assert out["skipped_titles"][0]["reason"] == "several_series"
    assert (await db_session.execute(select(PlaybackSession.item_id))).scalar_one() == "old-1"


@pytest.mark.asyncio
async def test_an_episode_missing_from_the_new_listing_is_left_behind(db_session):
    """The others still move: one gap must not hold back a whole series."""
    db_session.add(_episode("k1", "old-1", 1, 1))
    db_session.add(_episode("k2", "old-9", 1, 9))
    await db_session.commit()
    client = _client(
        alive=("new-1", "series-new"),
        series=({"Id": "series-new", "Name": "Test Series"},),
        episodes=({"Id": "new-1", "ParentIndexNumber": 1, "IndexNumber": 1},),
        names={"series-new": "Test Series"},
    )

    out = await _run(db_session, client, apply=True)

    assert out["paired"] == 1
    assert out["skipped_titles"][0]["reason"] == "episode_not_found"
    moved = dict((await db_session.execute(
        select(PlaybackSession.session_key, PlaybackSession.item_id)
    )).all())
    assert moved == {"k1": "new-1", "k2": "old-9"}


@pytest.mark.asyncio
async def test_two_episodes_sharing_a_number_are_never_guessed(db_session):
    db_session.add(_episode("k1", "old-1", 1, 1))
    await db_session.commit()
    client = _client(
        alive=("series-new",),
        series=({"Id": "series-new", "Name": "Test Series"},),
        episodes=(
            {"Id": "new-1", "ParentIndexNumber": 1, "IndexNumber": 1},
            {"Id": "new-1-bis", "ParentIndexNumber": 1, "IndexNumber": 1},
        ),
        names={"series-new": "Test Series"},
    )

    out = await _run(db_session, client, apply=True)

    assert out["skipped_titles"][0]["reason"] == "episode_not_found"


@pytest.mark.asyncio
async def test_a_recreated_movie_pairs_on_its_title(db_session):
    db_session.add(_movie("k1", "old-1"))
    await db_session.commit()
    client = _client(alive=("new-1",), movies=({"Id": "new-1", "Name": "Test Movie"},))

    out = await _run(db_session, client, apply=True)

    assert out["paired"] == 1
    assert (await db_session.execute(select(PlaybackSession.item_id))).scalar_one() == "new-1"


@pytest.mark.asyncio
async def test_no_media_source_answers_its_code(db_session):
    with patch(SOURCE, AsyncMock(return_value=None)):
        out = await repair_recreated_items(db_session)

    assert out == {"error": "no_active_media_source"}
@pytest.mark.asyncio
async def test_the_admin_endpoint_reports_without_touching_anything(authed_client, db_session):
    db_session.add(_episode("k1", "old-1", 1, 1))
    await db_session.commit()
    client = _client(
        alive=("new-1", "series-new"),
        series=({"Id": "series-new", "Name": "Test-Series"},),
        episodes=({"Id": "new-1", "ParentIndexNumber": 1, "IndexNumber": 1},),
        names={"series-new": "Test-Series"},
    )

    with patch(SOURCE, AsyncMock(return_value=EMBY)), patch(CLIENT, return_value=client):
        res = await authed_client.post("/api/stats/migrate/recreated-items", json={"apply": False})

    assert res.status_code == 200
    body = res.json()
    assert (body["candidates"], body["paired"], body["applied"]) == (1, 1, False)
    assert body["details"] == [{"title": "Test Series", "to": "Test-Series", "kind": "episode", "count": 1}]
    assert (await db_session.execute(select(PlaybackSession.item_id))).scalar_one() == "old-1"


@pytest.mark.asyncio
async def test_the_admin_endpoint_applies_when_asked(authed_client, db_session):
    db_session.add(_episode("k1", "old-1", 1, 1))
    await db_session.commit()
    client = _client(
        alive=("new-1", "series-new"),
        series=({"Id": "series-new", "Name": "Test Series"},),
        episodes=({"Id": "new-1", "ParentIndexNumber": 1, "IndexNumber": 1},),
        names={"series-new": "Test Series"},
    )

    with patch(SOURCE, AsyncMock(return_value=EMBY)), patch(CLIENT, return_value=client):
        res = await authed_client.post("/api/stats/migrate/recreated-items", json={"apply": True})

    assert res.json()["applied"] is True
    assert (await db_session.execute(select(PlaybackSession.item_id))).scalar_one() == "new-1"


@pytest.mark.asyncio
async def test_the_admin_endpoint_refuses_an_unknown_field(authed_client):
    res = await authed_client.post(
        "/api/stats/migrate/recreated-items", json={"apply": True, "force": True},
    )

    assert res.status_code == 422
@pytest.mark.asyncio
async def test_the_hourly_pass_relinks_before_reading_the_titles_again():
    """The periodic library pass applies the relink, and does it before the passes
    that read titles the server can still answer about. What the libraries hold
    nothing of is noted as soon as they are read.
    """
    from services import background_tasks as bg

    calls = []

    def record(name):
        """A stand-in that notes it ran, in order, with its keyword arguments."""
        async def ran(_session, **kwargs):
            calls.append((name, kwargs))

        return ran

    with patch.object(bg, "AsyncSession") as session_cls, \
         patch.object(bg, "read_libraries", record("refresh")), \
         patch.object(bg, "read_library_access", record("access")), \
         patch.object(bg, "note_what_is_lacking", record("lacking")), \
         patch.object(bg, "repair_recreated_items", record("relink")), \
         patch.object(bg, "repair_play_titles", record("titles")), \
         patch.object(bg, "give_lengths_of_gone_films", record("gone films")), \
         patch.object(bg, "repair_episode_genres", record("genres")), \
         patch.object(bg, "repair_film_genres", record("film genres")), \
         patch.object(bg, "settle_certain_languages", record("languages")), \
         patch.object(bg, "ask_about_listed_titles", record("lists")):
        session_cls.return_value.__aenter__ = AsyncMock(return_value=object())
        session_cls.return_value.__aexit__ = AsyncMock(return_value=False)
        await bg.BackgroundTaskManager(object())._library_cache_pass()

    assert [name for name, _ in calls] == [
        "access", "refresh", "lacking", "relink", "titles", "gone films", "genres", "film genres", "languages", "lists",
    ]
    assert dict(calls)["relink"] == {"apply": True}


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["Audio", "AudioBook"])
async def test_music_is_never_said_to_be_left_aside(db_session, kind):
    """The theme songs of the series filled the list, and hid the titles that were in it."""
    song = _movie("k1", "old-song", name="theme")
    song.item_type = kind
    db_session.add_all([song, _movie("k2", "old-film")])
    await db_session.commit()

    out = await _run(db_session, _client(alive=()))

    assert [(title["title"], title["kind"]) for title in out["skipped_titles"]] == [("Test Movie", "movie")]
    assert (out["candidates"], out["skipped"]) == (1, 1)
