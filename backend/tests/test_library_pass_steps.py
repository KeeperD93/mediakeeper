"""The hourly pass over the libraries: ten steps, and none holds the next ones back when it fails,
but for two: what TMDB says of the films that left waits until the recreated ones are known.

They were in one session and one ``try``: the third one failing every hour, the last five never
ran, and the log did not say which.
"""
import asyncio
from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import func, select

from constants.full_recalc import RECALCULATION_RUNNING
from models.playback_stats import PlaybackSession
from models.settings import Setting
from services import background_tasks
from services.background_tasks import BackgroundTaskManager
from services.monitoring import reset_debounce_state, webhook
from services.portal.recalc_lock import recalculation
from services.stats_aggregator import _waits
from services.stats_aggregator.libraries import _refresh, refresh_library_cache
from tests._answering_services import services, shelf  # noqa: F401 -- fixture

STEPS = (
    "read_libraries", "read_library_access", "note_what_is_lacking", "repair_recreated_items", "repair_play_titles",
    "give_lengths_of_gone_films", "repair_episode_genres", "repair_film_genres", "settle_certain_languages",
    "ask_about_listed_titles",
)
RELINK = "repair_recreated_items"
HOUR = 3600
LENGTH = 2 * HOUR * 10_000_000


@pytest.fixture
def told(monkeypatch) -> list[dict]:
    """The alerts received; an hour passes between two passes."""
    told, clock = [], {"now": 1000.0}

    async def receive(_url: str, payload: dict) -> bool:
        told.append({field["name"]: field["value"] for field in payload["embeds"][0]["fields"] if field["name"] != "version"})
        return True

    async def sleep(seconds: float) -> None:
        clock["now"] += seconds

    monkeypatch.setenv("MK_DISCORD_ALERT_WEBHOOK", "https://discord.com/api/webhooks/1/x")
    monkeypatch.setattr(webhook, "send_discord_webhook", receive)
    monkeypatch.setattr(webhook, "_now", lambda: clock["now"])
    monkeypatch.setattr(background_tasks.asyncio, "sleep", sleep)
    reset_debounce_state()
    yield told
    reset_debounce_state()


@pytest.fixture
def steps(monkeypatch) -> dict[str, AsyncMock]:
    steps = {name: AsyncMock() for name in STEPS}
    for name, step in steps.items():
        monkeypatch.setattr(background_tasks, name, step)
    return steps


async def _hours(db, count: int) -> None:
    """The loop itself, for as many passes."""
    manager = BackgroundTaskManager(db.bind)
    passes, one_pass = 0, manager._library_cache_pass

    async def counted():
        nonlocal passes
        if passes == count:
            raise asyncio.CancelledError
        passes += 1
        await one_pass()

    manager._library_cache_pass = counted
    with pytest.raises(asyncio.CancelledError):
        await manager._supervised("library_cache", manager._periodic_library_cache)


@pytest.mark.parametrize("failing", STEPS)
async def test_a_step_that_fails_holds_none_back_and_is_named_once(db_session, told, steps, caplog, failing):
    steps[failing].side_effect = ValueError("password=secret at /data")

    await _hours(db_session, 6)

    waiting = background_tasks.OF_GONE_FILMS if failing == RELINK else ()
    assert {name: step.await_count for name, step in steps.items()} == dict.fromkeys(STEPS, 6) | dict.fromkeys(waiting, 0)
    assert told == [{"loop": "library_cache", "step": failing, "error": "ValueError"}]
    assert caplog.text.count(f"Library pass: {failing} failed") == 6
    assert "Traceback" in caplog.text


async def test_what_fails_together_is_announced_together(db_session, told, steps):
    """A database that is away takes every step with it."""
    for step in steps.values():
        step.side_effect = ConnectionRefusedError
    await _hours(db_session, 3)
    ran = ", ".join(name for name in STEPS if name not in background_tasks.OF_GONE_FILMS)
    assert told == [{"loop": "library_cache", "step": ran, "error": "ConnectionRefusedError"}]


