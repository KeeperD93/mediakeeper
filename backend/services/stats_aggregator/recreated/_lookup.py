"""What the media server answers about a title: which ids are still live, which
titles now carry a given name, and which episodes a series now holds."""
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from services.emby.paths import item_file_name
from services.title_evidence import Clues, plain

logger = logging.getLogger("mediakeeper.stats.aggregator")

# Emby caps the ids it accepts on one /Items call; 200 keeps us well under it.
ID_CHUNK = 200
# Searching by name returns near-matches too: look at a few, keep the exact one.
SEARCH_LIMIT = 20


async def _known_ids(client, url: str, api_key: str, ids: list[str]) -> set[str]:
    """The subset of ``ids`` the media server still knows."""
    alive: set[str] = set()
    for start in range(0, len(ids), ID_CHUNK):
        chunk = ids[start:start + ID_CHUNK]
        res = await client.get(
            f"{url}/Items",
            params={"Ids": ",".join(chunk), "Recursive": "true", "Fields": "Id"},
            headers={"X-Emby-Token": api_key},
        )
        if res.status_code != 200:
            raise RuntimeError(f"items_lookup_http_{res.status_code}")
        for item in (res.json() or {}).get("Items", []):
            alive.add(str(item.get("Id", "")))
    return alive


def _tmdb_id(item: dict) -> int | None:
    said = str((item.get("ProviderIds") or {}).get("Tmdb") or "")
    return int(said) if said.isdecimal() else None


@dataclass(frozen=True)
class Found:
    """A title the server holds now, with what tells it from another of the same name."""

    id: str
    name: str
    clues: Clues
    year: int | None
    tmdb_id: int | None

    @classmethod
    def of(cls, item: dict) -> "Found":
        clues = Clues.of([item.get("Name")], [item.get("RunTimeTicks")], [item_file_name(item)])
        return cls(str(item.get("Id")), item.get("Name") or "", clues, item.get("ProductionYear"), _tmdb_id(item))


async def _search(client, url: str, api_key: str, name: str, item_type: str) -> list[Found]:
    """The titles whose name matches ``name``, spelling aside.

    ``Test Series`` and ``Test-Series`` are one: the hyphen arrives with the server's own
    identification, not with the folder. Several is no failure, but a doubt the caller has to
    settle: none is better placed than the others by its name alone.
    """
    res = await client.get(
        f"{url}/Items",
        params={
            "SearchTerm": name,
            "IncludeItemTypes": item_type,
            "Recursive": "true",
            "Limit": str(SEARCH_LIMIT),
            "Fields": "ProductionYear,ProviderIds,RunTimeTicks,Path,MediaSources",
        },
        headers={"X-Emby-Token": api_key},
    )
    if res.status_code != 200:
        raise RuntimeError(f"search_http_{res.status_code}")
    wanted = plain(name)
    return [
        Found.of(item)
        for item in (res.json() or {}).get("Items", [])
        if plain(item.get("Name")) == wanted
    ]


@dataclass
class Episodes:
    """The episodes of one series, as the server holds them now.

    Two ways in, because a rename leaves the file alone but the server may
    renumber the specials: ``by_file`` pairs what ``by_number`` would misplace.
    """

    # Those that cannot be told apart included.
    ids: set[str] = field(default_factory=set)
    by_number: dict[tuple[int | None, int | None], Found] = field(default_factory=dict)
    by_file: dict[str, Found] = field(default_factory=dict)


def _drop_duplicates(found: dict, duplicates: set) -> None:
    """Two episodes sharing a key cannot be told apart: drop both."""
    for key in duplicates:
        found.pop(key, None)


async def _episode_ids(client, url: str, api_key: str, series_id: str) -> Episodes:
    """The series' episodes, by number and by file name: all of them, however many."""
    res = await client.get(
        f"{url}/Shows/{series_id}/Episodes",
        params={"Fields": "ParentIndexNumber,IndexNumber,RunTimeTicks,Path,MediaSources"},
        headers={"X-Emby-Token": api_key},
    )
    if res.status_code != 200:
        raise RuntimeError(f"episodes_http_{res.status_code}")
    episodes = Episodes()
    twice_numbered: set[tuple[int | None, int | None]] = set()
    twice_named: set[str] = set()
    for item in (res.json() or {}).get("Items", []):
        found = Found.of(item)
        episodes.ids.add(found.id)
        number = (item.get("ParentIndexNumber"), item.get("IndexNumber"))
        if number in episodes.by_number:
            twice_numbered.add(number)
        else:
            episodes.by_number[number] = found
        for file_name in found.clues.files:
            if file_name in episodes.by_file:
                twice_named.add(file_name)
            else:
                episodes.by_file[file_name] = found
    _drop_duplicates(episodes.by_number, twice_numbered)
    _drop_duplicates(episodes.by_file, twice_named)
    return episodes


class Server:
    """The media server, asked once about a title, a failure included: ``None``."""

    def __init__(self, client, url: str, api_key: str) -> None:
        self._access = (client, url, api_key)
        self._answers: dict = {}

    async def _once(self, ask: Callable[..., Awaitable], *question):
        key = (ask, *question)
        if key not in self._answers:
            try:
                self._answers[key] = await ask(*self._access, *question)
            except Exception as exc:  # noqa: BLE001 -- best-effort per title, keep pairing the rest
                logger.warning("[RECREATED] lookup failed for %s: %s", question[0], exc)
                self._answers[key] = None
        return self._answers[key]

    async def titles(self, name: str, item_type: str) -> list[Found] | None:
        return await self._once(_search, name, item_type)

    async def episodes(self, series_id: str) -> Episodes | None:
        return await self._once(_episode_ids, series_id)
