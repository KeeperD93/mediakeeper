"""Reads what the libraries hold of the series one player watched, and the libraries they may have seen whole."""
from collections import defaultdict
from collections.abc import Collection, Mapping, Sequence
from dataclasses import replace
from datetime import datetime, timedelta

from sqlalchemy import ColumnElement, Row, exists, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.libraries import LISTED_COLLECTION_TYPES
from constants.tmdb_status import TMDB_TERMINAL_STATUSES
from core.datetimes import to_utc
from models.library_title import LibraryTitle
from models.playback_stats import LibraryCache
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.finished_series import FinishedSeries
from models.portal.series_outline import SeriesOutline
from services.portal.exclusions import title_filters
from services.title_evidence import plain
from services.watchlist_scanner import get_scan_results

from ._finished import Kept
from ._play import EPISODE, plain_name
from ._player import Player
from ._shared import Shared
from ._works import SETTLING, Inventory, Library

_TITLE_COLUMNS = (
    LibraryTitle.id, LibraryTitle.library_id, LibraryTitle.item_id, LibraryTitle.item_type, LibraryTitle.name,
    LibraryTitle.series_id, LibraryTitle.series_key, LibraryTitle.season_number, LibraryTitle.episode_number,
    LibraryTitle.last_episode_number, LibraryTitle.runtime_ticks, LibraryTitle.tmdb_id,
    LibraryTitle.released_at, LibraryTitle.arrived_at, LibraryTitle.missed_readings,
)
# One title in so many, wherever it stands in a library: one never watched tells that the library was
# not seen whole, without reading the rest of it.
_ONE_IN = 101
# The scan of the series is daily: past that, it did not run, or TMDB did not answer it.
_SCAN_STANDS_FOR = timedelta(days=2)


async def load_libraries(db: AsyncSession) -> list[Library]:
    return [
        Library(row.lib_id, row.collection_type, to_utc(row.listed_at), row.complete_readings, row.quiet_readings)
        for row in await db.execute(select(
            LibraryCache.lib_id, LibraryCache.collection_type, LibraryCache.listed_at,
            LibraryCache.complete_readings, LibraryCache.quiet_readings,
        ))
        if row.collection_type in LISTED_COLLECTION_TYPES
    ]


async def with_inventory(
    shared: Shared, user_id: int, player: Player, excluded: list[dict], *, whole_libraries: bool,
) -> Player:
    """What the admin left out of the statistics is not asked for: its plays are not counted either."""
    db = shared.db
    libraries = await shared.once(load_libraries)
    kept = title_filters(LibraryTitle.name, excluded)
    watched = _numbers_watched(player)
    titles = await _series_watched(db, player, watched, kept)
    player = replace(player, inventory=Inventory(
        libraries=libraries,
        titles=titles,
        has_aged=await shared.once(_has_aged, player.now),
        index=await _index_of(db, {title.series_id for title in titles if title.tmdb_id}),
        awaited=await _awaited(shared, [title for title in titles if title.tmdb_id], player.now),
        outlines=await _outlines(db, watched, titles),
        kept=await _kept(db, user_id),
    ))
    judged = {library.lib_id for library in libraries if whole_libraries and library.is_all_there(player.now)}
    return await _with_libraries(db, player, judged, kept) if judged else player


async def _has_aged(db: AsyncSession, now: datetime) -> bool:
    return bool(await db.scalar(select(exists().where(
        LibraryTitle.item_type == EPISODE, LibraryTitle.arrived_at <= now - SETTLING,
    ))))


def _numbers_watched(player: Player) -> dict[int, set[str]]:
    """The series they finished an episode of, by the TMDB number the title index gives or gave them: every
    name and id these were played under."""
    watched = defaultdict(set)
    for play in player.finished:
        if number := player.series_number(play):
            watched[number].update(clue for clue in (play.series_id, plain_name(play.series_name)) if clue)
    return watched


async def _outlines(
    db: AsyncSession, watched: Mapping[int, set[str]], titles: Sequence[Row],
) -> dict[int, dict[int, list[int] | None]]:
    """Of those no title may be of: without a number, one that bears the name or the id of a series can be."""
    held = {title.tmdb_id for title in titles}
    unnumbered = {clue for title in titles if not title.tmdb_id for clue in (title.series_id, title.series_key)}
    gone = [number for number, clues in watched.items() if number not in held and clues.isdisjoint(unnumbered)]
    rows = await db.execute(select(SeriesOutline.tmdb_id, SeriesOutline.seasons, SeriesOutline.held).where(
        SeriesOutline.tmdb_id.in_(gone), SeriesOutline.seasons.is_not(None),
    ))
    return {
        number: {int(season): episodes for season, episodes in seasons.items()} for number, seasons, held in rows
        if not goes_beyond(held, seasons)
    }


def goes_beyond(held: Mapping[str, list[int]] | None, listed: Mapping[str, list[int] | None]) -> bool:
    """Whether a library held an episode TMDB does not list: it numbered them otherwise, or took the series for another."""
    return any(
        season not in listed or not set(episodes) <= set(listed[season] or episodes) for season, episodes in (held or {}).items()
    )


