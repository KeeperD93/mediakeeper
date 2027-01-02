"""What the media server says of a library: how much it holds, then each of its titles."""
import logging
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from functools import lru_cache
from typing import NamedTuple

import httpx

from constants.playback import RESOLUTION_4K
from models.base import storable
from services.emby.streams import resolution_of, tracks_of
from services.stats_collector._measure import parse_emby_date
from services.title_evidence import plain

logger = logging.getLogger("mediakeeper.stats.aggregator")

EPISODE = "Episode"

# What each column of ``library_cache`` counts.
_COUNTED = {
    "total_items": "Movie,Episode,Series,Season", "count_movies": "Movie", "count_series": "Series",
    "count_seasons": "Season", "count_episodes": EPISODE,
}
_PAGE_SIZE = 2000
# The columns hold no more.
_NAME_LENGTH = 500
# A year, in ticks: a file that tells more is misread, and a few of them would overflow the total of their library.
_LONGEST_RUNTIME = 365 * 86_400 * 10_000_000


@lru_cache(maxsize=4096)  # Asked again for each episode of a series.
def series_key(name: str | None) -> str | None:
    """The name of a series as ``LibraryTitle.series_key`` holds it."""
    return plain(name)[:_NAME_LENGTH] or None


@dataclass(frozen=True)
class MediaServer:
    client: httpx.AsyncClient
    url: str
    headers: Mapping[str, str]

    async def items(self, timeout: float, **params: str | int) -> dict | None:
        """``None`` when no answer comes, which says nothing of what the library holds: refused, too
        slow, cut, or the error page of a proxy. What the other requests brought is kept."""
        problem: int | str
        try:
            answer = await self.client.get(
                f"{self.url}/Items", params={"Recursive": "true", "EnableTotalRecordCount": "true", **params},
                headers=self.headers, timeout=timeout,
            )
            if answer.status_code == 200:
                return answer.json()
            problem = answer.status_code
        except (httpx.RequestError, ValueError) as error:
            problem = type(error).__name__
        logger.warning(
            "[LIBRARIES] %s of library %s from %s: %s",
            params["IncludeItemTypes"], params["ParentId"], params.get("StartIndex", 0), problem,
        )
        return None


def _is_4k(files: list[dict]) -> bool | None:
    """Whether one of them is. ``None`` when the media server tells the tracks of none: it is not that there is no picture."""
    told = [file for file in files if "MediaStreams" in file]
    return any(resolution_of(track) == RESOLUTION_4K for file in told for track in tracks_of(file, "Video")) if told else None


def _runtime_of(item: Mapping) -> int | None:
    runtime = item.get("RunTimeTicks") or 0
    return runtime if 0 < runtime <= _LONGEST_RUNTIME else None


class Listed(NamedTuple):
    """One title, under the names of ``LibraryTitle``."""

    item_type: str
    name: str
    series_id: str | None
    series_key: str | None
    season_number: int | None
    episode_number: int | None
    last_episode_number: int | None
    runtime_ticks: int | None
    released_at: datetime | None
    is_4k: bool | None

    @classmethod
    def of(cls, item: Mapping) -> "Listed":
        # The database refuses what it cannot store, and one title would hold back its whole library.
        name = storable(item.get("Name") or "", _NAME_LENGTH)
        runtime = _runtime_of(item)
        is_4k = _is_4k(item.get("MediaSources") or [])
        if item.get("Type") != EPISODE:
            return cls(item.get("Type") or "", name, None, None, None, None, None, runtime, None, is_4k)
        return cls(
            EPISODE, name, item.get("SeriesId"), series_key(item.get("SeriesName")),
            item.get("ParentIndexNumber"), item.get("IndexNumber"), item.get("IndexNumberEnd"), runtime,
            parse_emby_date(item.get("PremiereDate")) or parse_emby_date(item.get("DateCreated")), is_4k,
        )


@dataclass
class Listing:
    """The titles of a library by their id, as far as the media server gave them."""

    titles: dict[str, Listed] = field(default_factory=dict)
    # An episode its catalogue announces and no file holds is listed as well, but is no title.
    ids: set[str] = field(default_factory=set)
    size_bytes: int = 0
    runtime_ticks: int = 0
    # How many it announced, page after page.
    totals: set[int | None] = field(default_factory=set)
    # Every page came.
    answered: bool = False
    # They agree: nothing came or went between two pages, and no title was left out.
    complete: bool = False


async def fetch_counts(server: MediaServer, library_id: str) -> dict[str, int]:
    """By column, without those the media server refused to give."""
    counts = {}
    for column, kinds in _COUNTED.items():
        answer = await server.items(15.0, ParentId=library_id, IncludeItemTypes=kinds, Limit=0)
        if answer is not None and "TotalRecordCount" in answer:
            counts[column] = answer["TotalRecordCount"]
    return counts


async def fetch_listing(server: MediaServer, library_id: str) -> Listing:
    listing, start = Listing(), 0
    while True:
        page = await server.items(
            60.0, ParentId=library_id, IncludeItemTypes="Movie,Episode", Limit=_PAGE_SIZE, StartIndex=start,
            Fields="MediaSources,RunTimeTicks,LocationType,PremiereDate,DateCreated",
        )
        if page is None:
            return listing
        items = page.get("Items") or []
        for item in items:
            listing.size_bytes += sum(source.get("Size") or 0 for source in item.get("MediaSources") or [])
            listing.runtime_ticks += _runtime_of(item) or 0
            item_id = str(item.get("Id") or "")
            listing.ids.add(item_id)
            if item_id and item.get("LocationType") != "Virtual":
                listing.titles[item_id] = Listed.of(item)
        listing.totals.add(page.get("TotalRecordCount"))
        start += _PAGE_SIZE
        if not items or start >= (page.get("TotalRecordCount") or 0):
            listing.answered, listing.complete = True, listing.totals == {len(listing.ids)}
            return listing