async def test_a_step_that_starts_to_fail_later_is_announced_too(db_session, told, steps):
    steps[STEPS[4]].side_effect = ValueError
    steps[STEPS[6]].side_effect = [None, KeyError, KeyError, None, KeyError]
    await _hours(db_session, 5)
    both = f"{STEPS[4]}, {STEPS[6]}"
    assert [(alert["step"], alert["error"]) for alert in told] == [
        (STEPS[4], "ValueError"), (both, "ValueError, KeyError"), (both, "ValueError, KeyError"),
    ]


async def test_a_step_that_gives_up_without_raising_has_failed(db_session, told, steps):
    steps[RELINK].return_value = {"error": "lookup_failed"}
    steps["repair_play_titles"].return_value = {"error": "no_active_media_source"}  # nobody to ask
    await _hours(db_session, 6)
    assert told == [{"loop": "library_cache", "step": RELINK, "error": "lookup_failed"}]


async def test_a_step_put_off_by_a_recalculation_is_no_failure_and_ends_none(db_session, told, steps, caplog):
    put_off = {"error": RECALCULATION_RUNNING}
    steps[RELINK].side_effect = [put_off, ValueError, ValueError, put_off, ValueError, None, put_off, ValueError]
    await _hours(db_session, 8)
    assert [(alert["step"], alert["error"]) for alert in told] == [(RELINK, "ValueError")] * 2
    assert "gave up" not in caplog.text
    assert {steps[name].await_count for name in background_tasks.OF_GONE_FILMS} == {1}


@pytest.mark.parametrize("status", [401, 502])
async def test_a_media_server_that_refuses_is_announced(db_session, services, told, status):  # noqa: F811
    services.gives["/Library/VirtualFolders"] = status
    await _hours(db_session, 3)
    assert [alert["step"] for alert in told] == ["read_libraries"]


async def test_one_that_says_nothing_of_any_library_is_announced(db_session, services, told):  # noqa: F811
    """It lists them, then refuses the rest: each kept what was known of it, and the step passed for a success."""
    services.gives["/Library/VirtualFolders"] = [{"ItemId": "films", "Name": "Films", "CollectionType": "movies"}]
    services.gives["/Items"] = 500
    await _hours(db_session, 3)
    assert [alert["step"] for alert in told] == ["read_libraries"]


async def test_a_step_that_works_again_then_fails_is_announced_again(db_session, told, steps):
    steps[STEPS[4]].side_effect = [ValueError, ValueError, None, ValueError]
    await _hours(db_session, 4)
    assert [alert["step"] for alert in told] == [STEPS[4]] * 2


async def test_what_a_failed_step_left_half_done_goes_with_it(db_session, told, steps):
    async def half_done(session, apply):
        session.add(Setting(key="test.half_done", value="1"))
        await session.flush()
        raise ValueError

    async def next_step(session):
        session.add(Setting(key="test.done", value="1"))
        await session.commit()

    steps[STEPS[3]].side_effect = half_done
    steps[STEPS[4]].side_effect = next_step
    await _hours(db_session, 1)

    assert list(await db_session.scalars(select(Setting.key).where(Setting.key.startswith("test.")))) == ["test.done"]
    assert [alert["step"] for alert in told] == [STEPS[3]]


async def test_reading_the_libraries_tells_the_pass_what_a_page_only_logs(db_session, services, told, monkeypatch, caplog):  # noqa: F811
    services.gives["/Library/VirtualFolders"] = [{"ItemId": "films", "Name": "Films", "CollectionType": "movies"}]
    monkeypatch.setattr(_refresh, "start_reading", AsyncMock(side_effect=ValueError))

    await refresh_library_cache(db_session)
    assert "Error refresh_library_cache" in caplog.text
    assert told == []

    await _hours(db_session, 1)
    assert told == [{"loop": "library_cache", "step": "read_libraries", "error": "ValueError"}]


# The real steps, on a history whose titles the media server recreated


def _play(key: str, item_id: str, **fields) -> PlaybackSession:
    return PlaybackSession(**{
        "session_key": key, "user_id": "u1", "user_name": "Alice", "item_id": item_id, "item_name": "Test Movie",
        "item_type": "Movie", "started_at": datetime(2026, 1, 1, 20, tzinfo=UTC), "is_active": False,
        "duration_ticks": LENGTH, "watched_seconds": HOUR, **fields,
    })


