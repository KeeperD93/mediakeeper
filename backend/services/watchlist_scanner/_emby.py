"""Emby data access for the watchlist (libraries, series, episodes)."""
import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.emby_errors import EMBY_NOT_CONFIGURED, EMBY_UNREACHABLE
from core.database import release_connection
from core.errors import CodedError
from core.http_client import get_internal_client
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from services.emby import _get_emby_config
from services.portal.iso_lang_map import to_display_code

logger = logging.getLogger("mediakeeper.watchlist.scanner")


class EmbyUnavailable(CodedError):
    """Emby could not be asked, which is not the same as "it holds nothing".

    Only raised by the helpers below when ``strict=True``. A caller that
    persists what it reads (the watchlist scan) must tell the two apart:
    taking a failure for an empty library wipes the stored results.
    """


# Cap the per-episode language list to keep the scan_results JSON bounded
# even on multi-dub releases. Five distinct dubs already covers the worst
# case observed in user libraries.
_MAX_AUDIO_LANGS_PER_EP = 5


def _extract_audio_languages(media_streams: list | None) -> list[str]:
    """Return ordered, de-duplicated 2-letter uppercase audio codes.

    Reads the ``MediaStreams`` array of an Emby episode item, keeps only
    audio streams, maps each one through ``to_display_code`` (which
    rejects empty/unknown codes), and preserves the first occurrence of
    each so the order matches the file's track order.
    """
    if not isinstance(media_streams, list):
        return []
    out: list[str] = []
    seen: set[str] = set()
    for stream in media_streams:
        if not isinstance(stream, dict) or stream.get("Type") != "Audio":
            continue
        raw = stream.get("Language") or stream.get("LanguageCode") or ""
        code = to_display_code(raw)
        if not code or code in seen:
            continue
        seen.add(code)
        out.append(code)
        if len(out) >= _MAX_AUDIO_LANGS_PER_EP:
            break
    return out


async def get_series_libraries(db: AsyncSession, *, strict: bool = False) -> list[dict]:
    """Return the series libraries, ``[]`` when Emby cannot be asked.

    ``strict=True`` raises ``EmbyUnavailable`` instead, so a screen offering the list
    does not present a failure as "you have no library at all".
    """
    cfg = await _get_emby_config(db)
    await release_connection(db)
    if not cfg:
        if strict:
            raise EmbyUnavailable(EMBY_NOT_CONFIGURED)
        return []
    url, ak = cfg
    try:
        r = await get_internal_client().get(f"{url}/Library/VirtualFolders", headers={"X-Emby-Token": ak}, timeout=15.0)
        if r.status_code == 200:
            return [{"id": f.get("ItemId", ""), "name": f.get("Name", ""), "collection_type": f.get("CollectionType", "")}
                    for f in r.json() if f.get("CollectionType", "") in ("tvshows", "")]
        logger.error("get_series_libraries: Emby answered HTTP %s", r.status_code)
    except Exception as e:
        logger.error("get_series_libraries: %s", e)
        if strict:
            raise EmbyUnavailable(EMBY_UNREACHABLE) from e
        return []
    if strict:
        raise EmbyUnavailable(EMBY_UNREACHABLE)
    return []


async def _numbered(db: AsyncSession, series: list[dict]) -> list[dict]:
    """With the TMDB id the title index found for those the media server only knows by another: the trophies
    read that one."""
    found = {item_id: tmdb_id for item_id, tmdb_id in await db.execute(
        select(EmbyTmdbIndex.emby_item_id, EmbyTmdbIndex.tmdb_id).where(EmbyTmdbIndex.media_type == "tv")
    )}
    for item in series:
        ids = item.get("ProviderIds") or {}
        if not str(ids.get("Tmdb") or "").isdecimal() and (number := found.get(item.get("Id"))):
            item["ProviderIds"] = {**ids, "Tmdb": str(number)}
    return series


async def _get_all_emby_series(
    db: AsyncSession, library_id: str = "", *, strict: bool = False,
) -> list[dict]:
    """Return the Emby series items, ``[]`` when Emby cannot be asked.

    ``strict=True`` raises ``EmbyUnavailable`` instead of that empty list, for
    the callers that would otherwise store "no series" as a scan result.
    Commits what the caller has pending (``release_connection``).
    """
    cfg = await _get_emby_config(db)
    await release_connection(db)
    if not cfg:
        if strict:
            raise EmbyUnavailable(EMBY_NOT_CONFIGURED)
        return []
    url, ak = cfg
    params = {"IncludeItemTypes": "Series", "Recursive": "true",
              "Fields": "ProviderIds,Overview,PremiereDate,Status,ChildCount",
              "SortBy": "SortName", "SortOrder": "Ascending"}
    if library_id:
        params["ParentId"] = library_id
    try:
        r = await get_internal_client().get(f"{url}/Items", params=params, headers={"X-Emby-Token": ak}, timeout=30.0)
        if r.status_code == 200:
            return await _numbered(db, r.json().get("Items", []))
        logger.error("_get_all_emby_series: Emby answered HTTP %s", r.status_code)
    except Exception as e:
        logger.error("_get_all_emby_series: %s", e)
        if strict:
            raise EmbyUnavailable(EMBY_UNREACHABLE) from e
        return []
    if strict:
        raise EmbyUnavailable(EMBY_UNREACHABLE)
    return []


async def _get_emby_episodes(
    db: AsyncSession, series_id: str, *, present_only: bool = False, strict: bool = False,
) -> dict[tuple[int, int], list[str]]:
    """Return ``{(season, episode): [audio_lang, …]}`` for the series' episodes.

    Episodes without a resolvable season/episode index are skipped (no
    user-visible match anyway). The audio language list may be empty
    when Emby returns no audio streams for that file. ``present_only``
    also drops the placeholders Emby can list for missing episodes.

    ``{}`` also stands for "Emby could not be asked"; ``strict=True`` raises
    ``EmbyUnavailable`` there instead, so a scan does not read a silent
    failure as "every episode is missing".
    """
    cfg = await _get_emby_config(db)
    if not cfg:
        if strict:
            raise EmbyUnavailable(EMBY_NOT_CONFIGURED)
        return {}
    url, ak = cfg
    try:
        r = await get_internal_client().get(
            f"{url}/Shows/{series_id}/Episodes",
            params={"Fields": "PremiereDate,ProviderIds,MediaStreams,LocationType"},
            headers={"X-Emby-Token": ak}, timeout=20.0)
        if r.status_code == 200:
            out: dict[tuple[int, int], list[str]] = {}
            for ep in r.json().get("Items", []):
                sn = ep.get("ParentIndexNumber")
                en = ep.get("IndexNumber")
                if sn is None or en is None:
                    continue
                if present_only and ep.get("LocationType") == "Virtual":
                    continue
                out[(sn, en)] = _extract_audio_languages(ep.get("MediaStreams"))
            return out
        logger.error("_get_emby_episodes: Emby answered HTTP %s for series %s", r.status_code, series_id)
    except Exception as e:
        logger.error("_get_emby_episodes: %s", e)
        if strict:
            raise EmbyUnavailable(EMBY_UNREACHABLE) from e
        return {}
    if strict:
        raise EmbyUnavailable(EMBY_UNREACHABLE)
    return {}
