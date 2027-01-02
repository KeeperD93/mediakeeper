"""What the media server answers about a title: which ids are still live, which
titles now carry a given name, and which episodes a series now holds."""
import logging
from collections import defaultdict
from collections.abc import (
    AsyncIterator,
    Awaitable,
    Callable,
    Collection,
    Iterable,
    Mapping,
)
from dataclasses import dataclass, field
from itertools import batched

from services.emby.paths import item_file_name
from services.title_evidence import Clues

logger = logging.getLogger("mediakeeper.stats.aggregator")

# What the server calls a film and a series.
MOVIE = "Movie"
SERIES = "Series"
# The season of an episode, then its place there.
type Number = tuple[int | None, int | None]

# Emby caps the ids it accepts on one /Items call; 200 keeps us well under it.
ID_CHUNK = 200
# Searching by name returns near-matches too: a few are enough.
SEARCH_LIMIT = 20
LISTS_KEPT = 100


async def _titles_of(client, url: str, api_key: str, ids: Iterable[str], **params: str) -> AsyncIterator[dict]:
    """What the media server says of those of ``ids`` it still knows."""
    for some in batched(sorted(ids), ID_CHUNK, strict=False):
        res = await client.get(
            f"{url}/Items", params={"Ids": ",".join(some), **params, "Fields": "Id"}, headers={"X-Emby-Token": api_key},
        )
        if res.status_code != 200:
            raise RuntimeError(f"items_lookup_http_{res.status_code}")
        for item in (res.json() or {}).get("Items", []):
            yield item


async def known_ids(client, url: str, api_key: str, ids: Iterable[str]) -> set[str]:
    """The subset of ``ids`` the media server still knows."""
    return {str(item.get("Id", "")) async for item in _titles_of(client, url, api_key, ids, Recursive="true")}


async def names_of_series(client, url: str, api_key: str, ids: Iterable[str]) -> dict[str, str]:
    """What the media server calls today each series it still knows. The id of one can be that of a film by now."""
    return {
        str(item.get("Id", "")): item.get("Name") or "" async for item in _titles_of(client, url, api_key, ids) if item.get("Type") == SERIES
    }


def _tmdb_id(item: dict) -> int | None:
    said = str((item.get("ProviderIds") or {}).get("Tmdb") or "")
    return int(said) if said.isdecimal() else None


@dataclass(frozen=True)
class Found:
    """A title the server holds now, with what tells it from another of the same name."""

    id: str
    name: str
    clues: Clues
    year: int | None = None
    tmdb_id: int | None = None
    original_name: str = ""
    # Not when its catalogue announces it, and no file holds it.
    is_there: bool = True

    @classmethod
    def of(cls, item: dict) -> "Found":
        clues = Clues.of([item.get("Name")], [item.get("RunTimeTicks")], [item_file_name(item)])
        return cls(
            str(item.get("Id")), item.get("Name") or "", clues, item.get("ProductionYear"), _tmdb_id(item),
            item.get("OriginalTitle") or "", item.get("LocationType") != "Virtual",
        )


async def _search(client, url: str, api_key: str, name: str, item_type: str) -> list[Found]:
    """The titles the server gives for ``name``: it looks into the original names as well, and gives near-matches."""
    res = await client.get(
        f"{url}/Items",
        params={
            "SearchTerm": name,
            "IncludeItemTypes": item_type,
            "Recursive": "true",
            "Limit": str(SEARCH_LIMIT),
            "Fields": "OriginalTitle,ProductionYear,ProviderIds,RunTimeTicks,Path,MediaSources",
        },
        headers={"X-Emby-Token": api_key},
    )
    if res.status_code != 200:
        raise RuntimeError(f"search_http_{res.status_code}")
    return [Found.of(item) for item in (res.json() or {}).get("Items", [])]


@dataclass(frozen=True)
class Episodes:
    """The episodes of one series, as the server holds them now.

    Two ways in, because a rename leaves the file alone but the server may
    renumber the specials: ``by_file`` pairs what ``by_number`` would misplace.
    """

    # Those that cannot be told apart included.
    ids: Collection[str] = frozenset()
    by_number: Mapping[Number, Found] = field(default_factory=dict)
    by_file: Mapping[str, Found] = field(default_factory=dict)

    @classmethod
    def of(cls, listed: Iterable[tuple[Number, Found]]) -> "Episodes":
        ids, by_number, by_file = set(), defaultdict(set), defaultdict(set)
        for number, found in listed:
            ids.add(found.id)
            by_number[number].add(found)
            for file_name in found.clues.files:
                by_file[file_name].add(found)
        return cls(ids, _told_apart(by_number), _told_apart(by_file))


def _told_apart[Key](found: Mapping[Key, set[Found]]) -> dict[Key, Found]:
    """Two episodes sharing a key cannot be: neither is kept."""
    return {key: one for key, (one, *others) in found.items() if not others}


async def _episode_ids(client, url: str, api_key: str, series_id: str) -> Episodes:
    """The series' episodes, by number and by file name: all of them, however many."""
    res = await client.get(
        f"{url}/Shows/{series_id}/Episodes",
        params={"Fields": "ParentIndexNumber,IndexNumber,RunTimeTicks,Path,MediaSources,LocationType"},
        headers={"X-Emby-Token": api_key},
    )
    if res.status_code != 200:
        raise RuntimeError(f"episodes_http_{res.status_code}")
    return Episodes.of(
        ((item.get("ParentIndexNumber"), item.get("IndexNumber")), Found.of(item)) for item in (res.json() or {}).get("Items", [])
    )


async def _name_of(client, url: str, api_key: str, series_id: str) -> str:
    return (await names_of_series(client, url, api_key, [series_id])).get(series_id, "")


class Server:
    """The media server, asked once about a title, a failure included: ``None``."""

    def __init__(self, client, url: str, api_key: str) -> None:
        self._access = (client, url, api_key)
        self._answers: dict = {}
        self._lists: dict[str, Episodes | None] = {}

    async def _once(self, ask: Callable[..., Awaitable], *question):
        key = (ask, *question)
        if key not in self._answers:
            self._answers[key] = await self._ask(ask, *question)
        return self._answers[key]

    async def _ask(self, ask: Callable[..., Awaitable], *question):
        try:
            return await ask(*self._access, *question)
        except Exception as exc:  # noqa: BLE001 -- best-effort per title, keep pairing the rest
            logger.warning("[RECREATED] lookup failed for %s: %s", question[0], exc)
            return None

    async def titles(self, name: str, item_type: str) -> list[Found] | None:
        return await self._once(_search, name, item_type)

    async def episodes(self, series_id: str) -> Episodes | None:
        """Only the last lists are kept, and asked for again past that: thousands of series can be made again at once."""
        if series_id not in self._lists:
            if len(self._lists) == LISTS_KEPT:
                del self._lists[next(iter(self._lists))]
            self._lists[series_id] = await self._ask(_episode_ids, series_id)
        return self._lists[series_id]

    async def name_of(self, series_id: str) -> str | None:
        return await self._once(_name_of, series_id)
