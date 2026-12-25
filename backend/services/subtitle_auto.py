"""Automatic download of the subtitles that miss from what arrives in the libraries, by the default profile."""
import asyncio
import logging
from collections import Counter
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from constants.subtitle_errors import (
    FOLDER_NOT_WRITABLE,
    LOCAL_FILE_NOT_FOUND,
    PATH_OUTSIDE_ZONES,
    QUOTA_EXHAUSTED,
    SUBTITLE_EXISTS,
)
from core.database import release_connection
from core.http_client import get_internal_client
from services.emby import _get_emby_config
from services.media_manager import load_categories
from services.opensubtitles import (
    _get_local_path_roots,
    _normalize_lang,
    _resolve_local_path,
    compute_file_hash,
    download_subtitle,
    is_configured,
    search_subtitles,
    short_lang,
    subtitle_beside,
)
from services.subtitle_arrivals import Look, load_progress, next_looks, save_progress
from services.subtitle_history import record_download, was_downloaded
from services.subtitle_profiles import get_default_profile

logger = logging.getLogger("mediakeeper.subtitle_auto")

_IMAGE_CODECS = {"pgssub", "pgs", "vobsub", "dvdsub", "dvbsub", "hdmv_pgs_subtitle", "xsub"}
# After a failure or the last download of the day: not a request every five minutes for nothing.
WAITS_AFTER_A_STOP = timedelta(hours=1)
_BETWEEN_SEARCHES_S = 2
# A title is there some time before the hourly reading that notes its arrival.
_THERE_BEFORE = timedelta(hours=2)
# About one title, and nothing was taken from the quota.
_GOES_ON_AFTER = frozenset({FOLDER_NOT_WRITABLE, LOCAL_FILE_NOT_FOUND, PATH_OUTSIDE_ZONES})


async def check_and_download_new(db: AsyncSession) -> None:
    """Look at the next titles that arrived, and download the subtitle each one misses."""
    profile = await get_default_profile(db)
    cfg = await _get_emby_config(db)
    if not profile or not profile.get("auto_download") or not cfg or not await is_configured(db):
        return
    progress = await load_progress(db)
    now = datetime.now(UTC)
    # Not longer than a stop: noted under a clock years ahead, it would last until then.
    if progress.waits_until and now < progress.waits_until <= now + WAITS_AFTER_A_STOP:
        return
    looks = await next_looks(db, progress)
    progress.waits_until = None
    await save_progress(db, progress)
    if not looks:
        return

    url, api_key = cfg
    emby = _Emby(get_internal_client(), url, {"X-Emby-Token": api_key})
    items = await emby.items([look.item_id for look in looks])
    if items is None:
        return
    await load_categories(db)  # They are set in the process of the pages, this is that of the tasks.
    roots = await _get_local_path_roots(db)
    downloaded, errors = 0, Counter()
    for look in looks:
        item = items.get(look.item_id)
        answer = await _look_at(db, emby, item, look, profile, roots) if item else {}
        error = answer.get("error")
        downloaded += "success" in answer
        errors[error] += 1
        stops = answer.get("remaining", 1) <= 0 or bool(error and error not in _GOES_ON_AFTER)
        if stops:
            progress.waits_until = datetime.now(UTC) + WAITS_AFTER_A_STOP
        # Refused for want of quota, it is the first to be looked at next time.
        if error != QUOTA_EXHAUSTED:
            progress.done(look)
        await save_progress(db, progress)
        if stops:
            logger.info("[subtitle_auto] Stopped until %s: %s", progress.waits_until, error or QUOTA_EXHAUSTED)
            break

    logger.info("[subtitle_auto] Looked at %s titles, downloaded %s subtitles", len(looks), downloaded)
    _say_what_to_set(errors)


def _say_what_to_set(errors: Counter[str | None]) -> None:
    if errors[FOLDER_NOT_WRITABLE]:
        logger.warning(
            "[subtitle_auto] %s files are in folders where nothing can be written: check the access rights and the disk space",
            errors[FOLDER_NOT_WRITABLE],
        )
    if not_found := errors[LOCAL_FILE_NOT_FOUND] + errors[PATH_OUTSIDE_ZONES]:
        logger.warning(
            "[subtitle_auto] %s files are in none of the media folders: mount them at the same path as in Emby",
            not_found,
        )


class _Emby:
    def __init__(self, client: httpx.AsyncClient, url: str, headers: dict[str, str]) -> None:
        self._client, self._url, self._headers = client, url, headers

    async def items(self, item_ids: list[str]) -> dict[str, dict] | None:
        """By id, ``None`` when no answer comes."""
        try:
            res = await self._client.get(f"{self._url}/Items", params={
                "Ids": ",".join(item_ids), "Fields": "MediaSources,MediaStreams,Path,ProviderIds",
            }, headers=self._headers, timeout=30.0)
            if res.status_code == 200:
                return {str(item.get("Id")): item for item in res.json().get("Items") or []}
            logger.warning("[subtitle_auto] Emby returned %s", res.status_code)
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("[subtitle_auto] Emby does not answer: %s", type(exc).__name__)
        return None

    async def refresh(self, item_id: str) -> None:
        try:
            await self._client.post(f"{self._url}/Items/{item_id}/Refresh", headers=self._headers, timeout=10.0)
        except httpx.HTTPError as exc:  # Its next scan sees the file.
            logger.debug("[subtitle_auto] Refresh of %s failed: %s", item_id, type(exc).__name__)


