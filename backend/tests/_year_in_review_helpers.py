"""Members, their plays and a clock for the tests of the year in review."""
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from models.playback_stats import PlaybackSession
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from services.instance_time import INSTANCE_TIMEZONE_KEY
from services.portal.year_in_review import get_year_in_review
from services.settings import set_setting
from services.watch_hours import spread_over_hours

TICKS = 10_000_000
HOUR = 3600
PARIS = ZoneInfo("Europe/Paris")


def utc(*moment: int) -> datetime:
    return datetime(*moment, tzinfo=UTC)


def set_clock(monkeypatch, module, moment: datetime) -> None:
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return moment.astimezone(tz)

    monkeypatch.setattr(module, "datetime", Clock)


def play(db, started: datetime | None, *, who: str = "alice", film: int = 1, seconds: int = HOUR, **more) -> PlaybackSession:
    """A film watched to its end, or what ``more`` says of it."""
    ended = started + timedelta(seconds=seconds) if started else None
    row = PlaybackSession(**{
        "session_key": f"{who}-{len(db.new)}-{started}-{film}", "user_id": f"emby-{who}", "user_name": who,
        "item_id": f"film-{film}", "item_name": f"Test Movie {film}", "item_type": "Movie",
        "started_at": started, "last_seen_at": ended, "ended_at": ended, "completed_at": ended, "is_active": False,
        "measured": True, "watched_seconds": seconds, "exclusive_seconds": seconds,
        "watched_by_hour": spread_over_hours(started, seconds) if started else None,
        "duration_ticks": seconds * TICKS, "position_ticks": seconds * TICKS, "file_name": "Test Movie.mkv",
    } | more)
    db.add(row)
    return row


def episode(db, started: datetime, *, show: int = 1, number: int = 1, **more) -> PlaybackSession:
    return play(db, started, **{
        "item_id": f"show-{show}-{number}", "item_name": f"Test Episode {number}", "item_type": "Episode",
        "series_name": f"Test Show {show}", "series_id": f"show-{show}", "season_number": 1, "episode_number": number,
    } | more)


def imported(db, started: datetime | None, **more) -> PlaybackSession:
    """From another tool: the time played is all it knows."""
    return play(db, started, **{
        "session_key": f"jsplugin_{len(db.new)}-{started}", "measured": False, "completed_at": None, "duration_ticks": 0, "file_name": None,
    } | more)


def in_index(db, item_id: str, tmdb_id: int, title: str, **more) -> None:
    media_type = "tv" if item_id.startswith("show") else "movie"
    db.add(EmbyTmdbIndex(**{"emby_item_id": item_id, "tmdb_id": tmdb_id, "media_type": media_type, "title": title} | more))


async def in_paris(db) -> None:
    await set_setting(db, INSTANCE_TIMEZONE_KEY, "Europe/Paris")


async def review_of(db, member, year: int | None = None, **more) -> dict | None:
    await db.commit()
    return await get_year_in_review(db, *member, year, **more)
