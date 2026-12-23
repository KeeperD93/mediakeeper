"""Reads one player for the rules asked: each table once, whatever the number of rules."""
from collections.abc import Awaitable, Callable, Collection, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, tzinfo

from sqlalchemy import ColumnElement, and_, func, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from constants.playback import (
    IMPORTED_SESSION_KEY_PREFIXES,
    TICKS_PER_SECOND,
    WATCH_ITEM_TYPES,
)
from core.datetimes import to_utc
from models.playback_stats import LibraryCache, PlaybackPauseEvent, PlaybackSession
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.profile import UserProfile
from models.portal.removed_title import RemovedTitle
from models.portal.xp_ledger import XpLedger
from services.instance_time import get_instance_zone, to_local
from services.portal._watch_threshold import WATCHED_THRESHOLD
from services.portal.achievements_utils import (
    PlayerIdentity,
    _normalize_library_name,
    _player_identity,
    _session_duration_seconds,
)
from services.portal.exclusions import load_exclusion_entries, title_filters
from services.portal.monthly_ranking import contested_ranks, finished_month_rankings
from services.portal.playback_owner import played_by, single_holder_ids
from services.portal.played_ids import played_ids
from services.portal.streak_pauses import load_paused_days
from services.portal.xp_boost import WATCHABLE_COLLECTION_TYPES

from ._counters import COUNTERS, count_counters, date_counters
from ._doubts import find_doubts
from ._player import Break, Need, OtherPlay, Others, Play, Player, Title
from ._registry import RULES

_PLAY_COLUMNS = (
    PlaybackSession.session_key,
    PlaybackSession.user_id,
    func.lower(PlaybackSession.user_name).label("player_name"),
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
)


# What a library of films and series both is filed under: the media server gives it no type.
_MIXED_COLLECTION_TYPES = ("mixed", "unknown", "", None)
_SERIES = "tv"


async def load_player(
    db: AsyncSession, user_id: int, keys: Collection[str], *,
    now: datetime | None = None, dated: bool = False,
) -> Player | None:
    """What the rules ``keys`` need of this player, ``None`` when no play can be theirs.

    ``dated`` also reads the moments a check has no use for: when each request was made, each
    list shared, each level reached, and what tells that some are lost. Trophies held and the
    catalogue are the caller's to add.
    """
    identity = await _player_identity(db, user_id)
    played = played_by(PlaybackSession, *identity)
    if played is None:
        return None
    asked = _Asked(
        db=db, user_id=user_id, identity=identity, keys=keys, dated=dated, played=played,
        excluded=await load_exclusion_entries(db), zone=await get_instance_zone(db),
    )
    needs = {need for key in keys for need in RULES[key].needs}
    fields: dict = {}
    for need, read in _READERS.items():
        if need in needs:
            fields |= await read(asked)
    if dated:
        fields["doubts"] = await find_doubts(db, user_id, identity, needs)
    return Player(now=now or datetime.now(UTC), zone=asked.zone, **fields)


async def load_plays(
    db: AsyncSession, played: ColumnElement[bool], excluded: list[dict], zone: tzinfo,
) -> tuple[list[Play], list[Play]]:
    """The plays that count, then every play, both oldest first and the undated ones last.

    The database says which titles the admin excluded: its own letter case decides, here as in
    the statistics."""
    counts = and_(true(), *title_filters(PlaybackSession.item_name, excluded))
    rows = sorted((await db.execute(
        select(*_PLAY_COLUMNS, counts.label("counts")).where(played)
        .order_by(PlaybackSession.started_at, PlaybackSession.id)
    )).all(), key=lambda row: row.started_at is None)
    every_play = [_play(row, zone) for row in rows]
    return [play for play, row in zip(every_play, rows, strict=True) if row.counts], every_play


def finished_at(row) -> datetime | None:
    """When the title counted as watched. The collector says it of the plays it measured; an
    imported one, known by its played time alone, needs that time to reach the end."""
    if row.completed_at or not row.runtime_ticks or row.item_type not in WATCH_ITEM_TYPES:
        return to_utc(row.completed_at)
    imported = row.session_key.startswith(IMPORTED_SESSION_KEY_PREFIXES)
    reached = row.watched_seconds * TICKS_PER_SECOND >= row.runtime_ticks * WATCHED_THRESHOLD
    return to_utc(row.ended_at) if imported and reached else None


def _play(row, zone: tzinfo) -> Play:
    started = to_utc(row.started_at)
    return Play(
        session_key=row.session_key,
        user_id=row.user_id,
        player_name=row.player_name,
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
        local_start=to_local(started, zone),
    )


def on_clock(plays: Iterable[Play], zone: tzinfo) -> list[Play]:
    """The same plays on the clock of another zone."""
    return [play._replace(local_start=to_local(play.started_at, zone)) for play in plays]


async def load_others(db: AsyncSession, played: ColumnElement[bool], live: bool = True) -> Others:
    """Every play that is not this player's: the clause negated, so both sides agree on where
    one player stops. A profile sharing their media server account is somebody else.
    ``live`` is the one ``played`` was built with."""
    rows = (await db.execute(select(
        PlaybackSession.user_id, func.lower(PlaybackSession.user_name).label("player_name"), PlaybackSession.item_id,
        PlaybackSession.started_at, PlaybackSession.ended_at, PlaybackSession.completed_at,
        PlaybackSession.session_key, PlaybackSession.item_type, PlaybackSession.runtime_ticks,
        PlaybackSession.watched_seconds,
    ).where(~played))).all()
    return Others(
        [OtherPlay(
            row.user_id, row.player_name, row.item_id, to_utc(row.started_at), to_utc(row.ended_at), finished_at(row),
        ) for row in rows],
        await single_holder_ids(db, live),
    )


