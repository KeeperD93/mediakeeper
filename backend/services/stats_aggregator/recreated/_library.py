"""What the libraries hold, as the hourly pass has just listed it: enough to judge a series without asking the server."""
from collections import defaultdict
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from itertools import batched

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.libraries import LISTED_COLLECTION_TYPES
from models.library_title import LibraryTitle
from models.playback_stats import LibraryCache
from services.stats_aggregator.recreated._journal import CHUNK
from services.stats_aggregator.recreated._known import IS_THERE
from services.stats_aggregator.recreated._lookup import Episodes, Found, Number
from services.stats_aggregator.recreated._played import Group, Past
from services.title_evidence import (
    SAME_FILES_RUNTIMES,
    Clues,
    are_same_files,
    compare_series,
)

_NONE = Episodes()


def pairs_of(group: Group, episodes: Episodes) -> list[tuple[Clues, Clues]]:
    """What was played, next to what stands at the same place."""
    return [(clues, episodes.by_number[place].clues) for place, clues in group.places if place in episodes.by_number]


@dataclass(frozen=True)
class Library:
    # Whether the last reading was whole, everywhere, and brought nothing. As long as titles are on their way, the
    # right one can be missing, or still bear the name of its folder.
    is_at_rest: bool = False
    # The series that may be one of those gone: they bear its name, or hold some of its files.
    series: Mapping[str, Episodes] = field(default_factory=dict)
    named: Mapping[str | None, Collection[str]] = field(default_factory=dict)
    # The place of an episode and how long its file lasts, to the tick -> the series that hold it.
    files: Mapping[tuple[Number, int], Collection[str]] = field(default_factory=dict)

    def held_by(self, group: Group, series_id: str) -> list[tuple[Clues, Clues]]:
        return pairs_of(group, self.series.get(series_id, _NONE))

    def can_tell(self, group: Group, series_id: str) -> bool:
        """Whether anything of this series can be compared with what was played."""
        pairs = self.held_by(group, series_id)
        return compare_series(pairs).same is not None or any(past.measured and now.measured for past, now in pairs)

    def with_the_files_of(self, group: Group, akin: Collection[str]) -> list[str]:
        """The series that hold the very files played, whatever their name. ``akin``: those the server gives for that
        of the series played."""
        near = {
            series_id for place, clues in group.places for length in clues.measured
            for series_id in self.files.get((place, length), ())
        }
        return [
            series_id for series_id in near
            if are_same_files(self.held_by(group, series_id), group.played, is_akin=series_id in akin)
        ]


async def read_library(db: AsyncSession, orphans: Collection[Past]) -> Library:
    """``orphans``: the ids the server no longer knows."""
    if not orphans or not await _is_at_rest(db):
        return Library()
    episodes = [past for past in orphans if past.is_episode]
    files = await _read_files(db, {length for past in episodes for length in past.clues.measured})
    lengths = defaultdict(set)
    for (_, length), holders in files.items():
        for series_id in holders:
            lengths[series_id].add(length)
    near = [series_id for series_id, some in lengths.items() if len(some) >= SAME_FILES_RUNTIMES]

    listed: dict[str, list[tuple[Number, Found]]] = defaultdict(list)
    named: dict[str | None, set[str]] = defaultdict(set)
    title = LibraryTitle
    for column, wanted in ((title.series_id, near), (title.series_key, {past.key for past in episodes} - {None})):
        for some in batched(wanted, CHUNK, strict=False):
            for row in await db.execute(
                select(title.item_id, title.series_id, title.series_key, title.season_number, title.episode_number, title.name, title.runtime_ticks)
                .where(*IS_THERE, title.series_id.is_not(None), column.in_(some))
            ):
                named[row.series_key].add(row.series_id)
                listed[row.series_id].append((
                    (row.season_number, row.episode_number), Found(row.item_id, row.name, Clues.of([row.name], [row.runtime_ticks])),
                ))
    return Library(True, {series_id: Episodes.of(some) for series_id, some in listed.items()}, named, files)


async def _read_files(db: AsyncSession, lengths: Collection[int]) -> dict[tuple[Number, int], set[str]]:
    files = defaultdict(set)
    for some in batched(lengths, CHUNK, strict=False):
        for season, number, length, series_id in await db.execute(
            select(LibraryTitle.season_number, LibraryTitle.episode_number, LibraryTitle.runtime_ticks, LibraryTitle.series_id)
            .where(*IS_THERE, LibraryTitle.series_id.is_not(None), LibraryTitle.runtime_ticks.in_(some))
        ):
            files[(season, number), length].add(series_id)
    return files


async def at_rest(db: AsyncSession) -> set[str]:
    """The libraries the last reading went through whole, and where it found nothing new."""
    libraries = [
        library for library in await db.execute(
            select(LibraryCache.lib_id, LibraryCache.collection_type, LibraryCache.quiet_readings, LibraryCache.listed_at, LibraryCache.updated_at)
        ) if library.collection_type in LISTED_COLLECTION_TYPES and library.listed_at
    ]
    # One that said nothing this time keeps the date of the time before.
    last = max((library.listed_at for library in libraries), default=None)
    return {library.lib_id for library in libraries if library.quiet_readings and library.listed_at == library.updated_at == last}


async def _is_at_rest(db: AsyncSession) -> bool:
    """All of them."""
    listed = await db.execute(select(LibraryCache.lib_id, LibraryCache.collection_type))
    return await at_rest(db) == {library.lib_id for library in listed if library.collection_type in LISTED_COLLECTION_TYPES} != set()
