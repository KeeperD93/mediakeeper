"""Which episodes of the followed series the library holds, and those already accounted for."""
from collections import defaultdict
from collections.abc import Collection
from datetime import UTC, datetime, timedelta
from typing import Final

from sqlalchemy import exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.libraries import MOST_EPISODES_IN_A_FILE, SERIES_COLLECTION_TYPES
from constants.tmdb_media import TMDB_MEDIA_TV
from core.database import insert_into
from core.datetimes import assume_utc
from models.library_title import LibraryTitle
from models.playback_stats import LibraryCache
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.follow import FollowedSeries

# The season, then the episode.
type Episode = tuple[int, int]

# How long the episodes of a series can come after it, while the media server reads its folder.
_TO_READ_ITS_FOLDER: Final[timedelta] = timedelta(minutes=30)
# How long a library read by halves is waited for: one page of it may never come.
_TO_READ_THE_REST: Final[timedelta] = timedelta(days=1)


def packed(episodes: Collection[Episode]) -> dict[str, list[int]]:
    """As ``FollowedSeries.known_episodes`` holds them."""
    seasons = defaultdict(list)
    for season, episode in sorted(episodes):
        seasons[str(season)].append(episode)
    return dict(seasons)


def unpacked(seasons: dict[str, list[int]]) -> set[Episode]:
    return {(int(season), episode) for season, episodes in seasons.items() for episode in episodes}


async def episodes_held(db: AsyncSession, series: Collection[int]) -> dict[int, dict[Episode, set[str]]]:
    """By TMDB id, with the libraries that hold each. Told by their numbers: an episode without any
    is a file the media server has not read yet, and a film has none."""
    held: dict[int, dict[Episode, set[str]]] = defaultdict(lambda: defaultdict(set))
    rows = await db.execute(
        select(
            LibraryTitle.tmdb_id, LibraryTitle.library_id, LibraryTitle.season_number,
            LibraryTitle.episode_number, LibraryTitle.last_episode_number,
        ).where(
            LibraryTitle.tmdb_id.in_(series),
            LibraryTitle.season_number.is_not(None), LibraryTitle.episode_number.is_not(None),
        )
    )
    for tmdb_id, library_id, season, first, last in rows:
        together = (last or first) - first
        count = together + 1 if 0 < together < MOST_EPISODES_IN_A_FILE else 1
        for n in range(count):
            held[tmdb_id][season, first + n].add(library_id)
    return held


async def _never_listed(db: AsyncSession, tmdb_id: int) -> bool:
    """Whether the library can hold episodes of the series that ``episodes_held`` does not know of:
    it came as the last reading began, or later, or they cannot be told apart yet. A series read
    since without any has none: its folder was made in advance, or they were watched, then deleted."""
    index = (await db.execute(
        select(EmbyTmdbIndex.emby_item_id, EmbyTmdbIndex.updated_at)
        .where(EmbyTmdbIndex.tmdb_id == tmdb_id, EmbyTmdbIndex.media_type == TMDB_MEDIA_TV)
    )).all()
    if not index:
        return await _index_to_come(db)
    if await db.scalar(
        select(LibraryTitle.id).where(LibraryTitle.series_id.in_([row.emby_item_id for row in index])).limit(1)
    ):
        return True
    libraries = await db.execute(select(LibraryCache.collection_type, LibraryCache.listed_at))
    readings = [assume_utc(library.listed_at) for library in libraries if library.collection_type in SERIES_COLLECTION_TYPES]
    came = [day for row in index if (day := assume_utc(row.updated_at))]
    return not readings or any(
        reading is None or any(day > reading - _TO_READ_ITS_FOLDER for day in came) for reading in readings
    )


async def _index_to_come(db: AsyncSession) -> bool:
    """Whether the index can still get to a series the library holds: before any library is read, then
    on a new installation, whose episodes are listed an hour or two before its first full scan ends."""
    if await db.scalar(select(func.max(LibraryCache.updated_at))) is None:
        return True
    unnamed = exists().where(LibraryTitle.series_id.is_not(None), LibraryTitle.tmdb_id.is_(None))
    # On a new installation, only a full scan has TMDB enrich it: the loop of the recalculation is for those that were updated.
    scanned = exists().where(EmbyTmdbIndex.enriched_at.is_not(None))
    return bool(await db.scalar(select(unnamed & ~scanned)))


async def _read_by_halves(db: AsyncSession) -> bool:
    """Whether a library that was there before its titles were listed still has pages to give: its old
    episodes would pass for new ones."""
    unread = select(LibraryCache.lib_id).where(LibraryCache.complete_readings.is_(None))
    since = assume_utc(await db.scalar(select(func.min(LibraryTitle.arrived_at)).where(LibraryTitle.library_id.in_(unread))))
    return since is not None and datetime.now(UTC) - since < _TO_READ_THE_REST


async def first_look(db: AsyncSession, tmdb_id: int) -> dict[str, list[int]] | None:
    """What to take as known of a series nobody was told about yet: all that is there."""
    held = (await episodes_held(db, [tmdb_id]))[tmdb_id]
    if held and await _read_by_halves(db):
        return None
    return packed(held) if held or not await _never_listed(db, tmdb_id) else None


async def account_for(db: AsyncSession, tmdb_id: int) -> None:
    """Keep what is known of a series from now on, unless it is already. The caller commits."""
    await db.execute(
        insert_into(db, FollowedSeries).values(tmdb_id=tmdb_id, known_episodes=await first_look(db, tmdb_id))
        .on_conflict_do_nothing(index_elements=["tmdb_id"])
    )
