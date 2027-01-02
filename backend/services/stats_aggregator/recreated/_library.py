"""What the libraries hold, as the hourly pass has just listed it: enough to judge a series without asking the server.

Each library is judged by itself. As long as titles are on their way in one, the right series can be missing there, or
still bear the name of its folder: only its names and its files are looked at, as those of series it could be.
"""
from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping, Set
from dataclasses import dataclass, field
from datetime import datetime
from itertools import batched
from typing import cast

from sqlalchemy import Row, and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.datetimes import assume_utc
from models.library_title import LibraryTitle
from models.playback_stats import LibraryCache
from services.stats_aggregator.recreated._departures import (
    Departures,
    Shelves,
    Told,
    read_departures,
    was_beside,
)
from services.stats_aggregator.recreated._journal import CHUNK
from services.stats_aggregator.recreated._known import IS_THERE
from services.stats_aggregator.recreated._lookup import MOVIE, Episodes, Found, Number
from services.stats_aggregator.recreated._played import File, Group, Past
from services.title_evidence import (
    SAME_FILES_RUNTIMES,
    Clues,
    are_same_files,
    compare_series,
    could_be_same_files,
    hold_same_files,
)

_NONE = Episodes()


def pairs_of(group: Group, episodes: Episodes) -> list[tuple[Clues, Clues]]:
    """What was played, next to what stands at the same place."""
    return [(clues, episodes.by_number[place].clues) for place, clues in group.places if place in episodes.by_number]


def _pairs_with_any(group: Group, files: Iterable[File]) -> list[tuple[Clues, Clues]]:
    """The same with ``files`` that left a library. A place can have held two in turn: either can be the one played."""
    lengths = defaultdict(set)
    for place, length in files:
        lengths[place].add(length)
    return [(clues, Clues.of(runtimes=lengths[place])) for place, clues in group.places if place in lengths]


@dataclass(frozen=True)
class Library:
    # The series of the libraries at rest that may be one of those gone: they bear its name, or hold some of its files.
    series: Mapping[str, Episodes] = field(default_factory=dict)
    # Of the others, those that hold some of these files, as far as they are read.
    growing: Mapping[str, Episodes] = field(default_factory=dict)
    # Those that bear a name played, in any library.
    named: Mapping[str | None, Set[str]] = field(default_factory=dict)
    # The series that hold each of these files, or did this week, in any library too.
    files: Mapping[File, Collection[str]] = field(default_factory=dict)
    # Of each series there, the libraries it is in, and the day each of its files came there.
    shelves: Mapping[str, Mapping[str, Mapping[File, datetime]]] = field(default_factory=dict)
    # Of the series that left a library this week, by this one and their id there, the day each of their files came.
    former: Mapping[tuple[str, str], Mapping[File, datetime]] = field(default_factory=dict)
    departures: Departures = field(default_factory=Departures)

    def held_by(self, group: Group, series_id: str) -> list[tuple[Clues, Clues]]:
        return pairs_of(group, self.series.get(series_id, _NONE))

    def can_tell(self, group: Group, series_id: str) -> bool:
        """Whether anything of this series can be compared with what was played. The very same files, too few to prove that
        it is the one, do not say that it is not. Unless it is a copy."""
        pairs = self.held_by(group, series_id)
        if hold_same_files(pairs) and self.told_of(group, series_id) is not Told.COPY:
            return False
        return compare_series(pairs).same is not None or any(past.measured and now.measured for past, now in pairs)

    def with_the_files_of(self, group: Group, akin: Collection[str]) -> list[str]:
        """The series that hold the very files played, whatever their name. ``akin``: those the server gives for that
        of the series played."""
        return [
            series_id for series_id in self._near(group)
            if are_same_files(self.held_by(group, series_id), group.played, is_akin=series_id in akin)
        ]

    def on_their_way(self, group: Group) -> list[str]:
        """The series of the libraries that are still read, when what they show is what was played: one may be the right one."""
        return [
            series_id for series_id in self._near(group)
            if series_id in self.growing and could_be_same_files(pairs_of(group, self.growing[series_id]))
        ]

    def told_of(self, group: Group, series_id: str) -> Told:
        since = {library_id: self._since(group, library_id, days) for library_id, days in self.shelves[series_id].items()}
        return self.departures.told_of(group, [
            (item_id, {library_id: days[file] for library_id, days in since.items() if file in days}) for item_id, file in group.files
        ])

    def _since(self, group: Group, library_id: str, days: Mapping[File, datetime]) -> Mapping[File, datetime]:
        """When the library first held the files that came on those ``days``: made again, a copy is still one, and what it
        was left that same library. One file alone tells nothing: any series can hold one as long."""
        former = [self.former[left] for series_id in self._near(group) if (left := (library_id, series_id)) in self.former]
        before = [files for files in former if could_be_same_files(_pairs_with_any(group, files))]
        return {file: min(some[file] for some in (days, *before) if file in some) for file in days}

    def _near(self, group: Group) -> Set[str]:
        """The series that hold one of its files, or did this week, by chance or not."""
        return {series_id for _, file in group.files for series_id in self.files.get(file, ())}


