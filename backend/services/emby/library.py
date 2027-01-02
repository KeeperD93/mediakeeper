"""Emby/Jellyfin library: scan, latest additions, duplicates, series search."""
import logging
import unicodedata
from collections import Counter
from typing import NamedTuple

from cachetools import TTLCache
from sqlalchemy.ext.asyncio import AsyncSession

from constants.libraries import LISTED_COLLECTION_TYPES, MIXED_COLLECTION_TYPES
from core.database import release_connection
from core.http_client import get_internal_client
from services.path_config import is_in_trash

from .config import _get_emby_config
from .streams import (
    language_of_track,
    languages_spoken,
    lines_of,
    resolution_of,
    tracks_of,
)

logger = logging.getLogger("mediakeeper.emby")

_TICKS_PER_SECOND = 10_000_000
# Titles asked for at once by the search for duplicates: the server describes every track of each.
DUPLICATES_PAGE = 500
# What an entry of the list shows of its title.
_SHOWN = (
    "Id", "Name", "Type", "ProductionYear", "PremiereDate", "SeriesId", "SeriesName", "ParentIndexNumber", "IndexNumber",
)


class LibraryFolder(NamedTuple):
    """A folder of a library, as the media server names it."""
    path: str
    # Whether it holds shows, and not films; ``None`` when it holds both.
    is_series: bool | None


# A page may ask several times in a row, and a server that is off is slow to say so.
_FOLDERS: TTLCache[str, list[LibraryFolder]] = TTLCache(maxsize=4, ttl=60)


async def get_library_folders(db: AsyncSession) -> list[LibraryFolder]:
    """The folders of the libraries of films and of shows, none when the media server does not say."""
    cfg = await _get_emby_config(db)
    await release_connection(db)
    if not cfg:
        return []
    url, api_key = cfg
    if url not in _FOLDERS:
        _FOLDERS[url] = await _read_folders(url, api_key)
    return _FOLDERS[url]


async def _read_folders(url: str, api_key: str) -> list[LibraryFolder]:
    try:
        res = await get_internal_client().get(
            f"{url}/Library/VirtualFolders", headers={"X-Emby-Token": api_key}, timeout=5.0,
        )
        res.raise_for_status()
        return [
            LibraryFolder(path, None if kind in MIXED_COLLECTION_TYPES else kind == "tvshows")
            for one in res.json() if (kind := one.get("CollectionType")) in LISTED_COLLECTION_TYPES
            for path in one.get("Locations") or ()
        ]
    except Exception:
        logger.exception("[EMBY] Folders of the libraries not read")
        return []


async def refresh_library(db: AsyncSession) -> dict:
    """Start a full scan of the Emby/Jellyfin library."""
    cfg = await _get_emby_config(db)
    await release_connection(db)
    if not cfg:
        return {"error": "no_active_media_source"}

    url, api_key = cfg
    headers = {"X-Emby-Token": api_key}

    try:
        client = get_internal_client()
        res = await client.post(
            f"{url}/Library/Refresh",
            headers=headers,
            timeout=10.0,
        )
        if res.status_code in (200, 204):
            logger.info("[EMBY] Library scan started")
            return {"success": True, "message": "Library scan started"}
        else:
            logger.error("[EMBY] scan failed: HTTP %s", res.status_code)
            return {"error": f"emby_http_{res.status_code}"}
    except Exception:
        logger.exception("[EMBY] refresh_library failed")
        return {"error": "refresh_library_failed"}


async def get_latest_items(db: AsyncSession, limit: int = 50) -> list:
    """Fetch the latest media added on Emby."""
    cfg = await _get_emby_config(db)
    if not cfg:
        return []

    url, api_key = cfg
    headers = {"X-Emby-Token": api_key}

    try:
        client = get_internal_client()
        res = await client.get(
            f"{url}/Items",
            params={
                "SortBy": "DateCreated",
                "SortOrder": "Descending",
                "IncludeItemTypes": "Movie,Episode",
                "Recursive": "true",
                "Fields": "DateCreated,Overview,ProviderIds,PremiereDate,SeriesProviderIds",
                "Limit": limit
            },
            headers=headers,
            timeout=20.0
        )
        if res.status_code == 200:
            return res.json().get("Items", [])
        return []
    except Exception:
        logger.exception("[EMBY] get_latest_items failed")
        return []


