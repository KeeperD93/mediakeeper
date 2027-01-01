"""The subtitles of a series, season by season, and how many OpenSubtitles has for a title."""
import time as _time
from collections.abc import Mapping

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import release_connection
from core.http_client import get_external_client, get_internal_client

from . import auth
from ._constants import OS_API_BASE, logger
from ._lang import _normalize_lang, short_lang
from ._readable import readable_languages

# Cache memory for les counts (1h TTL)
_os_count_cache: dict[str, tuple[int, float]] = {}
_OS_COUNT_TTL = 3600

_EPISODES_A_PAGE = 500


async def _episodes_of(client: httpx.AsyncClient, url: str, headers: Mapping[str, str], series_id: str) -> list[dict] | None:
    """All of them, page after page: the longest series have thousands. ``None`` when a page does not come."""
    episodes: dict[str, dict] = {}
    start = 0
    while True:
        res = await client.get(f"{url}/Items", params={
            "ParentId": series_id,
            "IncludeItemTypes": "Episode",
            "Recursive": "true",
            "Fields": "MediaSources,MediaStreams,ParentIndexNumber,IndexNumber",
            "SortBy": "ParentIndexNumber,IndexNumber",
            "SortOrder": "Ascending",
            "StartIndex": str(start),
            "Limit": str(_EPISODES_A_PAGE),
            "EnableTotalRecordCount": "true",
        }, headers=headers, timeout=30.0)
        if res.status_code != 200:
            return None
        answer = res.json()
        page = answer.get("Items") or []
        known = len(episodes)
        episodes.update({episode["Id"]: episode for episode in page})
        start += len(page)
        # Some versions announce no total: the last page is then the one that brings nothing new.
        if len(episodes) == known or 0 < (answer.get("TotalRecordCount") or 0) <= start:
            return list(episodes.values())


async def get_series_matrix(
    db: AsyncSession,
    series_id: str,
    languages: list[str] | None = None,
) -> dict:
    """Return une matrice season×episode with le statut sous-titres par langue."""
    from services.emby import _get_emby_config

    if languages is None:
        from services.subtitle_profiles import get_default_profile_languages
        languages = await get_default_profile_languages(db) or ["fre", "eng"]
    languages = [_normalize_lang(lang) for lang in languages if lang.strip()]

    cfg = await _get_emby_config(db)
    await release_connection(db)
    if not cfg:
        return {"series_name": "", "seasons": {}, "languages": languages, "total_episodes": 0, "coverage": {}}

    url, api_key = cfg
    headers = {"X-Emby-Token": api_key}
    client = get_internal_client()

    try:
        series_res = await client.get(
            f"{url}/Items/{series_id}",
            headers=headers, timeout=8.0,
        )
        series_name = series_res.json().get("Name", "") if series_res.status_code == 200 else ""

        episodes = await _episodes_of(client, url, headers, series_id)
        if episodes is None:
            return {"series_name": series_name, "seasons": {}, "languages": languages, "total_episodes": 0, "coverage": {}}

        seasons = {}
        for ep in episodes:
            s_num = ep.get("ParentIndexNumber") or 0
            e_num = ep.get("IndexNumber") or 0
            if s_num == 0 or e_num == 0:
                continue

            # In two files, it is still one episode: it has the languages of either.
            cell = seasons.setdefault(str(s_num), {"episodes": {}})["episodes"].setdefault(str(e_num), {
                "status": dict.fromkeys(languages, False),
                "item_id": ep.get("Id", ""),
                "name": ep.get("Name", ""),
            })
            sources = ep.get("MediaSources") or [{}]
            for lang in readable_languages(sources[0].get("MediaStreams") or []) & cell["status"].keys():
                cell["status"][lang] = True

        shown = [cell["status"] for season in seasons.values() for cell in season["episodes"].values()]
        total_episodes = len(shown)
        coverage = {
            lang: round(sum(status[lang] for status in shown) / total_episodes * 100, 1) if shown else 0
            for lang in languages
        }

        return {
            "series_name": series_name,
            "seasons": seasons,
            "languages": languages,
            "total_episodes": total_episodes,
            "coverage": coverage,
        }

    except Exception as e:
        logger.error("[opensubtitles] Series matrix error: %s", e)
        return {"series_name": "", "seasons": {}, "languages": languages, "total_episodes": 0, "coverage": {}}


async def get_available_counts(db: AsyncSession, items: list[dict]) -> dict:
    """Return le number de sous-titres availables sur OpenSubtitles for each item.
    items: [{"imdb_id": "tt123", "tmdb_id": "456", "type": "Movie"}, ...]
    Return: {"tt123": 47, "456": 12, ...}
    """
    headers = await auth._get_headers(db)
    if not headers:
        return {}

    from services.subtitle_profiles import get_default_profile_languages
    prof_langs = await get_default_profile_languages(db)
    await release_connection(db)

    counts = {}
    client = get_external_client()
    now = _time.time()

    for item in items[:10]:
        cache_key = item.get("imdb_id") or item.get("tmdb_id") or ""
        if not cache_key:
            continue

        if cache_key in _os_count_cache:
            cached_count, cached_at = _os_count_cache[cache_key]
            if now - cached_at < _OS_COUNT_TTL:
                counts[cache_key] = cached_count
                continue

        params = {"languages": ",".join(short_lang(lang)[:2] for lang in (prof_langs or ["fre", "eng"]))}
        if item.get("imdb_id"):
            params["imdb_id"] = item["imdb_id"].replace("tt", "")
        elif item.get("tmdb_id"):
            params["tmdb_id"] = item["tmdb_id"]

        try:
            res = await client.get(
                f"{OS_API_BASE}/subtitles",
                params=params,
                headers=headers,
                timeout=10.0,
            )
            if res.status_code == 200:
                total = res.json().get("total_count", 0)
                counts[cache_key] = total
                _os_count_cache[cache_key] = (total, now)
            else:
                counts[cache_key] = 0
        except Exception:
            counts[cache_key] = 0

    return counts