async def _look_at(db: AsyncSession, emby: _Emby, item: dict, look: Look, profile: dict, roots: list) -> dict:
    """What came of the download, or an ``error``; empty when nothing misses or nothing fits. One subtitle a
    day, for the quota: that of the first language in which there is one."""
    try:
        source = (item.get("MediaSources") or [{}])[0]
        streams = source.get("MediaStreams") or []
        # Not opened yet by the media server, which does not know what it holds: tomorrow.
        if look.day == 0 and not streams:
            return {}
        # One that was downloaded and is not there any more was thrown away.
        languages = [
            language for language in _missing_languages(streams, profile)
            if not await was_downloaded(db, look.item_id, short_lang(language), look.arrived_at - _THERE_BEFORE)
        ]
        if not languages:
            return {}
        video = await _resolve_local_path(db, source.get("Path") or "", roots=roots, size=source.get("Size") or 0)
        if not video:
            return {"error": LOCAL_FILE_NOT_FOUND}

        moviehash = await asyncio.to_thread(compute_file_hash, video) or ""
        for language in languages:
            found = await _search(db, item, moviehash, language)
            if "error" in found:
                return found
            best = _best(found.get("results", []), profile)
            if not best:
                continue
            destination = subtitle_beside(video, language)
            answer = await download_subtitle(db, best["file_id"], destination)
            if answer.get("success"):
                await _record(db, item, best, language, destination, answer.get("size"))
                await emby.refresh(look.item_id)
            if answer.get("error") != SUBTITLE_EXISTS:
                return answer
        return {}
    except Exception:
        logger.exception("[subtitle_auto] Failed on item %s", look.item_id)
        await db.rollback()
        return {"error": "failed"}


def _missing_languages(streams: list[dict], profile: dict) -> list[str]:
    held = {
        _normalize_lang(stream["Language"]) for stream in streams
        if stream.get("Type") == "Subtitle" and stream.get("Language")
        and (stream.get("Codec") or "").lower() not in _IMAGE_CODECS
    }
    wanted = [_normalize_lang(language) for language in profile.get("languages") or ["fre", "eng"]]
    return [language for language in wanted if language not in held]


async def _search(db: AsyncSession, item: dict, moviehash: str, language: str) -> dict:
    wanted: dict = {
        "query": item.get("SeriesName") or item.get("Name", ""), "languages": short_lang(language), "moviehash": moviehash,
    }
    providers = item.get("ProviderIds") or {}
    if item.get("Type") == "Movie":
        wanted |= {"tmdb_id": providers.get("Tmdb") or "", "imdb_id": providers.get("Imdb") or ""}
    else:
        wanted |= {"season": item.get("ParentIndexNumber") or 0, "episode": item.get("IndexNumber") or 0}
    await release_connection(db)
    await asyncio.sleep(_BETWEEN_SEARCHES_S)
    return await search_subtitles(db, **wanted)


def _best(results: list[dict], profile: dict) -> dict | None:
    """The first that the profile accepts, they come sorted by score."""
    accepted = (
        result for result in results
        if not (profile.get("exclude_ai") and result.get("ai_translated"))
        and not (profile.get("exclude_machine") and result.get("machine_translated"))
    )
    best = next(accepted, None)
    return best if best and best.get("quality_score", 0) >= profile.get("min_score", 3.0) else None


async def _record(db: AsyncSession, item: dict, best: dict, language: str, destination: str, size: int | None) -> None:
    try:
        await record_download(
            db,
            emby_item_id=item.get("Id", ""),
            media_name=item.get("Name", ""),
            media_type=item.get("Type", ""),
            series_name=item.get("SeriesName"),
            season=item.get("ParentIndexNumber"),
            episode=item.get("IndexNumber"),
            os_file_id=best["file_id"],
            os_subtitle_id=best.get("subtitle_id", ""),
            file_name=best.get("file_name", ""),
            language=short_lang(language),
            destination=destination,
            file_size=size,
            quality_score=best.get("quality_score"),
            hash_match=best.get("hash_match", False),
            hearing_impaired=best.get("hearing_impaired", False),
            from_trusted=best.get("from_trusted", False),
            ai_translated=best.get("ai_translated", False),
            source="auto",
        )
    except Exception as exc:
        logger.warning("[subtitle_auto] History error: %s", exc)
        await db.rollback()
