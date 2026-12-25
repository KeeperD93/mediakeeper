"""Subtitle search, download, and user quota."""
import asyncio
import os
import time
import uuid
from pathlib import Path

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from constants.subtitle_errors import (
    FOLDER_NOT_WRITABLE,
    QUOTA_EXHAUSTED,
    SUBTITLE_EXISTS,
)
from core.http_client import get_external_client
from services.path_config import validate_path_in_roots

from . import auth
from ._constants import _SUBTITLE_FILE_EXTENSIONS, OS_API_BASE, logger
from .hashing import compute_quality_score
from .paths import _normalize_path_validation_error

# A legitimate subtitle is a few hundred KB at most; cap the download so a
# malicious OpenSubtitles response or a redirect MITM cannot OOM the backend
# or fill the media volume by streaming gigabytes.
MAX_SUBTITLE_BYTES = 16 * 1024 * 1024
# What few subtitles go beyond: a disk that cannot take it is full.
_ROOM_FOR_ONE = 256 * 1024
# Long after a subtitle is written: a temporary file still there was left behind.
_LEFT_BEHIND_S = 600


async def search_subtitles(
    db: AsyncSession,
    query: str = "",
    imdb_id: str = "",
    tmdb_id: str = "",
    season: int = 0,
    episode: int = 0,
    languages: str = "fr,en",
    moviehash: str = "",
) -> dict:
    """Recherche de sous-titres via OpenSubtitles API."""
    headers = await auth._get_headers(db)
    if not headers:
        return {"error": "not_configured", "results": []}

    params = {}
    if moviehash:
        params["moviehash"] = moviehash
    if imdb_id:
        params["imdb_id"] = imdb_id.replace("tt", "")
    # Pour les episodes, le tmdb_id d'Emby est celui de l'episode, no la series
    # OpenSubtitles attend le tmdb_id de la series → use query + season/episode
    if tmdb_id and not (season and episode):
        params["tmdb_id"] = tmdb_id
    if query:
        params["query"] = query
    if languages:
        params["languages"] = languages
    if season and season > 0:
        params["season_number"] = season
    if episode and episode > 0:
        params["episode_number"] = episode

    params["order_by"] = "download_count"
    params["order_direction"] = "desc"

    try:
        client = get_external_client()
        res = await client.get(
            f"{OS_API_BASE}/subtitles",
            params=params,
            headers=headers,
            timeout=15.0,
        )

        if res.status_code != 200:
            logger.warning("[opensubtitles] Search failed: %s", res.status_code)
            return {"error": f"api_error_{res.status_code}", "results": []}

        data = res.json()
        results = []
        for item in data.get("data", []):
            attrs = item.get("attributes", {})
            files = attrs.get("files", [])
            feature = attrs.get("feature_details", {})

            hash_match = bool(moviehash and attrs.get("moviehash_match", False))

            for f in files:
                entry = {
                    "file_id": f.get("file_id"),
                    "file_name": f.get("file_name", ""),
                    "language": attrs.get("language", ""),
                    "download_count": attrs.get("download_count", 0),
                    "hearing_impaired": attrs.get("hearing_impaired", False),
                    "foreign_parts_only": attrs.get("foreign_parts_only", False),
                    "ai_translated": attrs.get("ai_translated", False),
                    "machine_translated": attrs.get("machine_translated", False),
                    "ratings": attrs.get("ratings", 0),
                    "from_trusted": attrs.get("from_trusted", False),
                    "upload_date": attrs.get("upload_date", ""),
                    "feature_title": feature.get("title", ""),
                    "feature_year": feature.get("year"),
                    "subtitle_id": item.get("id"),
                    "hash_match": hash_match,
                }
                entry["quality_score"] = compute_quality_score(entry, hash_match)
                results.append(entry)

        results.sort(key=lambda r: r.get("quality_score", 0), reverse=True)

        return {
            "results": results,
            "total": data.get("total_count", len(results)),
        }

    except Exception:
        logger.exception("[opensubtitles] Search failed")
        return {"error": "search_failed", "results": []}


def _can_write(dest: Path) -> bool:
    """By doing it, under another name: a share can refuse what the rights it shows allow."""
    trial = dest.with_name(f".mk-{uuid.uuid4().hex}.tmp")
    try:
        # Where files can be made and not deleted, one stays: not one more each time.
        for left in dest.parent.glob(".mk-*.tmp"):
            if time.time() - left.stat().st_mtime > _LEFT_BEHIND_S:
                left.unlink()
        try:
            trial.touch(exist_ok=False)
            trial.write_bytes(bytes(_ROOM_FOR_ONE))
        finally:
            trial.unlink(missing_ok=True)
    except OSError as exc:
        logger.warning("[opensubtitles] Nothing can be written in %s: %s", dest.parent, exc.strerror)
        return False
    return True