@dataclass(frozen=True)
class _Asked:
    """Who is read, and what every reader below needs to know of it."""

    db: AsyncSession
    user_id: int
    identity: PlayerIdentity
    keys: Collection[str]
    dated: bool
    played: ColumnElement[bool]
    excluded: list[dict]
    zone: tzinfo


async def _plays(asked: _Asked) -> dict:
    plays, every_play = await load_plays(asked.db, asked.played, asked.excluded, asked.zone)
    return {"plays": plays, "every_play": every_play}


async def _titles(asked: _Asked) -> dict:
    titles: dict[str, Title] = {}
    # The index last: a title back in the library is no longer a removed one.
    for model in (RemovedTitle, EmbyTmdbIndex):
        rows = (await asked.db.execute(select(
            model.emby_item_id, model.production_year, model.original_language, model.date_created,
            model.collection_id, model.title, model.media_type, model.enriched_at,
        ).where(model.emby_item_id.in_(select(played_ids(asked.played).c.item_id))))).all()
        titles |= {
            item_id: Title(
                year, language, to_utc(created), collection, removed=model is RemovedTitle, name=name,
                is_series=media_type == _SERIES, asked=enriched_at is not None,
            )
            for item_id, year, language, created, collection, name, media_type, enriched_at in rows
        }
    return {"titles": titles}


async def _others(asked: _Asked) -> dict:
    return {"others": await load_others(asked.db, asked.played, asked.identity.live)}


async def _paused_days(asked: _Asked) -> dict:
    return {"paused_days": await load_paused_days(asked.db)}


async def _breaks(asked: _Asked) -> dict:
    """The pauses that ended. The admin's list holds here too: a pause on an intro or a theme
    song cannot count."""
    rows = (await asked.db.execute(
        select(
            PlaybackPauseEvent.item_id, PlaybackPauseEvent.pause_started_at, PlaybackPauseEvent.resumed_at,
            PlaybackPauseEvent.duration_seconds,
        )
        .where(
            played_by(PlaybackPauseEvent, *asked.identity),
            PlaybackPauseEvent.resumed_at.isnot(None),
            *title_filters(PlaybackPauseEvent.item_name, asked.excluded),
        )
        .order_by(PlaybackPauseEvent.resumed_at)
    )).all()
    return {"breaks": [
        Break(item_id, paused, resumed, seconds) for item_id, paused_at, resumed_at, seconds in rows
        if (paused := to_utc(paused_at)) and (resumed := to_utc(resumed_at))
    ]}


async def _libraries(asked: _Asked) -> dict:
    """Neither the music nor a library that holds nothing: no title could be watched there."""
    rows = (await asked.db.execute(select(
        LibraryCache.lib_id, LibraryCache.name, LibraryCache.collection_type, LibraryCache.total_items,
        (func.coalesce(LibraryCache.count_movies, 0) + func.coalesce(LibraryCache.count_episodes, 0)).label("titles"),
    ))).all()
    return {"libraries": {
        row.lib_id: _normalize_library_name(row.name) for row in rows
        if (row.titles and row.collection_type in _MIXED_COLLECTION_TYPES)
        or ((row.titles or row.total_items) and row.collection_type in WATCHABLE_COLLECTION_TYPES)
    }}


async def _counters(asked: _Asked) -> dict:
    load = date_counters if asked.dated else count_counters
    return {"counters": await load(asked.db, asked.user_id, [key for key in asked.keys if key in COUNTERS])}


async def _podiums(asked: _Asked) -> dict:
    return {"podiums": contested_ranks(await finished_month_rankings(asked.db)).get(asked.user_id, [])}


async def _profile(asked: _Asked) -> dict:
    # An uploaded picture only: the one of the media server is synced, not chosen.
    row = (await asked.db.execute(select(
        UserProfile.avatar_custom_path, UserProfile.selected_title, UserProfile.created_at,
        UserProfile.level, UserProfile.xp,
    ).where(UserProfile.user_id == asked.user_id))).one()
    gains = (await asked.db.execute(
        select(XpLedger.created_at, XpLedger.xp).where(XpLedger.user_id == asked.user_id)
        .order_by(XpLedger.created_at, XpLedger.id)
    )).all() if asked.dated else []
    return {
        "has_picture": row.avatar_custom_path is not None,
        "wears_title": row.selected_title is not None,
        "joined_at": to_utc(row.created_at),
        "level": row.level,
        "xp": row.xp,
        "xp_gains": [(to_utc(moment), xp) for moment, xp in gains],
    }


_READERS: dict[Need, Callable[[_Asked], Awaitable[dict]]] = {
    Need.PLAYS: _plays,
    Need.TITLES: _titles,
    Need.OTHERS: _others,
    Need.PAUSED_DAYS: _paused_days,
    Need.BREAKS: _breaks,
    Need.LIBRARIES: _libraries,
    Need.COUNTERS: _counters,
    Need.PODIUMS: _podiums,
    Need.PROFILE: _profile,
}
