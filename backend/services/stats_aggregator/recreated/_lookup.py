"""What the media server answers about a title: which ids are still live, which
titles now carry a given name, and which episodes a series now holds."""
import re
from dataclasses import dataclass, field

from services.emby.paths import item_file_name

# Emby caps the ids it accepts on one /Items call; 200 keeps us well under it.
ID_CHUNK = 200
# Searching by name returns near-matches too: look at a few, keep the exact one.
SEARCH_LIMIT = 20

_PUNCTUATION = re.compile(r"[^a-z0-9]+")


def _normalised(name: str | None) -> str:
    """A title stripped to its letters and digits.

    ``Test Series`` and ``Test-Series`` are the same title under two
    spellings: the hyphen arrives with the server's own identification, not
    with the folder, and must not stop the pairing.
    """
    return _PUNCTUATION.sub("", (name or "").lower())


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


@dataclass(frozen=True)
class Found:
    """A title the server holds now, with what tells it from another of the same name."""

    id: str
    file_name: str
    # 0 when the server does not say.
    runtime_ticks: int
    year: int | None

    @classmethod
    def of(cls, item: dict) -> "Found":
        return cls(
            str(item.get("Id")), item_file_name(item), item.get("RunTimeTicks") or 0, item.get("ProductionYear"),
        )


async def _search(client, url: str, api_key: str, name: str, item_type: str) -> list[Found]:
    """The titles whose name matches ``name``, punctuation aside.

    Several is no failure, but a doubt the caller has to settle: none of them is
    better placed than the others by its name alone.
    """
    res = await client.get(
        f"{url}/Items",
        params={
            "SearchTerm": name,
            "IncludeItemTypes": item_type,
            "Recursive": "true",
            "Limit": str(SEARCH_LIMIT),
            "Fields": "ProductionYear,RunTimeTicks,Path,MediaSources",
        },
        headers={"X-Emby-Token": api_key},
    )
    if res.status_code != 200:
        raise RuntimeError(f"search_http_{res.status_code}")
    wanted = _normalised(name)
    return [
        Found.of(item)
        for item in (res.json() or {}).get("Items", [])
        if _normalised(item.get("Name")) == wanted
    ]


@dataclass
class Episodes:
    """The episodes of one series, as the server holds them now.

    Two ways in, because a rename leaves the file alone but the server may
    renumber the specials: ``by_file`` pairs what ``by_number`` would misplace.
    """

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
        number = (item.get("ParentIndexNumber"), item.get("IndexNumber"))
        if number in episodes.by_number:
            twice_numbered.add(number)
        else:
            episodes.by_number[number] = found
        if not found.file_name:
            continue
        if found.file_name in episodes.by_file:
            twice_named.add(found.file_name)
        else:
            episodes.by_file[found.file_name] = found
    _drop_duplicates(episodes.by_number, twice_numbered)
    _drop_duplicates(episodes.by_file, twice_named)
    return episodes