async def fetch_item_by_id(db: AsyncSession, item_id: str) -> dict | None:
    """Re-fetch a single Emby item by Id, with the same Fields as the latest-items query.

    Used by the notification engine to pick up metadata Emby may have
    enriched after the initial detection (Overview, ProductionYear,
    ProviderIds…) and avoid sending half-empty Discord cards.
    """
    if not item_id:
        return None
    cfg = await _get_emby_config(db)
    if not cfg:
        return None

    url, api_key = cfg
    headers = {"X-Emby-Token": api_key}

    try:
        client = get_internal_client()
        res = await client.get(
            f"{url}/Items",
            params={
                "Ids": item_id,
                "Fields": "DateCreated,Overview,ProviderIds,PremiereDate,SeriesProviderIds",
            },
            headers=headers,
            timeout=10.0,
        )
        if res.status_code == 200:
            items = res.json().get("Items", [])
            return items[0] if items else None
        return None
    except Exception:
        logger.exception("[EMBY] fetch_item_by_id %s failed", item_id)
        return None


def _item_group_key(item: dict) -> str:
    """Grouping key for duplicate detection (TMDB > IMDB > heuristic)."""
    providers = item.get("ProviderIds", {})
    if item.get("Type") == "Episode":
        series_name = item.get("SeriesName") or "Unknown"
        s_num = item.get("ParentIndexNumber")
        e_num = item.get("IndexNumber")
        if "Tmdb" in providers:
            return f"ep_tmdb_{providers['Tmdb']}"
        if "Imdb" in providers:
            return f"ep_imdb_{providers['Imdb']}"
        if s_num is not None and e_num is not None:
            ep_year = item.get("ProductionYear") or (item.get("PremiereDate", "")[:4])
            return f"episode_{series_name}_{ep_year}_s{s_num}_e{e_num}"
        return f"episode_id_{item.get('Id')}"

    m_year = item.get("ProductionYear") or (item.get("PremiereDate", "")[:4])
    if "Tmdb" in providers:
        return f"tmdb_{providers['Tmdb']}"
    if "Imdb" in providers:
        return f"imdb_{providers['Imdb']}"
    return f"name_{item.get('Name')}_{m_year}"


def _listed_episodes(item: dict) -> tuple[int | None, int, int] | None:
    """The season, first and last episode the media server gives an item."""
    first = item.get("IndexNumber")
    if item.get("Type") != "Episode" or first is None:
        return None
    return item.get("ParentIndexNumber"), first, item.get("IndexNumberEnd") or first


def _loose_id(item: dict) -> str | None:
    """The item's own id when a bare name is all that groups it with others."""
    by_name_alone = _item_group_key(item) == f"name_{item.get('Name')}_"
    return str(item.get("Id")) if by_name_alone else None


def _add_sources(sources: dict[str, dict], item: dict) -> None:
    """The files of ``item``, by path: one named twice is one. What waits in the trash is no copy, whatever the
    media server makes of it."""
    for src in item.get("MediaSources", []):
        path = src.get("Path")
        if not path or path in sources or is_in_trash(path):
            continue

        video_stream = next(
            (s for s in src.get("MediaStreams", []) if s.get("Type") == "Video"),
            {},
        )
        sources[path] = {
            "path": path,
            "name": path.replace("\\", "/").split("/")[-1],
            "resolution": resolution_of(video_stream) or "N/A",
            "codec": video_stream.get("Codec", "N/A").upper(),
            "size_bytes": src.get("Size", 0) or 0,
            "height": lines_of(video_stream),
            "bitrate": video_stream.get("BitRate", 0) or src.get("Bitrate", 0) or 0,
            "duration_s": (src.get("RunTimeTicks") or 0) // _TICKS_PER_SECOND,
            "audio": languages_spoken(src),
            "subtitles": [language_of_track(track) for track in tracks_of(src, "Subtitle")],
            "listed_episodes": _listed_episodes(item),
            "loose_id": _loose_id(item),
        }


