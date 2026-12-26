"""Import / purge of a Jellystats backup."""
import asyncio
import logging

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from api._recalculation import OUTSIDE_RECALCULATION
from api.auth import get_current_user
from constants.uploads import FORM_MARGIN_BYTES, MAX_STATS_IMPORT_BYTES
from core.database import get_db
from models.user import User
from services.stats import (
    import_jellystats_backup,
    purge_jellystats_import,
    read_backup,
)

logger = logging.getLogger("mediakeeper.api.stats")
router = APIRouter()

_IMPORT_CHUNK_SIZE = 1024 * 1024


async def _read_limited_json_upload(file: UploadFile) -> bytes:
    content = bytearray()
    while True:
        chunk = await file.read(_IMPORT_CHUNK_SIZE)
        if not chunk:
            break
        content.extend(chunk)
        if len(content) > MAX_STATS_IMPORT_BYTES:
            size_mb = len(content) // (1024 * 1024)
            raise ValueError(f"File too large ({size_mb} MB). Maximum: 200 MB")
    return bytes(content)


@router.post(
    "/import/jellystats",
    dependencies=OUTSIDE_RECALCULATION,
    max_body_size=MAX_STATS_IMPORT_BYTES + FORM_MARGIN_BYTES,
)
async def import_jellystats(
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """
    Import a Jellystats backup (JSON, or one line of JSON per row).
    Imports jf_playback_activity -> playback_sessions
    and jf_libraries -> library_cache.
    """
    if not (file.filename or "").lower().endswith((".json", ".jsonl")):
        raise HTTPException(status_code=400, detail="import_invalid_format")

    try:
        content = await _read_limited_json_upload(file)
    except ValueError as exc:
        # _read_limited_json_upload raises ValueError when the upload
        # exceeds MAX_STATS_IMPORT_BYTES — surfaced as a distinct user-actionable
        # code so the frontend can suggest splitting / compressing.
        logger.warning("[stats] jellystats upload exceeds size limit")
        raise HTTPException(status_code=413, detail="import_file_too_large") from exc

    try:
        data = await asyncio.to_thread(read_backup, content)
    except ValueError as exc:
        logger.warning("[stats] jellystats upload invalid JSON")
        raise HTTPException(status_code=400, detail="import_invalid_json") from exc

    try:
        return await import_jellystats_backup(db, data)
    except Exception as exc:
        logger.exception("[stats] jellystats import failed")
        raise HTTPException(status_code=400, detail="import_failed") from exc


@router.post("/import/jellystats/purge", dependencies=OUTSIDE_RECALCULATION)
async def purge_jellystats(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Remove only the data imported from Jellystats."""
    return await purge_jellystats_import(db, admin_user_id=_.id)
