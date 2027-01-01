"""What the libraries hold, as the hourly pass has just listed it: enough to judge a series without asking the server.

Each library is judged by itself. As long as titles are on their way in one, the right series can be missing there, or
still bear the name of its folder: only its names and its files are looked at, as those of series it could be.
"""
from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping, Set
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from itertools import batched
from typing import cast

from sqlalchemy import Row, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.datetimes import assume_utc
from models.library_title import LibraryTitle
from models.playback_stats import LibraryCache
from services.stats_aggregator.recreated._journal import CHUNK
from services.stats_aggregator.recreated._known import IS_THERE
from services.stats_aggregator.recreated._lookup import MOVIE, Episodes, Found, Number
from services.stats_aggregator.recreated._played import Group, Past
from services.title_evidence import (
    SAME_FILES_RUNTIMES,
    Clues,
    are_same_files,
    compare_series,
)

_NONE = Episodes()
# The media server can show a title under its new id a little before it drops the former.
_ALONG = timedelta(hours=2)
# The libraries a title is in, and when each saw it first.
type Shelves = Mapping[str, datetime]


def pairs_of(group: Group, episodes: Episodes) -> list[tuple[Clues, Clues]]:
    """What was played, next to what stands at the same place."""
    return [(clues, episodes.by_number[place].clues) for place, clues in group.places if place in episodes.by_number]


@dataclass(frozen=True)
class Departures:
    """From which libraries the titles played left, and when, as long as these remember them: a week."""

    left: Mapping[str, Shelves] = field(default_factory=dict)

    def is_copy(self, item_ids: Iterable[str], shelves: Shelves) -> bool:
        """Whether what holds the files played was there beside them, in another library: the title played can still
        come back, or be on its way under another id. In its own library the day proves nothing: made again, a film
        keeps that of the one before."""
        left = [one for item_id in item_ids for one in self.left.get(item_id, {}).items()]
        if not left or not shelves or any(library_id in shelves for library_id, _ in left):
            return False
        return min(shelves.values()) < min(day for _, day in left)


@dataclass(frozen=True)
class Library:
    # The series of the libraries at rest that may be one of those gone: they bear its name, or hold some of its files.
    series: Mapping[str, Episodes] = field(default_factory=dict)
    # Those that bear a name played, in any library.
    named: Mapping[str | None, Set[str]] = field(default_factory=dict)
    # The place of an episode and how long its file lasts, to the tick -> the series that hold it, in any library too.
    files: Mapping[tuple[Number, int], Collection[str]] = field(default_factory=dict)
    # Of each of these series.
    shelves: Mapping[str, Shelves] = field(default_factory=dict)
    departures: Departures = field(default_factory=Departures)

    def held_by(self, group: Group, series_id: str) -> list[tuple[Clues, Clues]]:
        return pairs_of(group, self.series.get(series_id, _NONE))

    def can_tell(self, group: Group, series_id: str) -> bool:
        """Whether anything of this series can be compared with what was played."""
        pairs = self.held_by(group, series_id)
        return compare_series(pairs).same is not None or any(past.measured and now.measured for past, now in pairs)

    def with_the_files_of(self, group: Group, akin: Collection[str]) -> list[str]:
        """The series that hold the very files played, whatever their name. ``akin``: those the server gives for that
        of the series played."""
        return [
            series_id for series_id in self._lengths_shared(group)
            if are_same_files(self.held_by(group, series_id), group.played, is_akin=series_id in akin)
        ]

    def on_their_way(self, group: Group) -> list[str]:
        """The series of the libraries that are still read that hold some of the files played: one may be the right one."""
        return [
            series_id for series_id, lengths in self._lengths_shared(group).items()
            if series_id not in self.series and len(lengths) >= SAME_FILES_RUNTIMES
        ]

    def is_copy(self, group: Group, series_id: str) -> bool:
        return self.departures.is_copy(group.items, self.shelves[series_id])

    def _lengths_shared(self, group: Group) -> Mapping[str, Set[int]]:
        shared = defaultdict(set)
        for place, clues in group.places:
            for length in clues.measured:
                for series_id in self.files.get((place, length), ()):
                    shared[series_id].add(length)
        return shared