def _write_subtitle(dest: Path, content: bytes, overwrite: bool) -> None:
    """Write a subtitle whole, or leave the file that carries its name as it was.

    Raises ``FileExistsError`` when there is one and *overwrite* is not set."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not overwrite:
        dest.touch(exist_ok=False)
    tmp_path = dest.with_name(f".mk-{uuid.uuid4().hex}.tmp")
    try:
        tmp_path.write_bytes(content)
        os.replace(tmp_path, dest)
    except OSError:
        tmp_path.unlink(missing_ok=True)
        if not overwrite:
            dest.unlink(missing_ok=True)
        raise


def _why_refused(answer: httpx.Response) -> str:
    """Once the downloads of the day are used up, the refusal says how many are left: none, or -1."""
    try:
        if answer.json()["remaining"] <= 0:
            return QUOTA_EXHAUSTED
    except (ValueError, KeyError, TypeError):  # Another refusal, or the page of a proxy.
        logger.debug("[opensubtitles] Refused without a quota: %s", answer.status_code)
    return f"download_request_failed_{answer.status_code}"


async def download_subtitle(
    db: AsyncSession,
    file_id: int,
    destination_path: str,
    media_duration_sec: float = 0,
    allow_any_path: bool = False,
    overwrite: bool = False,
) -> dict:
    """Download a subtitle and write it to disk.
    A file already there is only replaced with *overwrite*.
    If media_duration_sec > 0, check sync after writing.
    Automatically converts encoding to UTF-8 if needed.
    """
    headers = await auth._get_headers(db)
    if not headers:
        return {"error": "not_configured"}

    try:
        if allow_any_path:
            dest = Path(destination_path).expanduser().resolve(strict=False)
        else:
            dest, path_error = validate_path_in_roots(
                destination_path,
                allow_missing=True,
                must_be_dir=False,
                allowed_suffixes=_SUBTITLE_FILE_EXTENSIONS,
                label="Subtitle file",
            )
            if dest is None:
                return {"error": _normalize_path_validation_error(str(path_error))}

        # Before the download: each one is taken from the user's quota.
        if not overwrite and await asyncio.to_thread(dest.exists):
            return {"error": SUBTITLE_EXISTS}
        if not await asyncio.to_thread(_can_write, dest):
            return {"error": FOLDER_NOT_WRITABLE}

        client = get_external_client()

        res = await client.post(
            f"{OS_API_BASE}/download",
            json={"file_id": file_id},
            headers=headers,
            timeout=15.0,
        )

        if res.status_code != 200:
            return {"error": _why_refused(res)}

        data = res.json()
        download_link = data.get("link")
        remaining = data.get("remaining", 0)
        reset_time = data.get("reset_time", "")

        if not download_link:
            return {"error": "no_download_link"}

        content = bytearray()
        async with client.stream(
            "GET", download_link, timeout=30.0, follow_redirects=True,
        ) as sub_res:
            if sub_res.status_code != 200:
                return {"error": f"download_failed_{sub_res.status_code}"}
            async for chunk in sub_res.aiter_bytes():
                content.extend(chunk)
                if len(content) > MAX_SUBTITLE_BYTES:
                    return {"error": "subtitle_too_large"}

        try:
            await asyncio.to_thread(_write_subtitle, dest, bytes(content), overwrite)
        except FileExistsError:
            return {"error": SUBTITLE_EXISTS}

        logger.info("[opensubtitles] Downloaded subtitle → %s", dest)

        result = {
            "success": True,
            "path": str(dest),
            "size": len(content),
            "remaining": remaining,
            "reset_time": reset_time,
        }

        try:
            from services.subtitle_tools import fix_encoding
            enc_result = fix_encoding(str(dest), allow_any_path=allow_any_path)
            result["encoding"] = enc_result
        except Exception as e:
            logger.warning("[opensubtitles] Encoding fix error: %s", e)

        if media_duration_sec > 0:
            try:
                from services.subtitle_tools import check_desync
                desync = check_desync(str(dest), media_duration_sec, allow_any_path=allow_any_path)
                result["desync"] = desync
                if desync.get("desynced"):
                    logger.warning(
                        "[opensubtitles] Desync detected for %s: delta=%ss",
                        dest,
                        desync["delta_sec"],
                    )
            except Exception as e:
                logger.warning("[opensubtitles] Desync check error: %s", e)

        return result

    except Exception:
        logger.exception("[opensubtitles] Download failed")
        return {"error": "download_failed"}


async def get_quota(db: AsyncSession) -> dict:
    """Return quota info (remaining downloads)."""
    headers = await auth._get_headers(db)
    if not headers:
        return {"error": "not_configured"}

    try:
        client = get_external_client()
        res = await client.get(
            f"{OS_API_BASE}/infos/user",
            headers=headers,
            timeout=10.0,
        )
        if res.status_code == 200:
            data = res.json().get("data", {})
            return {
                "remaining_downloads": data.get("remaining_downloads", 0),
                "allowed_downloads": data.get("allowed_downloads", 0),
                "level": data.get("level", ""),
                "vip": data.get("vip", False),
                "reset_time": data.get("reset_time", ""),
            }
        return {"error": f"api_error_{res.status_code}"}
    except Exception:
        logger.exception("[opensubtitles] Quota failed")
        return {"error": "quota_failed"}
