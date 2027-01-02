"""Reads one player for the rules asked: each table once, whatever the number of rules."""
from collections import defaultdict
from collections.abc import Awaitable, Callable, Collection, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, tzinfo
from typing import NamedTuple

from sqlalchemy import ColumnElement, Row, or_, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from constants.libraries import LISTED_COLLECTION_TYPES, SETTLED_READINGS
from core.datetimes import to_utc
from core.ttl_cache import TTLCache
from models.library_title import LibraryTitle
from models.playback_stats import LibraryCache, PlaybackPauseEvent, PlaybackSession
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.profile import UserProfile
from models.portal.removed_title import RemovedTitle
from models.portal.xp_ledger import XpLedger
from services.instance_time import get_instance_zone
from services.library_access import load_library_access
from services.portal.achievements_utils import (
    PlayerIdentity,
    _normalize_library_name,
    _player_identity,
)
from services.portal.exclusions import load_exclusion_entries, title_filters
from services.portal.monthly_ranking import finished_month_rankings, podiums_of
from services.portal.playback_owner import load_bearers, played_by
from services.portal.played_ids import played_ids
from services.portal.streak_pauses import load_paused_days

from ._counters import COUNTERS, count_counters, date_counters
from ._doubts import find_doubts
from ._inventory import with_inventory
from ._play import Break, Title, plain_name, same_name
from ._player import Need, Player
from ._registry import RULES
from ._rows import PLAY_COLUMNS, load_everybody, load_others, play_of
from ._shared import Shared

_SERIES = "tv"
# Every message of the chat asks for it, and it adds up the XP of everybody: read once a minute for them all.
_rankings = TTLCache(ttl_seconds=60)


async def load_player(
    db: AsyncSession, user_id: int, keys: Collection[str], *,
    now: datetime | None = None, dated: bool = False, every_title: bool = False, shared: Shared | None = None,
) -> Player | None:
    """What the rules ``keys`` need of this player, ``None`` when no play can be theirs.

    ``dated`` also reads the moments a check has no use for: when each request was made, each
    list shared, each level reached, and what tells that some are lost. ``every_title`` keeps those
    the admin left out, which no rule counts any more. ``shared``, when many are loaded: what is the same
    for all is read once. Trophies held and those required are the caller's to add.
    """
    identity = await _player_identity(db, user_id)
    played = played_by(PlaybackSession, *identity)
    if played is None:
        return None
    theirs, now = None, now or datetime.now(UTC)
    if shared:
        theirs = (await shared.once(load_bearers)).get(user_id, frozenset())
        played = tuple_(PlaybackSession.user_id, PlaybackSession.user_name).in_(sorted(theirs))
    else:
        shared = Shared(db)
    asked = _Asked(
        shared=shared, user_id=user_id, identity=identity, keys=keys, dated=dated, now=now, played=played, theirs=theirs,
        excluded=[] if every_title else await shared.once(load_exclusion_entries), zone=await shared.once(get_instance_zone),
    )
    needs = {need for key in keys for need in RULES[key].needs}
    fields: dict = {}
    for need, read in _READERS.items():
        if need in needs:
            fields |= await read(asked)
    if dated:
        fields["doubts"] = await find_doubts(shared, user_id, identity, needs)
    player = Player(now=now, zone=asked.zone, **fields)
    if Need.INVENTORY in needs:
        # What to read of the libraries depends on what was played.
        player = await with_inventory(shared, user_id, player, asked.excluded, whole_libraries=Need.WHOLE_LIBRARIES in needs)
    return player


@dataclass(frozen=True)
class _Asked:
    """Who is read, and what every reader below needs to know of it."""

    shared: Shared
    user_id: int
    identity: PlayerIdentity
    keys: Collection[str]
    dated: bool
    now: datetime
    played: ColumnElement[bool]
    # Who their plays bear, when they are not the only one read.
    theirs: Collection[tuple[str, str]] | None
    excluded: list[dict]
    zone: tzinfo

    @property
    def db(self) -> AsyncSession:
        return self.shared.db


async def _plays(asked: _Asked) -> dict:
    """Oldest first and the undated ones last. The database says which titles the admin excluded: its
    own letter case decides, here as in the statistics."""
    rows = sorted((await asked.db.execute(
        select(*PLAY_COLUMNS).where(asked.played, *title_filters(PlaybackSession.item_name, asked.excluded))
        .order_by(PlaybackSession.started_at, PlaybackSession.id)
    )).all(), key=lambda row: row.started_at is None)
    return {"plays": [play_of(row, asked.zone) for row in rows]}


async def _titles(asked: _Asked) -> dict:
    return {"titles": await load_titles(asked.db, asked.played)}