def _build_duplicate_entry(key: str, main_item: dict, all_sources: dict) -> dict:
    title = main_item.get("Name") or "Unknown"

    year = main_item.get("ProductionYear") or (main_item.get("PremiereDate") or "")[:4]

    if main_item.get("Type") == "Episode":
        s_num = main_item.get("ParentIndexNumber")
        e_num = main_item.get("IndexNumber")
        if s_num is not None and e_num is not None:
            title = f"{main_item.get('SeriesName', '')} - S{s_num:02d}E{e_num:02d} - {title}"
        else:
            title = f"{main_item.get('SeriesName', '')} - {title}"

    thumb_id = main_item.get("SeriesId") if main_item.get("Type") == "Episode" else main_item.get("Id")
    return {
        "id": main_item.get("Id"),
        "group": key,
        "title": title,
        "year": str(year) if year else "",
        "poster": f"/api/emby/image/{thumb_id}" if thumb_id else "",
        "sources": list(all_sources.values()),
    }


def _with_copies(titles: dict[str, tuple[dict, dict[str, dict]]]) -> list[dict]:
    """The titles of several files. ``shared``: a file that another title lists too, and may have no other. Known by
    its name and its size, or its length when the media server gives none: a pool of disks gives it another path."""
    def mark(source: dict) -> tuple:
        return source["name"], source["size_bytes"] or source["duration_s"] or source["path"]

    holders = Counter(one for _, sources in titles.values() for one in {mark(source) for source in sources.values()})
    entries = [_build_duplicate_entry(key, shown, sources) for key, (shown, sources) in titles.items() if len(sources) > 1]
    for entry in entries:
        for source in entry["sources"]:
            source["shared"] = holders[mark(source)] > 1
    return entries


async def scan_duplicates(db: AsyncSession, progress_cb=None) -> list | None:
    """Duplicate media (movies or episodes) on Emby. ``None`` when it cannot be read, or gives nothing:
    that is not a library without duplicates.

    Page after page, each title reduced to what the list shows of it: a large library at once takes
    hundreds of megabytes. A title added or removed meanwhile can hide another, until the next search."""
    cfg = await _get_emby_config(db)
    if not cfg:
        return None

    url, api_key = cfg
    await release_connection(db)
    # By title: how it is shown, then its files.
    titles: dict[str, tuple[dict, dict[str, dict]]] = {}
    start = 0
    try:
        client = get_internal_client()
        while True:
            res = await client.get(
                f"{url}/Items",
                params={
                    "Recursive": "true",
                    "IncludeItemTypes": "Movie,Episode",
                    "Fields": "MediaSources,ProviderIds,Path,PremiereDate",
                    "EnableTotalRecordCount": "true",
                    "Limit": DUPLICATES_PAGE,
                    "StartIndex": start,
                },
                headers={"X-Emby-Token": api_key},
                timeout=30.0,
            )
            if res.status_code != 200:
                logger.warning("[EMBY] Duplicates: HTTP %s from title %s on", res.status_code, start)
                return None
            page = res.json()
            items, total = page.get("Items") or [], page.get("TotalRecordCount") or 0
            for item in items:
                # What groups a title nobody identified: some disks keep an accent apart from its letter.
                item.update({name: unicodedata.normalize("NFC", item[name]) for name in ("Name", "SeriesName") if item.get(name)})
                shown = {field: item[field] for field in _SHOWN if field in item}
                _, sources = titles.setdefault(_item_group_key(item), (shown, {}))
                _add_sources(sources, item)
            start += len(items)
            if progress_cb:
                progress_cb(start, total, "Analyzing media...")
            if not items or start >= total:
                break
    except Exception:
        logger.exception("Error scan_duplicates")
        return None
    if not titles:
        return None
    return _with_copies(titles)


async def search_series_id(db: AsyncSession, series_name: str) -> str | None:
    """Find the Emby ID of a series by its exact name."""
    cfg = await _get_emby_config(db)
    await release_connection(db)
    if not cfg or not series_name:
        return None

    url, api_key = cfg
    headers = {"X-Emby-Token": api_key}

    try:
        client = get_internal_client()
        res = await client.get(
            f"{url}/Items",
            params={
                "SearchTerm": series_name,
                "IncludeItemTypes": "Series",
                "Recursive": "true",
                "Limit": 1,
                "Fields": "PrimaryImageAspectRatio",
            },
            headers=headers, timeout=10.0,
        )
        if res.status_code == 200:
            items = res.json().get("Items", [])
            if items:
                return items[0].get("Id", "")
        return None
    except Exception:
        logger.exception("[EMBY] search_series_id failed")
        return None
