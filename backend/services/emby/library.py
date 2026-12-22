"""Emby/Jellyfin library: scan, latest additions, duplicates, series search."""
import logging

from sqlalchemy.ext.asyncio import AsyncSession

from core.http_client import get_internal_client
from services.media_manager import format_size

from .config import _get_emby_config

logger = logging.getLogger("mediakeeper.emby")

_TICKS_PER_SECOND = 10_000_000


async def refresh_library(db: AsyncSession) -> dict:
    """Start a full scan of the Emby/Jellyfin library."""
    cfg = await _get_emby_config(db)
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


def _collect_sources(group: list) -> dict:
    """Deduplicate a group's sources by path and enrich metadata."""
    all_sources: dict = {}
    for item in group:
        for src in item.get("MediaSources", []):
            path = src.get("Path")
            if not path or path in all_sources:
                continue

            size_bytes = src.get("Size", 0)
            video_stream = next(
                (s for s in src.get("MediaStreams", []) if s.get("Type") == "Video"),
                {},
            )
            height = video_stream.get("Height", 0)
            resolution = (
                "4K" if height >= 2100
                else "1080p" if height >= 1000
                else "720p" if height >= 700
                else "SD" if height > 0 else "N/A"
            )

            all_sources[path] = {
                "path": path,
                "name": path.replace("\\", "/").split("/")[-1],
                "resolution": resolution,
                "codec": video_stream.get("Codec", "N/A").upper(),
                "size_label": format_size(size_bytes) if size_bytes else "Unknown",
                "size_bytes": size_bytes or 0,
                "height": height,
                "bitrate": video_stream.get("BitRate", 0) or src.get("Bitrate", 0) or 0,
                "duration_s": (src.get("RunTimeTicks") or 0) // _TICKS_PER_SECOND,
                "listed_episodes": _listed_episodes(item),
                "loose_id": _loose_id(item),
            }
    return all_sources


def _build_duplicate_entry(key: str, group: list, all_sources: dict) -> dict:
    main_item = group[0]
    title = main_item.get("Name") or "Unknown"

    year = main_item.get("ProductionYear")
    if not year and main_item.get("PremiereDate"):
        year = main_item.get("PremiereDate")[:4]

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


async def get_duplicates(db: AsyncSession, progress_cb=None) -> list:
    """Duplicate media (movies or episodes) on Emby, none when it cannot be read."""
    return await scan_duplicates(db, progress_cb) or []


async def scan_duplicates(db: AsyncSession, progress_cb=None) -> list | None:
    """The same, telling a library without duplicates from one nothing was read
    of, for which it answers ``None``."""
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
                "Recursive": "true",
                "IncludeItemTypes": "Movie,Episode",
                "Fields": "MediaSources,ProviderIds,Path,PremiereDate",
            },
            headers=headers,
            timeout=30.0
        )
        if res.status_code != 200:
            return None

        items = res.json().get("Items", [])
        if not items:
            return None
        total_items = len(items)
        grouped: dict[str, list] = {}

        for idx, item in enumerate(items):
            if progress_cb and idx % 100 == 0:
                progress_cb(idx, total_items, "Analyzing media...")
            key = _item_group_key(item)
            grouped.setdefault(key, []).append(item)

        duplicates = []
        total_groups = len(grouped)
        for gi, (key, group) in enumerate(grouped.items()):
            if progress_cb and gi % 200 == 0:
                progress_cb(total_items + gi, total_items + total_groups, "Detecting duplicates...")
            all_sources = _collect_sources(group)
            if len(all_sources) > 1:
                duplicates.append(_build_duplicate_entry(key, group, all_sources))

        return duplicates
    except Exception:
        logger.exception("Error scan_duplicates")
        return None


async def search_series_id(db: AsyncSession, series_name: str) -> str | None:
    """Find the Emby ID of a series by its exact name."""
    cfg = await _get_emby_config(db)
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
