"""What the media server answers about a title: which ids are still live, which
title now carries a given name, and which episodes a series now holds."""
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


async def _search_one(client, url: str, api_key: str, name: str, item_type: str) -> str | None:
    """The id of the single title whose name matches ``name``, else None.

    Several matches on the same normalised name, or none, leave the caller
    with nothing to pair against — which is reported, never guessed.
    """
    res = await client.get(
        f"{url}/Items",
        params={
            "SearchTerm": name,
            "IncludeItemTypes": item_type,
            "Recursive": "true",
            "Limit": str(SEARCH_LIMIT),
        },
        headers={"X-Emby-Token": api_key},
    )
    if res.status_code != 200:
        raise RuntimeError(f"search_http_{res.status_code}")
    wanted = _normalised(name)
    hits = [
        str(item.get("Id"))
        for item in (res.json() or {}).get("Items", [])
        if _normalised(item.get("Name")) == wanted
    ]
    return hits[0] if len(hits) == 1 else None


@dataclass
class Episodes:
    """The episodes of one series, as the server holds them now.

    Two ways in, because a rename leaves the file alone but the server may
    renumber the specials: ``by_file`` pairs what ``by_number`` would misplace.
    """

    by_number: dict[tuple[int | None, int | None], str] = field(default_factory=dict)
    by_file: dict[str, str] = field(default_factory=dict)


def _drop_duplicates(found: dict, duplicates: set) -> None:
    """Two episodes sharing a key cannot be told apart: drop both."""
    for key in duplicates:
        found.pop(key, None)


async def _episode_ids(client, url: str, api_key: str, series_id: str) -> Episodes:
    """The ids of the series' episodes, by number and by file name."""
    res = await client.get(
        f"{url}/Shows/{series_id}/Episodes",
        params={
            "Limit": "500",
            "Fields": "ParentIndexNumber,IndexNumber,Path,MediaSources",
        },
        headers={"X-Emby-Token": api_key},
    )
    if res.status_code != 200:
        raise RuntimeError(f"episodes_http_{res.status_code}")
    episodes = Episodes()
    twice_numbered: set[tuple[int | None, int | None]] = set()
    twice_named: set[str] = set()
    for item in (res.json() or {}).get("Items", []):
        item_id = str(item.get("Id"))
        number = (item.get("ParentIndexNumber"), item.get("IndexNumber"))
        if number in episodes.by_number:
            twice_numbered.add(number)
        else:
            episodes.by_number[number] = item_id
        name = item_file_name(item)
        if not name:
            continue
        if name in episodes.by_file:
            twice_named.add(name)
        else:
            episodes.by_file[name] = item_id
    _drop_duplicates(episodes.by_number, twice_numbered)
    _drop_duplicates(episodes.by_file, twice_named)
    return episodes