async def _kept(db: AsyncSession, user_id: int) -> list[Kept]:
    rows = await db.execute(
        select(FinishedSeries.series_key, FinishedSeries.season_number, FinishedSeries.plays)
        .where(FinishedSeries.user_id == user_id).order_by(FinishedSeries.id)
    )
    return [Kept(key, season, frozenset(plays)) for key, season, plays in rows]


async def _with_libraries(
    db: AsyncSession, player: Player, library_ids: set[str], kept: list[ColumnElement[bool]],
) -> Player:
    """With every title of those they may have seen whole."""
    async def reading(ids: set[str], *some: ColumnElement[bool]) -> Player:
        """The same player, these titles added."""
        rows = (await db.execute(select(*_TITLE_COLUMNS).where(LibraryTitle.library_id.in_(ids), *some, *kept))).all()
        titles = {title.id: title for title in (*player.inventory.titles, *rows)}
        return replace(player, inventory=replace(player.inventory, titles=list(titles.values())))

    sampled = await reading(library_ids, LibraryTitle.id % _ONE_IN == 0)
    works, seen = sampled.proofs.works, sampled.proofs.seen
    whole = library_ids - {
        title.library_id for title in sampled.inventory.titles if (work := works.of(title)) and work not in seen
    }
    if not whole:
        return player
    player = await reading(whole)
    return replace(player, inventory=replace(player.inventory, whole=whole))


async def _series_watched(
    db: AsyncSession, player: Player, their_numbers: Collection[int], kept: list[ColumnElement[bool]],
) -> Sequence[Row]:
    """Every episode of the series they finished one of, whatever name or id a library gives it: the TMDB
    number links them, and can bring a name nobody had."""
    watched = [play for play in player.finished if play.item_type == EPISODE]
    names = {plain_name(play.series_name) for play in watched} - {""}
    ids = {play.series_id for play in watched} - {None}
    numbers = set(their_numbers)
    while True:
        theirs = (LibraryTitle.item_type == EPISODE, or_(
            LibraryTitle.series_key.in_(names), LibraryTitle.series_id.in_(ids), LibraryTitle.tmdb_id.in_(numbers),
        ))
        found = (await db.execute(select(LibraryTitle.tmdb_id, LibraryTitle.series_key).where(*theirs).distinct())).all()
        known = len(names) + len(numbers)
        numbers |= {row.tmdb_id for row in found if row.tmdb_id}
        names |= {row.series_key for row in found if row.series_key}
        if len(names) + len(numbers) == known:
            return (await db.execute(select(*_TITLE_COLUMNS).where(*theirs, *kept))).all()


async def _index_of(db: AsyncSession, series_ids: Collection[str]) -> dict[str, tuple[int, str | None]]:
    rows = await db.execute(
        select(EmbyTmdbIndex.emby_item_id, EmbyTmdbIndex.tmdb_id, EmbyTmdbIndex.title)
        .where(EmbyTmdbIndex.emby_item_id.in_(series_ids), EmbyTmdbIndex.media_type == "tv")
    )
    return {item_id: (tmdb_id, plain(name) or None) for item_id, tmdb_id, name in rows}


def scan_stands(scan: dict, now: datetime) -> bool:
    return abs(now.timestamp() - (scan.get("told_at") or 0)) <= _SCAN_STANDS_FOR.total_seconds()


async def _awaited(shared: Shared, titles: Collection[Row], now: datetime) -> set[tuple[int, int]] | None:
    """From the daily scan of the series: the seasons with an episode the library lacks, to come or out for
    less than two weeks. The media server may have stopped listing one, its disk off, that is still asked for.
    And all those of a series TMDB never told about.

    ``None`` without a scan of these days, which is not that nothing is to come. Either way round: made under a
    clock ahead, it would stand until that day.
    """
    if not titles:
        return set()
    numbers, scan = {title.tmdb_id for title in titles}, await shared.once(get_scan_results)
    if not scan_stands(scan, now):
        return None
    day, untold = (now - SETTLING).date().isoformat(), numbers.difference(scan.get("told", ()))
    return {(title.tmdb_id, title.season_number) for title in titles if title.tmdb_id in untold} | {
        (series["tmdb_id"], season)
        for series in (*scan.get("series", ()), *scan.get("away", ())) if series.get("tmdb_id") in numbers
        for season in _seasons_to_come(series, day)
    }


def _seasons_to_come(series: dict, day: str) -> set[int]:
    """Those with an episode to come, or that came out after ``day``. One without a date may be, until its series
    ends or goes on without it."""
    episodes = [
        ((season.get("season") or 0, episode.get("episode") or 0), episode)
        for season in series.get("seasons", ()) for episode in season.get("episodes", ())
    ]
    out = max((place for place, episode in episodes if (episode.get("air_date") or "~") <= day), default=(0, 0))
    ended = (series.get("status") or "").lower() in TMDB_TERMINAL_STATUSES
    return {
        place[0] for place, episode in episodes if episode.get("status") != "present"
        and (episode["air_date"] > day if episode.get("air_date") else not ended and place > out)
    }
