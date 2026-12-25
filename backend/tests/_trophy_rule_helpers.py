"""Plays and players made by hand, to ask a trophy rule without any database."""
from datetime import UTC, datetime, timedelta, tzinfo

from services.portal.trophy_rules import RULES, Play, Player, on_clock

_A_PLAY = Play(
    session_key="play-1", user_id="emby-alice", item_id="item-1", item_type="Movie", item_name="Test Movie",
    series_name=None, series_id=None, season_number=None, episode_number=None,
    library_name="Movies", library_id="lib-1", genres=None,
    audio_language=None, subtitle_language=None, resolution=None,
    started_at=None, ended_at=None, completed_at=None,
    watched_seconds=60, watched_by_hour=None, counted_seconds=60, measured=True,
    runtime_ticks=None, length_ticks=None, file_name="Test Movie.mkv", language_certain=None, local_start=None,
)


def a_play(started: datetime | None, **fields) -> Play:
    """A one-minute movie watched to the end by Alice, unless told otherwise. It counts at once, to
    keep the expected dates short; what counts, and when, has tests of its own."""
    return _A_PLAY._replace(**{"started_at": started, "completed_at": started, **fields})


def dropped(started: datetime, **fields) -> Play:
    """A movie given up after a minute."""
    return a_play(started, **{"completed_at": None, "ended_at": started + timedelta(minutes=1), **fields})


def player_of(plays: list[Play], zone: tzinfo = UTC, **fields) -> Player:
    """Alice with these plays, given to the rules oldest first on the clock of ``zone``."""
    ordered = sorted(on_clock(plays, zone), key=lambda play: play.started_at or datetime.max.replace(tzinfo=UTC))
    return Player(**{
        "now": datetime(2026, 6, 15, 12, tzinfo=UTC), "zone": zone, "plays": ordered, **fields,
    })


def value_of(key: str, plays: list[Play], zone: tzinfo = UTC, **fields) -> int:
    return RULES[key].read(player_of(plays, zone, **fields)).value