async def read_library(db: AsyncSession, episodes: Collection[Past]) -> Library:
    """``episodes``: those the server no longer knows, and that their name was not enough to find."""
    if not (libraries := await at_rest(db)):
        return Library()
    files = await _read_files(db, {length for past in episodes for length in past.clues.measured})
    lengths = defaultdict(set)
    for (_, length), holders in files.items():
        for series_id in holders:
            lengths[series_id].add(length)
    near = [series_id for series_id, some in lengths.items() if len(some) >= SAME_FILES_RUNTIMES]

    listed: dict[str, list[tuple[Number, Found]]] = defaultdict(list)
    shelves: dict[str, dict[str, datetime]] = defaultdict(dict)
    named: dict[str | None, set[str]] = defaultdict(set)
    title = LibraryTitle
    for column, wanted in ((title.series_id, near), (title.series_key, {past.key for past in episodes} - {None})):
        for some in batched(wanted, CHUNK, strict=False):
            for row in await db.execute(
                select(
                    title.library_id, title.item_id, title.series_id, title.series_key, title.season_number, title.episode_number, title.name,
                    title.runtime_ticks, title.arrived_at,
                ).where(*IS_THERE, title.series_id.is_not(None), column.in_(some))
            ):
                named[row.series_key].add(row.series_id)
                _shelve(shelves[row.series_id], row)
                if row.library_id in libraries:
                    listed[row.series_id].append((
                        (row.season_number, row.episode_number), Found(row.item_id, row.name, Clues.of([row.name], [row.runtime_ticks])),
                    ))
    series = {series_id: Episodes.of(some) for series_id, some in listed.items()}
    return Library(series, named, files, shelves, await _departures(db, episodes) if near else Departures())


def _shelve(shelves: dict[str, datetime], row: Row) -> None:
    came = cast(datetime, assume_utc(row.arrived_at))
    shelves[row.library_id] = min(came, shelves.get(row.library_id, came))


async def _departures(db: AsyncSession, pasts: Iterable[Past]) -> Departures:
    """``pasts``: those the server no longer knows. A library that could not be read whole since goes on holding them."""
    read = {lib_id: assume_utc(at) for lib_id, at in await db.execute(select(LibraryCache.lib_id, LibraryCache.listed_at))}
    last = max(at for at in read.values() if at)
    left: dict[str, dict[str, datetime]] = defaultdict(dict)
    for some in batched({past.item_id for past in pasts}, CHUNK, strict=False):
        for item_id, library_id, missed in await db.execute(
            select(LibraryTitle.item_id, LibraryTitle.library_id, LibraryTitle.missed_readings).where(LibraryTitle.item_id.in_(some))
        ):
            # One reading an hour, of a library that is no more as well.
            if at := read.get(library_id, last):
                left[item_id][library_id] = at - timedelta(hours=missed) - _ALONG
    return Departures(left)


async def _read_files(db: AsyncSession, lengths: Collection[int]) -> dict[tuple[Number, int], set[str]]:
    files = defaultdict(set)
    for some in batched(lengths, CHUNK, strict=False):
        for season, number, length, series_id in await db.execute(
            select(LibraryTitle.season_number, LibraryTitle.episode_number, LibraryTitle.runtime_ticks, LibraryTitle.series_id)
            .where(*IS_THERE, LibraryTitle.series_id.is_not(None), LibraryTitle.runtime_ticks.in_(some))
        ):
            files[(season, number), length].add(series_id)
    return files


@dataclass(frozen=True)
class Films:
    """Those whose file lasts, to the tick, what one of those played did."""

    shelves: Mapping[str, Shelves] = field(default_factory=dict)
    # Those of the libraries at rest.
    settled: Collection[str] = frozenset()
    departures: Departures = field(default_factory=Departures)

    def is_copy(self, past: Past, film_id: str) -> bool:
        return self.departures.is_copy([past.item_id], self.shelves.get(film_id, {}))


async def films_as_long(db: AsyncSession, films: Collection[Past]) -> Films:
    if not (libraries := await at_rest(db)):
        return Films()
    shelves: dict[str, dict[str, datetime]] = defaultdict(dict)
    title = LibraryTitle
    for some in batched({length for past in films for length in past.clues.measured}, CHUNK, strict=False):
        for row in await db.execute(
            select(title.item_id, title.library_id, title.arrived_at)
            .where(*IS_THERE, title.item_type == MOVIE, title.runtime_ticks.in_(some))
        ):
            _shelve(shelves[row.item_id], row)
    settled = {film_id for film_id, some in shelves.items() if not libraries.isdisjoint(some)}
    return Films(shelves, settled, await _departures(db, films) if settled else Departures())


async def at_rest(db: AsyncSession) -> set[str]:
    """The libraries the last reading went through whole, and where it found nothing new."""
    libraries = (await db.execute(
        select(LibraryCache.lib_id, LibraryCache.quiet_readings, LibraryCache.listed_at, LibraryCache.updated_at).where(LibraryCache.listed_at.is_not(None))
    )).all()
    # One that said nothing this time keeps the date of the time before.
    last = max((library.listed_at for library in libraries), default=None)
    return {library.lib_id for library in libraries if library.quiet_readings and library.listed_at == library.updated_at == last}
