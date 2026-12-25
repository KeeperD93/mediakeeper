"""The plays the rules read, from their rows: those of the player, and those of everybody else."""
from collections.abc import Iterable
from datetime import datetime, tzinfo

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.playback import (
    AUDIO_ITEM_TYPES,
    IMPORTED_SESSION_KEY_PREFIXES,
    TICKS_PER_SECOND,
    WATCH_ITEM_TYPES,
)
from core.datetimes import to_utc
from models.playback_stats import PlaybackSession
from services.instance_time import to_local
from services.portal._watch_threshold import WATCHED_THRESHOLD
from services.portal.achievements_utils import _session_duration_seconds
from services.portal.exclusions import load_exclusion_entries, title_filters

from ._others import Everybody, OtherPlay, Others
from ._play import Play, is_playing, length_unknown
from ._player import ALWAYS

PLAY_COLUMNS = (
    PlaybackSession.session_key,
    PlaybackSession.user_id,
    PlaybackSession.item_id,
    PlaybackSession.item_type,
    PlaybackSession.item_name,
    PlaybackSession.series_name,
    PlaybackSession.series_id,
    PlaybackSession.season_number,
    PlaybackSession.episode_number,
    PlaybackSession.library_name,
    PlaybackSession.library_id,
    PlaybackSession.genres,
    PlaybackSession.audio_language,
    PlaybackSession.subtitle_language,
    PlaybackSession.resolution,
    PlaybackSession.started_at,
    PlaybackSession.last_seen_at,
    PlaybackSession.ended_at,
    PlaybackSession.completed_at,
    PlaybackSession.duration_ticks,
    PlaybackSession.position_ticks,
    PlaybackSession.watched_seconds,
    PlaybackSession.exclusive_seconds,
    PlaybackSession.watched_by_hour,
    PlaybackSession.measured,
    PlaybackSession.runtime_ticks,
    PlaybackSession.file_name,
    PlaybackSession.language_certain,
)


def finished_at(row) -> datetime | None:
    """When the title counted as watched. The collector says it of the plays it measured; an
    imported one, known by its played time alone, needs that time to reach the end."""
    if row.completed_at or not row.runtime_ticks or row.item_type not in WATCH_ITEM_TYPES:
        return to_utc(row.completed_at)
    imported = row.session_key.startswith(IMPORTED_SESSION_KEY_PREFIXES)
    reached = row.watched_seconds * TICKS_PER_SECOND >= row.runtime_ticks * WATCHED_THRESHOLD
    return to_utc(row.ended_at) if imported and reached else None


def _may_have_finished_at(row) -> datetime | None:
    """The same of somebody else's play, for whoever claims to come first: what nobody knows is no proof."""
    return to_utc(row.ended_at) if length_unknown(row) else None


def play_of(row, zone: tzinfo) -> Play:
    started = to_utc(row.started_at)
    return Play(
        session_key=row.session_key,
        user_id=row.user_id,
        item_id=row.item_id,
        item_type=row.item_type,
        item_name=row.item_name,
        series_name=row.series_name,
        series_id=row.series_id,
        season_number=row.season_number,
        episode_number=row.episode_number,
        library_name=row.library_name,
        library_id=row.library_id,
        genres=row.genres,
        audio_language=row.audio_language,
        subtitle_language=row.subtitle_language,
        resolution=row.resolution,
        started_at=started,
        ended_at=to_utc(row.ended_at),
        completed_at=finished_at(row),
        watched_seconds=row.watched_seconds,
        watched_by_hour=row.watched_by_hour,
        counted_seconds=_session_duration_seconds(row),
        measured=row.measured,
        runtime_ticks=row.runtime_ticks,
        length_ticks=row.duration_ticks or row.runtime_ticks,
        file_name=row.file_name,
        language_certain=row.language_certain,
        local_start=to_local(started, zone),
    )


def on_clock(plays: Iterable[Play], zone: tzinfo) -> list[Play]:
    """The same plays on the clock of another zone."""
    return [play._replace(local_start=to_local(play.started_at, zone)) for play in plays]


# As long as a play runs, the last moment it was seen. An imported one has always ended.
_UNTIL = func.coalesce(
    PlaybackSession.ended_at, PlaybackSession.last_seen_at, PlaybackSession.started_at,
).label("ended_at")
_THEIR_TITLES = (
    PlaybackSession.item_id, PlaybackSession.completed_at, PlaybackSession.watched_seconds, PlaybackSession.measured,
    PlaybackSession.session_key, PlaybackSession.item_type, PlaybackSession.runtime_ticks,
)


def _other_play(row) -> OtherPlay:
    completed = finished_at(row)
    return OtherPlay(
        row.item_id, to_utc(row.started_at), to_utc(row.ended_at) or ALWAYS,
        completed or _may_have_finished_at(row), row.watched_seconds, row.measured, may_have_ended=not completed and length_unknown(row),
    )


async def load_others(
    db: AsyncSession, played: ColumnElement[bool], excluded: list[dict], *, titles: bool = True,
) -> Others:
    """What everybody but this player watched: the clause negated, so both sides agree on where
    one player stops. A profile sharing their media server account is somebody else.

    The plays of the whole instance, at each check: no more of them is read than what is asked for.
    Without ``titles``, only when they were."""
    rows = (await db.execute(select(PlaybackSession.started_at, _UNTIL, *(_THEIR_TITLES if titles else ())).where(
        ~played, PlaybackSession.item_type.not_in(AUDIO_ITEM_TYPES),
        *title_filters(PlaybackSession.item_name, excluded),
    ))).all()
    if not titles:
        return Others([OtherPlay("", to_utc(row.started_at), to_utc(row.ended_at) or ALWAYS) for row in rows])
    return Others([_other_play(row) for row in rows])


async def load_everybody(db: AsyncSession, now: datetime, every_title: bool) -> Everybody:
    """The same for whoever comes: every play once, with who bears it (``playback_owner.load_bearers``). Read
    again about the same ``now``, it is the same whatever was watched meanwhile."""
    excluded = [] if every_title else await load_exclusion_entries(db)
    rows = await db.execute(
        select(
            PlaybackSession.user_id, PlaybackSession.user_name, PlaybackSession.started_at, _UNTIL, PlaybackSession.ended_at.label("closed_at"),
            *_THEIR_TITLES,
        )
        .where(PlaybackSession.item_type.not_in(AUDIO_ITEM_TYPES), *title_filters(PlaybackSession.item_name, excluded))
        .order_by(PlaybackSession.started_at)
    )
    known: dict[tuple[str, str], tuple[str, str]] = {}
    plays, bearers = [], []
    for row in rows:
        bearer, play = (row.user_id, row.user_name), _other_play(row)
        if play.started_at and play.started_at > now:
            continue
        bearers.append(known.setdefault(bearer, bearer))
        # Of one that went on then, nothing tells how much had been watched.
        plays.append(play._replace(watched_seconds=0) if is_playing(play.started_at, to_utc(row.closed_at), now) else play)
    return Everybody(plays, bearers)
