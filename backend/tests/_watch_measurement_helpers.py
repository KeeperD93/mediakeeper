"""Replay of Emby polls through the real collector, for the watch-time tests."""
from contextlib import ExitStack
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, patch

from sqlalchemy import select

from models.playback_stats import PlaybackCompletion, PlaybackSession
from services.stats_collector import _resume_zones as zones
from services.stats_collector._player_reports import StoredPosition, _writers
from services.stats_collector.collect import collect_active_sessions

TICK = 10_000_000
T0 = datetime(2026, 3, 7, 20, 0, tzinfo=UTC)
STEP = timedelta(seconds=5)


def _emby_date(at: datetime) -> str:
    # Emby writes 7 fractional digits and a trailing Z.
    return at.strftime("%Y-%m-%dT%H:%M:%S.%f") + "0Z"


def emby_session(
    *, at: datetime, position_s: float, paused: bool = False, item: str = "MOVIE-1",
    item_type: str = "Movie", runtime_s: int = 6000, user: str = "EMBY-1",
    session: str = "S-1", silent_since: datetime | None = None, client: str = "Web", device: str = "DEVICE-1",
) -> dict:
    return {
        "Id": session,
        "UserId": user,
        "UserName": "viewer",
        "Client": client,
        "DeviceId": device,
        "DeviceName": "PC",
        "LastActivityDate": _emby_date(silent_since or at),
        "NowPlayingItem": {
            "Id": item, "Name": "Sample title", "Type": item_type, "RunTimeTicks": runtime_s * TICK,
        },
        "PlayState": {"IsPaused": paused, "PositionTicks": int(position_s * TICK)},
    }


def saved(position_s: float, *, played: bool = False, user: str = "EMBY-1", item: str = "MOVIE-1") -> dict:
    """What Emby answers for the resume position of one title."""
    return {(user, item): StoredPosition(int(position_s * TICK), played)}


def saved_by_emby(position_s: float, runtime_s: int, *, item: str = "MOVIE-1") -> dict:
    """What Emby keeps for a player reporting every 10 s: 0 before 3 %, 0 and played past 90 %."""
    reported = position_s - position_s % 10
    if reported < runtime_s * 0.03:
        return saved(0, item=item)
    if reported > runtime_s * 0.90:
        return saved(0, played=True, item=item)
    return saved(reported, item=item)


def library_saves_from(min_pct: float, min_duration_s: int = 120) -> None:
    """The resume settings read for the library of the tests."""
    zones._zones["Films"] = zones.ResumeZone(min_pct, min_duration_s * TICK)


async def poll(
    db, at: datetime, *sessions: dict, stored: dict | None = None, closed: AsyncMock | None = None,
    refresh: AsyncMock | None = None, real_xp: bool = False, file_name: str | None = None,
) -> None:
    """One poll; watch XP and the follow-up of closed rows are left out unless ``real_xp``.

    ``file_name`` is what Emby answers when asked for the file a session plays;
    None, its default, stands for a server that answers no path at all.
    """
    source = {"source": "emby", "url": "http://emby.test", "api_key": "k"}
    with ExitStack() as stack:
        for target, value in (
            ("get_active_media_source", source),
            ("get_raw_sessions", list(sessions)),
            ("fetch_stored_positions", stored or {}),
            ("_session_library", ("Films", "lib-films")),
            ("session_file_name", file_name),
        ):
            stack.enter_context(patch(f"services.stats_collector.collect.{target}", new=AsyncMock(return_value=value)))
        stack.enter_context(patch("services.stats_collector.collect.refresh_resume_zones", new=refresh or AsyncMock()))
        if not real_xp:
            stack.enter_context(patch("services.stats_collector.collect.pay_watch_xp", new=AsyncMock()))
            stack.enter_context(patch("services.stats_collector.collect._after_rows_closed", new=closed or AsyncMock()))
        await collect_active_sessions(db, now=at)


async def rows(db) -> list[PlaybackSession]:
    query = select(PlaybackSession).order_by(PlaybackSession.id).execution_options(populate_existing=True)
    return (await db.execute(query)).scalars().all()


async def completions(db) -> list[PlaybackCompletion]:
    return (await db.execute(select(PlaybackCompletion))).scalars().all()


async def play(db, start: datetime, positions: list[float], step: timedelta, **kw) -> datetime:
    """One poll per position, ``step`` apart; returns the time of the last poll."""
    at = start
    for i, position in enumerate(positions):
        at = start + step * i
        await poll(db, at, emby_session(at=at, position_s=position, **kw))
    return at


async def play_reporting(db, first_position: float, count: int, **kw):
    """``count`` polls of a player reporting every 10 s. Returns (last poll, position, saved position)."""
    item = kw.get("item", "MOVIE-1")
    for i in range(count):
        at, position, position_saved = T0 + STEP * i, first_position + 5 * i, first_position + 10 * (i // 2)
        await poll(db, at, emby_session(at=at, position_s=position, **kw), stored=saved(position_saved, item=item))
    return at, position, position_saved


async def known_application(db) -> None:
    """The player application of the tests, seen saving its position on another title."""
    await play_reporting(db, 1000, 6, item="OTHER", session="S-0")
    assert _writers


async def emby_alone(db, last, position: float, position_saved: float, count: int, **kw):
    """The player is gone: Emby moves the position alone, the saved position stays. Returns (last poll, position)."""
    for i in range(1, count + 1):
        at, moved = last + STEP * i, position + 4.5 * i
        await poll(db, at, emby_session(at=at, position_s=moved, **kw), stored=saved(position_saved))
    return at, moved