def _history() -> list[PlaybackSession]:
    episode = {"item_type": "Episode", "item_name": "The First One", "series_name": "Test Series", "season_number": 1, "episode_number": 1}
    return [
        _play("film", "old-film", audio_language="fre", bitrate=8_000_000, resolution="1080p", video_codec="H264", audio_codec="AC3"),
        _play("episode", "old-episode", **episode, series_id="old-series"),
        _play("js_episode", "old-episode", **episode),
        _play("js_kept", "kept-episode", **{**episode, "item_name": "The Second One", "episode_number": 2, "duration_ticks": 0}),
    ]


def _media_server(services) -> None:  # noqa: F811
    film_file = {
        "RunTimeTicks": LENGTH, "Bitrate": 8_000_000, "MediaStreams": [
            {"Type": "Video", "Codec": "h264", "Height": 1080}, {"Type": "Audio", "Codec": "ac3", "Language": "fre"},
        ],
    }
    episodes = [
        {"Id": item_id, "Type": "Episode", "Name": name, "SeriesId": "new-series", "SeriesName": "Test Series",
         "ParentIndexNumber": 1, "IndexNumber": number, "RunTimeTicks": LENGTH}
        for number, (item_id, name) in enumerate((("new-episode", "The First One"), ("kept-episode", "The Second One")), 1)
    ]
    items = [
        {"Id": "new-film", "Type": "Movie", "Name": "Test Movie", "RunTimeTicks": LENGTH, "Genres": ["Drama"], "MediaSources": [film_file]},
        {"Id": "new-series", "Type": "Series", "Name": "Test Series", "Genres": ["Comedy"]},
        *episodes,
    ]
    services.gives["/Library/VirtualFolders"] = []
    services.gives["/Items"] = shelf(items)
    services.gives["/Shows/new-series/Episodes"] = {"Items": episodes}


async def _said(db) -> list[tuple]:
    db.expire_all()
    return sorted(tuple(row) for row in await db.execute(select(
        PlaybackSession.session_key, PlaybackSession.item_id, PlaybackSession.series_id, PlaybackSession.genres,
        PlaybackSession.runtime_ticks, func.coalesce(PlaybackSession.language_certain, False),
    )))


async def test_a_pass_during_a_recalculation_leaves_the_history_to_the_next_one(db_session, services, told, monkeypatch):  # noqa: F811
    """The titles are not relinked, and nothing is written of the films that seem gone."""
    monkeypatch.setattr(_waits, "_until", {})
    _media_server(services)
    db_session.add_all(_history())
    await db_session.commit()

    async with asyncio.timeout(60), recalculation(db_session):
        await _hours(db_session, 1)
    said = await _said(db_session)
    assert {item_id for _, item_id, *_ in said} == {"old-film", "old-episode", "kept-episode"}
    assert ("film", "old-film", None, None, None, False) in said
    monkeypatch.setattr(_waits, "_until", {})  # a day later
    await _hours(db_session, 1)

    assert {item_id for _, item_id, *_ in await _said(db_session)} == {"new-film", "new-episode", "kept-episode"}
    assert told == []


@pytest.mark.parametrize("failing", STEPS)
async def test_the_next_pass_ends_what_a_failed_step_left(db_session, services, told, monkeypatch, failing):  # noqa: F811
    """Whichever step fails first, two passes end where one would have: nothing the other steps
    wrote meanwhile, on titles not relinked yet, had to be undone."""
    monkeypatch.setattr(_waits, "_until", {})
    _media_server(services)
    db_session.add_all(_history())
    await db_session.commit()

    with monkeypatch.context() as broken:
        broken.setattr(background_tasks, failing, AsyncMock(side_effect=ValueError))
        await _hours(db_session, 1)
    assert [alert["step"] for alert in told] == [failing]
    monkeypatch.setattr(_waits, "_until", {})  # a day later
    await _hours(db_session, 1)

    assert await _said(db_session) == [
        ("episode", "new-episode", "new-series", "Comedy", None, False),
        ("film", "new-film", None, None, None, True),
        ("js_episode", "new-episode", "new-series", "Comedy", LENGTH, False),
        ("js_kept", "kept-episode", "new-series", "Comedy", LENGTH, False),
    ]
