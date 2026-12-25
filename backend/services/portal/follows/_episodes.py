"""Which episodes of the followed series the library holds, and those already accounted for."""
from collections import defaultdict
from collections.abc import Collection
from typing import Final

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.tmdb_media import TMDB_MEDIA_TV
from core.database import insert_into
from models.library_title import LibraryTitle
from models.playback_stats import LibraryCache
from models.portal.follow import FollowedSeries
from services.portal.emby_index import is_available_on_emby

# The season, then the episode.
type Episode = tuple[int, int]

# More in one file than any holds: a year in its name, read as its last episode.
_MOST_IN_A_FILE: Final[int] = 30


def packed(episodes: Collection[Episode]) -> dict[str, list[int]]:
    """As ``FollowedSeries.known_episodes`` holds them."""
    seasons = defaultdict(list)
    for season, episode in sorted(episodes):
        seasons[str(season)].append(episode)
    return dict(seasons)


def unpacked(seasons: dict[str, list[int]]) -> set[Episode]:
    return {(int(season), episode) for season, episodes in seasons.items() for episode in episodes}


async def episodes_held(db: AsyncSession, series: Collection[int]) -> dict[int, set[Episode]]:
    """By TMDB id, whatever the number of libraries that hold the series. Told by their numbers: an
    episode without any is a file the media server has not read yet, and a film has none."""
    held = defaultdict(set)
    rows = await db.execute(
        select(
            LibraryTitle.tmdb_id, LibraryTitle.season_number,
            LibraryTitle.episode_number, LibraryTitle.last_episode_number,
        ).where(
            LibraryTitle.tmdb_id.in_(series),
            LibraryTitle.season_number.is_not(None), LibraryTitle.episode_number.is_not(None),
        )
    )
    for tmdb_id, season, first, last in rows:
        together = (last or first) - first
        count = together + 1 if 0 < together < _MOST_IN_A_FILE else 1
        held[tmdb_id].update((season, first + n) for n in range(count))
    return held


async def _never_listed(db: AsyncSession, tmdb_id: int) -> bool:
    """Whether the library can hold episodes of the series nobody has listed yet: it came minutes
    ago, or no library was ever read."""
    if await is_available_on_emby(db, tmdb_id, TMDB_MEDIA_TV):
        return True
    return await db.scalar(select(func.max(LibraryCache.updated_at))) is None


async def first_look(db: AsyncSession, tmdb_id: int) -> dict[str, list[int]] | None:
    """What to take as known of a series nobody was told about yet: all that is there."""
    held = (await episodes_held(db, [tmdb_id]))[tmdb_id]
    return packed(held) if held or not await _never_listed(db, tmdb_id) else None


async def account_for(db: AsyncSession, tmdb_id: int) -> None:
    """Keep what is known of a series from now on, unless it is already. The caller commits."""
    await db.execute(
        insert_into(db, FollowedSeries).values(tmdb_id=tmdb_id, known_episodes=await first_look(db, tmdb_id))
        .on_conflict_do_nothing(index_elements=["tmdb_id"])
    )