async def read_library(db: AsyncSession, episodes: Collection[Past]) -> Library:
    """``episodes``: those the server no longer knows, and that their name was not enough to find."""
    if not (libraries := await at_rest(db)):
        return Library()
    files, near = await _read_files(db, {length for past in episodes for length in past.clues.measured})
    listed: dict[str, list[tuple[Number, Found]]] = defaultdict(list)
    growing: dict[str, list[tuple[Number, Found]]] = defaultdict(list)
    shelves: dict[str, dict[str, dict[File, datetime]]] = defaultdict(lambda: defaultdict(dict))
    former: dict[tuple[str, str], dict[File, datetime]] = defaultdict(dict)
    named: dict[str | None, set[str]] = defaultdict(set)
    title = LibraryTitle
    for column, wanted in ((title.series_id, near), (title.series_key, {past.key for past in episodes} - {None})):
        for some in batched(wanted, CHUNK, strict=False):
            for row in await db.execute(
                select(
                    title.library_id, title.item_id, title.series_id, title.series_key, title.season_number, title.episode_number, title.name,
                    title.runtime_ticks, title.arrived_at, and_(*IS_THERE).label("is_there"),
                ).where(title.series_id.is_not(None), column.in_(some))
            ):
                if not row.is_there:
                    days = former[row.library_id, row.series_id]
                    days[_file(row)] = min(_came(row), days.get(_file(row), _came(row)))
                    continue
                named[row.series_key].add(row.series_id)
                shelves[row.series_id][row.library_id][_file(row)] = _came(row)
                (listed if row.library_id in libraries else growing)[row.series_id].append(_episode(row))
    series = {series_id: Episodes.of(some) for series_id, some in listed.items()}
    grown = {series_id: Episodes.of(some) for series_id, some in growing.items() if series_id not in series}
    return Library(series, grown, named, files, shelves, former, await read_departures(db, episodes) if near else Departures())


def _file(row: Row) -> File:
    return (row.season_number, row.episode_number), row.runtime_ticks


def _episode(row: Row) -> tuple[Number, Found]:
    return (row.season_number, row.episode_number), Found(row.item_id, row.name, Clues.of([row.name], [row.runtime_ticks]))


def _came(row: Row) -> datetime:
    return cast(datetime, assume_utc(row.arrived_at))


async def _read_files(db: AsyncSession, lengths: Collection[int]) -> tuple[dict[File, set[str]], list[str]]:
    """The series that hold them, or did this week, then those to look at: they share enough of them with what was played."""
    files, shared = defaultdict(set), defaultdict(set)
    title = LibraryTitle
    for some in batched(lengths, CHUNK, strict=False):
        for row in await db.execute(
            select(title.season_number, title.episode_number, title.runtime_ticks, title.series_id)
            .where(title.series_id.is_not(None), title.runtime_ticks.in_(some))
        ):
            files[_file(row)].add(row.series_id)
            shared[row.series_id].add(row.runtime_ticks)
    return files, [series_id for series_id, some in shared.items() if len(some) >= SAME_FILES_RUNTIMES]


@dataclass(frozen=True)
class Films:
    """Those whose file lasts, to the tick, what one of those played did."""

    shelves: Mapping[str, Shelves] = field(default_factory=dict)
    # Those of the libraries at rest.
    settled: Collection[str] = frozenset()
    departures: Departures = field(default_factory=Departures)

    def is_copy(self, past: Past, film_id: str) -> bool:
        return was_beside(self.departures.left.get(past.item_id, {}), self.shelves.get(film_id, {}))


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
            shelves[row.item_id][row.library_id] = _came(row)
    settled = {film_id for film_id, some in shelves.items() if not libraries.isdisjoint(some)}
    return Films(shelves, settled, await read_departures(db, films) if settled else Departures())


async def at_rest(db: AsyncSession) -> set[str]:
    """The libraries the last reading went through whole, and where it found nothing new."""
    libraries = (await db.execute(
        select(LibraryCache.lib_id, LibraryCache.quiet_readings, LibraryCache.listed_at, LibraryCache.updated_at).where(LibraryCache.listed_at.is_not(None))
    )).all()
    # One that said nothing this time keeps the date of the time before.
    last = max((library.listed_at for library in libraries), default=None)
    return {library.lib_id for library in libraries if library.quiet_readings and library.listed_at == library.updated_at == last}
