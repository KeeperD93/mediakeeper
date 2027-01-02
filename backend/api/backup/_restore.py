"""Endpoints: restore from an existing file, ZIP upload-restore, and JSON.

File work (upload copy, archive checks, reads) runs off the event loop.
"""
import asyncio
import json
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from api.auth import get_current_user
from constants.backup import BACKUP_KEY_MISMATCH, UPLOAD_COPY_PREFIX
from constants.uploads import FORM_MARGIN_BYTES
from core.database import get_db
from core.file_validation import (
    ZIP_MAGIC_PREFIX_BYTES,
    InvalidArchiveError,
    validate_zip_magic_bytes,
    validate_zip_namelist,
    validate_zip_no_bomb,
    validate_zip_not_empty,
)
from models.user import User
from services.backup import (
    get_backup_path,
    resolve_backup_dir,
    restore_backup,
    restore_json_backup,
)
from services.backup.restore import (
    BackupRestoreError,
    InvalidBackupArchiveError,
    open_archive,
)
from services.backup.restore_secrets import BackupKeyMismatchError

from ._schemas import RestoreRequest
from ._shared import (
    BACKUP_ARCHIVE_ALLOWED_NAMES,
    BACKUP_ARCHIVE_ALLOWED_PREFIXES,
    BACKUP_ARCHIVE_NEVER_READ,
    MAX_BACKUP_UNCOMPRESSED_BYTES,
    MAX_BACKUP_UPLOAD_BYTES,
    _parse_components_payload,
    _save_upload_to_path,
    logger,
)


def _validate_uploaded_backup_archive(zip_path: Path) -> None:
    """Run the integrity validators against an uploaded backup archive.

    Raises:
        HTTPException(400): when the file is not a valid backup ZIP, with
        a stable, neutral ``detail`` identifier carried by
        :class:`InvalidArchiveError`.
    """
    try:
        with zip_path.open("rb") as handle:
            magic_prefix = handle.read(ZIP_MAGIC_PREFIX_BYTES)
        validate_zip_magic_bytes(magic_prefix)
        with open_archive(zip_path) as zf:
            validate_zip_not_empty(zf)
            validate_zip_namelist(
                zf,
                allowed_names=BACKUP_ARCHIVE_ALLOWED_NAMES,
                allowed_prefixes=BACKUP_ARCHIVE_ALLOWED_PREFIXES,
            )
            validate_zip_no_bomb(
                zf,
                max_total_uncompressed=MAX_BACKUP_UNCOMPRESSED_BYTES,
                never_read=BACKUP_ARCHIVE_NEVER_READ,
            )
    except InvalidArchiveError as exc:
        raise HTTPException(status_code=400, detail=exc.code) from None
    except InvalidBackupArchiveError:
        raise HTTPException(
            status_code=400, detail="invalid_archive_format"
        ) from None


_RESTORE_WARNING = "This restore does NOT replay pg_dump.sql; restore PostgreSQL relational data manually first — see docs/operations/backup-restore.md."

router = APIRouter()


@router.post("/restore")
async def restore_backup_endpoint(
    req: RestoreRequest,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    path = get_backup_path(req.filename, await resolve_backup_dir(db))
    if not path:
        raise HTTPException(status_code=404, detail="backup_not_found")
    await asyncio.to_thread(_validate_uploaded_backup_archive, path)
    try:
        results = await restore_backup(db, path, components=req.components)
    except InvalidBackupArchiveError as exc:
        raise HTTPException(status_code=400, detail="invalid_archive_format") from exc
    except BackupKeyMismatchError as exc:
        raise HTTPException(status_code=409, detail=BACKUP_KEY_MISMATCH) from exc
    except BackupRestoreError as exc:
        raise HTTPException(status_code=500, detail="backup_restore_failed") from exc
    return {"success": True, "results": results, "warning": _RESTORE_WARNING}


@router.post("/upload-restore", max_body_size=MAX_BACKUP_UPLOAD_BYTES + FORM_MARGIN_BYTES)
async def upload_and_restore(
    file: UploadFile = File(...),
    components: str = Form("{}"),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Upload a backup ZIP file and restore it immediately."""
    filename = Path(file.filename or "").name
    if not filename.lower().endswith(".zip"):
        raise HTTPException(status_code=400, detail="file_must_be_zip")

    backup_dir = await resolve_backup_dir(db)
    tmp = backup_dir / f"{UPLOAD_COPY_PREFIX}{uuid4().hex}.zip"
    await asyncio.to_thread(backup_dir.mkdir, parents=True, exist_ok=True)
    try:
        await _save_upload_to_path(file, tmp)
        await asyncio.to_thread(_validate_uploaded_backup_archive, tmp)
        opts = _parse_components_payload(components)
        try:
            results = await restore_backup(db, tmp, components=opts)
        except InvalidBackupArchiveError as exc:
            raise HTTPException(status_code=400, detail="invalid_archive_format") from exc
        except BackupKeyMismatchError as exc:
            raise HTTPException(status_code=409, detail=BACKUP_KEY_MISMATCH) from exc
        except BackupRestoreError as exc:
            raise HTTPException(status_code=500, detail="backup_restore_failed") from exc
        return {"success": True, "results": results, "warning": _RESTORE_WARNING}
    finally:
        await file.close()
        await asyncio.to_thread(tmp.unlink, missing_ok=True)


@router.post("/upload-restore-json", max_body_size=MAX_BACKUP_UPLOAD_BYTES + FORM_MARGIN_BYTES)
async def upload_and_restore_json(
    file: UploadFile = File(...),
    components: str = Form("{}"),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Upload a JSON backup file and restore it."""
    filename = Path(file.filename or "").name
    if not filename.lower().endswith(".json"):
        raise HTTPException(status_code=400, detail="file_must_be_json")

    backup_dir = await resolve_backup_dir(db)
    tmp = backup_dir / f"{UPLOAD_COPY_PREFIX}{uuid4().hex}.json"
    await asyncio.to_thread(backup_dir.mkdir, parents=True, exist_ok=True)
    try:
        await _save_upload_to_path(file, tmp)
        # Read and parse in a worker thread: an upload can weigh hundreds of MB.
        data = await asyncio.to_thread(lambda: json.loads(tmp.read_text(encoding="utf-8")))
        opts = _parse_components_payload(components)
        try:
            results = await restore_json_backup(db, data, components=opts)
        except BackupKeyMismatchError as exc:
            raise HTTPException(status_code=409, detail=BACKUP_KEY_MISMATCH) from exc
        except BackupRestoreError as exc:
            raise HTTPException(status_code=500, detail="backup_restore_failed") from exc
        if any(str(status).startswith("error:") for status in results.values()):
            raise HTTPException(status_code=500, detail="backup_restore_failed")
        return {"success": True, "results": results, "warning": _RESTORE_WARNING}
    except HTTPException:
        raise
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail="json_file_invalid") from exc
    except Exception as e:
        logger.error("[backup] JSON restore error: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail="backup_restore_failed") from e
    finally:
        await file.close()
        await asyncio.to_thread(tmp.unlink, missing_ok=True)