async def load_titles(db: AsyncSession, played: ColumnElement[bool]) -> dict[str, Title]:
    """What is known of the films and the series that ``played`` keeps the plays of, by item id."""
    titles: dict[str, Title] = {}
    held: dict[str, list[Row]] = defaultdict(list)
    for row in await db.execute(
        select(
            LibraryTitle.item_id, LibraryTitle.name, LibraryTitle.series_id, LibraryTitle.series_key, LibraryTitle.runtime_ticks,
            LibraryTitle.tmdb_id,
        ).where(LibraryTitle.item_id.in_(select(PlaybackSession.item_id).where(played)))
    ):
        held[row.series_id or row.item_id].append(row)
    # The index last: a title back in the library is no longer a removed one.
    for model in (RemovedTitle, EmbyTmdbIndex):
        rows = (await db.execute(select(
            model.emby_item_id, model.production_year, model.original_language, model.date_created,
            model.collection_id, model.title, model.media_type, model.enriched_at, model.tmdb_id, model.genre_ids,
            model.christmas,
        ).where(model.emby_item_id.in_(select(played_ids(played).c.item_id))))).all()
        titles |= {
            item_id: Title(
                year, language if enriched_at else None, to_utc(created), collection, removed=model is RemovedTitle, name=name,
                is_series=media_type == _SERIES, asked=enriched_at is not None, tmdb_id=tmdb_id, genre_ids=genre_ids,
                christmas=christmas, lengths=_lengths(held.get(item_id, ()), name, tmdb_id),
            )
            for item_id, year, language, created, collection, name, media_type, enriched_at, tmdb_id, genre_ids, christmas in rows
        }
    return titles


def _lengths(held: Iterable[Row], name: str | None, tmdb_id: int) -> dict[str, int | None]:
    """How long what the libraries hold under an id lasts, when it is the title of this name or of this number.
    They and the index are not read at the same time: an id dealt anew is the former title of one and the new
    title of the other. A title renamed keeps its number."""
    return {
        row.item_id: row.runtime_ticks for row in held
        if row.tmdb_id == tmdb_id or (row.series_key == plain_name(name) if row.series_id else same_name(name, row.name))
    }


async def _others(asked: _Asked) -> dict:
    if asked.theirs is not None:
        return {"others": (await asked.shared.once(load_everybody, asked.now, not asked.excluded)).but(asked.theirs)}
    titles = any(Need.THEIR_TITLES in RULES[key].needs for key in asked.keys)
    return {"others": await load_others(asked.db, asked.played, asked.excluded, titles=titles)}


async def _paused_days(asked: _Asked) -> dict:
    return {"paused_days": await asked.shared.once(load_paused_days)}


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
    """Without those the media server closes to this player: they could never have seen a title there."""
    everything = await asked.shared.once(_known_libraries)
    access = await asked.shared.once(load_library_access)
    libraries = {
        row.lib_id: _normalize_library_name(row.name) for row in everything
        if row.to_watch and not access.is_closed(asked.identity.emby_user_id, row.lib_id, row.name)
    }
    return {"libraries": libraries, "other_libraries": {row.lib_id for row in everything} - libraries.keys()}


class _Library(NamedTuple):
    lib_id: str
    name: str
    # Whether titles can be watched there.
    to_watch: bool


async def _known_libraries(db: AsyncSession) -> list[_Library]:
    """Neither the music nor a library that holds nothing has titles to watch. Found empty is not enough:
    the media server says so of any until it has read it, and while its disk is not up. It takes seven
    days of complete readings, and no figure come since without the titles."""
    may_hold_titles = or_(
        select(LibraryTitle.id).where(LibraryTitle.library_id == LibraryCache.lib_id).exists(),
        LibraryCache.complete_readings.is_(None), LibraryCache.complete_readings < SETTLED_READINGS,
        LibraryCache.updated_at != LibraryCache.listed_at,
    )
    rows = await db.execute(select(
        LibraryCache.lib_id, LibraryCache.name, LibraryCache.collection_type, may_hold_titles.label("may_hold_titles"),
    ))
    return [
        _Library(row.lib_id, row.name, bool(row.may_hold_titles) and row.collection_type in LISTED_COLLECTION_TYPES)
        for row in rows
    ]


async def _counters(asked: _Asked) -> dict:
    load = date_counters if asked.dated else count_counters
    return {"counters": await load(asked.db, asked.user_id, [key for key in asked.keys if key in COUNTERS])}


async def _podiums(asked: _Asked) -> dict:
    if asked.dated or asked.theirs is not None:  # a recalculation judges by what the database holds at that moment
        rankings = await asked.shared.once(finished_month_rankings)
    else:
        month = f"{asked.zone} {asked.now.astimezone(asked.zone):%Y-%m}"
        rankings = await _rankings.get_or_set(month, lambda: finished_month_rankings(asked.db))
    return {"podiums": podiums_of(asked.user_id, rankings)}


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
