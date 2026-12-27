"""Public API: delete embedded audio/subtitle streams via a safe FFmpeg remux.

The remux itself (checks of the tracks and of the file, copy kept aside,
atomic replacement) lives in :mod:`._remux`. This module owns the
orchestration: resolving the local file from Emby metadata, calling the safe
remux, and refreshing Emby on success.
"""
import asyncio
import contextlib
import os
from pathlib import Path

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from constants.subtitle_errors import LOCAL_FILE_NOT_FOUND
from core.database import release_connection
from core.http_client import get_internal_client
from ._constants import logger
from ._remux import _safe_remux
from .paths import _resolve_local_path, note_rewritten, sizes_for
from .rollback_retention import DEFAULT_RETENTION_SECONDS
from .streams import _extract_first_emby_item

_DAY_S = 24 * 3600


async def _resolve_remove_target(db: AsyncSession, item_id: str) -> tuple[dict, dict | None]:
    """Resolve the local file of an item. Returns (ctx, error_dict)."""
    # Imported lazily so a test-patched ``services.emby._get_emby_config`` is
    # resolved at call time rather than bound once at module import.
    from services.emby import _get_emby_config

    cfg = await _get_emby_config(db)
    if not cfg:
        return {}, {"error": "emby_not_configured"}

    url, api_key = cfg
    headers = {"X-Emby-Token": api_key}
    client = get_internal_client()

    try:
        res = await client.get(
            f"{url}/Items",
            params={"Ids": item_id, "Fields": "MediaSources,MediaStreams,Path", "Limit": "1"},
            headers=headers, timeout=10.0,
        )
        if res.status_code != 200:
            return {}, {"error": f"emby_error_{res.status_code}"}

        item_data = _extract_first_emby_item(res.json())
        if not item_data:
            return {}, {"error": "item_not_found"}
        sources = item_data.get("MediaSources") or []
        if not sources:
            return {}, {"error": "no_media_source"}

        file_path = sources[0].get("Path", "")
        if not file_path:
            return {}, {"error": "no_file_path"}
        size = sources[0].get("Size") or 0
        local_path = await _resolve_local_path(db, file_path, size=size)
        if not local_path or not Path(local_path).exists():
            return {}, {"error": LOCAL_FILE_NOT_FOUND}

        # The original, for a link to stay one.
        original = await asyncio.to_thread(os.path.realpath, local_path)
        return {
            "url": url, "headers": headers, "client": client,
            "local_path": original, "emby_path": file_path, "emby_size": size,
        }, None
    except Exception:
        logger.exception("[opensubtitles] Resolve remove target failed")
        return {}, {"error": "resolve_target_failed"}


async def _refresh_emby(client: httpx.AsyncClient, url: str, headers: dict, item_id: str) -> None:
    try:
        await client.post(
            f"{url}/Items/{item_id}/Refresh",
            headers=headers, timeout=10.0,
        )
    except Exception as exc:  # noqa: BLE001 -- refresh is best-effort
        logger.debug("[opensubtitles] Emby refresh failed for %s: %s", item_id, exc)


async def remove_streams(
    db: AsyncSession, item_id: str, streams: list[dict], file_size: int, *, accept_region_loss: bool = False,
) -> dict:
    """Delete embedded tracks of one file, all in a single safe FFmpeg remux.

    ``streams`` and ``file_size`` are what the screen showed: see
    :func:`._remux._safe_remux`, which refuses to touch anything else. Refused for the regions of the
    other tracks alone, the answer says which: asked again with ``accept_region_loss``, it goes on."""
    ctx, err = await _resolve_remove_target(db, item_id)
    if err:
        return err
    # A big film keeps ffmpeg busy for minutes.
    await release_connection(db)
    # At the same path too: what is mounted there can be another library than that of the media server.
    if ctx["emby_size"] and file_size not in sizes_for(ctx["emby_path"], ctx["emby_size"]):
        logger.warning("[opensubtitles] Not the size of %s (%s), nothing removed", ctx["emby_path"], ctx["emby_size"])
        return {"error": "file_changed"}

    local_path = ctx["local_path"]
    logger.info(
        "[opensubtitles] Removing streams %s from %s",
        [stream["index"] for stream in streams], local_path,
    )
    failure, rollback_path = await _safe_remux(
        Path(local_path), streams, file_size, accept_region_loss=accept_region_loss,
    )
    if failure is not None:
        return {"error": failure.code, **({"regions": failure.regions} if failure.regions else {})}

    with contextlib.suppress(OSError):  # Moved since: nothing to find there any more.
        note_rewritten(ctx["emby_path"], ctx["emby_size"], await asyncio.to_thread(os.path.getsize, local_path))
    await _refresh_emby(ctx["client"], ctx["url"], ctx["headers"], item_id)

    return {
        "success": True,
        "removed_count": len(streams),
        # The name alone: the copy is in the folder of its file, and server
        # paths stay on the server.
        "backup": {
            "file_name": rollback_path.name,
            "kept_days": DEFAULT_RETENTION_SECONDS // _DAY_S,
        },
    }
