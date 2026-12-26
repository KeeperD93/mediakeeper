"""Browse Emby : libraries et contenus with statut sous-titres par langue."""
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import release_connection
from core.http_client import get_internal_client

from ._constants import logger
from ._lang import _normalize_lang
from ._listing import Listing, listing
from ._readable import readable_languages

# Whether a title that fits the filter has all the languages.
_ANSWERS = {"missing": False, "complete": True}


def _held(raw: dict) -> set[str]:
    sources = raw.get("MediaSources") or [{}]
    return readable_languages(sources[0].get("MediaStreams") or [])


async def get_emby_libraries(db: AsyncSession) -> list[dict]:
    """Return la liste des libraries Emby."""
    from services.emby import _get_emby_config
    cfg = await _get_emby_config(db)
    await release_connection(db)
    if not cfg:
        return []
    url, api_key = cfg
    headers = {"X-Emby-Token": api_key}
    try:
        client = get_internal_client()
        res = await client.get(f"{url}/Library/VirtualFolders", headers=headers, timeout=10.0)
        if res.status_code != 200:
            return []
        return [{"id": vf.get("ItemId", ""), "name": vf.get("Name", "")}
                for vf in res.json() if vf.get("Name")]
    except Exception as e:
        logger.error("[opensubtitles] Get libraries error: %s", e)
        return []


async def browse_library(
    db: AsyncSession,
    start_index: int = 0,
    limit: int = 50,
    item_types: str = "Movie,Episode",
    search: str = "",
    parent_id: str = "",
    languages: list[str] | None = None,
    status_filter: str = "",
) -> dict:
    """Browse la library Emby with le statut sous-titres par langue.
    status_filter: '' (all), 'missing' (au moins 1 langue missing), 'complete' (all presentes)
    """
    from services.emby import _get_emby_config

    if languages is None:
        from services.subtitle_profiles import get_default_profile_languages
        languages = await get_default_profile_languages(db) or ["fre", "eng"]
    languages = [_normalize_lang(lang) for lang in languages if lang.strip()]

    cfg = await _get_emby_config(db)
    await release_connection(db)
    if not cfg:
        return {"items": [], "total": 0}

    url, api_key = cfg
    headers = {"X-Emby-Token": api_key}
    client = get_internal_client()

    _series_imdb_cache: dict[str, str] = {}

    async def _parse_items(raw_items: list) -> list[dict]:
        """Parse les items bruts Emby en dicts enrichis."""
        parsed = []
        for raw in raw_items:
            sources = raw.get("MediaSources") or []
            file_path = sources[0].get("Path", "") if sources else ""

            sub_langs = _held(raw)
            sub_status = {lang: (lang in sub_langs) for lang in languages}
            providers = raw.get("ProviderIds") or {}
            imdb_id = providers.get("Imdb", "")
            poster_id = raw.get("SeriesId") or raw.get("Id", "") if raw.get("Type") == "Episode" else raw.get("Id", "")

            series_imdb_id = ""
            if raw.get("Type") == "Episode":
                series_id = raw.get("SeriesId", "")
                if series_id:
                    if series_id in _series_imdb_cache:
                        series_imdb_id = _series_imdb_cache[series_id]
                    else:
                        try:
                            sr = await client.get(
                                f"{url}/Items/{series_id}",
                                params={"Fields": "ProviderIds"},
                                headers=headers, timeout=8.0,
                            )
                            if sr.status_code == 200:
                                sp = sr.json().get("ProviderIds") or {}
                                series_imdb_id = sp.get("Imdb", "")
                            _series_imdb_cache[series_id] = series_imdb_id
                        except Exception:
                            _series_imdb_cache[series_id] = ""

            parsed.append({
                "item_id": raw.get("Id", ""),
                "poster_id": poster_id,
                "name": raw.get("Name", ""),
                "type": raw.get("Type", ""),
                "series_name": raw.get("SeriesName"),
                "season": raw.get("ParentIndexNumber"),
                "episode": raw.get("IndexNumber"),
                "year": raw.get("ProductionYear"),
                "file_path": file_path,
                "file_size": (sources[0].get("Size") or 0) if sources else 0,
                "tmdb_id": providers.get("Tmdb", ""),
                "imdb_id": imdb_id,
                "series_imdb_id": series_imdb_id,
                "subtitle_status": sub_status,
                "existing_count": len(sub_langs),
            })
        return parsed

    among = {"IncludeItemTypes": item_types}
    if search:
        among["SearchTerm"] = search
    if parent_id:
        among["ParentId"] = parent_id

    try:
        if status_filter not in _ANSWERS:
            params = {
                **among, "Recursive": "true",
                "Fields": "MediaSources,MediaStreams,Path,ProviderIds",
                "SortBy": "SortName", "SortOrder": "Ascending",
                "StartIndex": start_index, "Limit": limit,
                "EnableImageTypes": "Primary",
            }
            res = await client.get(f"{url}/Items", params=params, headers=headers, timeout=30.0)
            if res.status_code != 200:
                return {"items": [], "total": 0}

            data = res.json()
            items = await _parse_items(data.get("Items", []))
            return {"items": items, "total": data.get("TotalRecordCount", 0)}

        wanted = frozenset(languages)
        titles = listing(
            (cfg, status_filter, wanted, *among.items()),
            lambda: Listing(client, url, headers, among, lambda raw: (wanted <= _held(raw)) is _ANSWERS[status_filter]),
        )
        raw_items, count = await titles.page(start_index, limit)
        return {"items": await _parse_items(raw_items), **count}

    except Exception as e:
        logger.error("[opensubtitles] Browse library error: %s", e)
        return {"items": [], "total": 0}
