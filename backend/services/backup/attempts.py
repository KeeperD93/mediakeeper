"""The archives the scheduled backup leaves incomplete, each replaced by the next try.

The task tries again until a backup is complete, and an archive that lacks a part is written
all the same. It notes the name of each: only those are removed here. The file name or the
label proves nothing, an administrator can type "auto" or put an archive back in the folder.
"""
import asyncio
import json
import logging
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from services.settings import get_setting, set_setting

from .create import BackupResult
from .listing import delete_incomplete_backups, get_backup_path

logger = logging.getLogger("mediakeeper.backup")

INCOMPLETE_ATTEMPTS_KEY = "backup.incomplete_attempts"


async def replace_incomplete_attempts(db: AsyncSession, result: BackupResult) -> None:
    """Now that ``result`` is written, remove what the earlier tries left; note it in turn if
    it is incomplete. Trouble here is logged: the backup just made stands."""
    try:
        noted = await _noted_attempts(db)
        left = await asyncio.to_thread(_remove, noted, result.path.parent) if noted else []
        if not result.complete:
            left.append(result.path.name)
        if left != noted:
            await set_setting(db, INCOMPLETE_ATTEMPTS_KEY, json.dumps(left))
    except Exception:
        logger.exception("[backup] The archives of the earlier tries could not be replaced")


async def _noted_attempts(db: AsyncSession) -> list[str]:
    try:
        noted = json.loads(await get_setting(db, INCOMPLETE_ATTEMPTS_KEY) or "[]")
    except ValueError:
        return []
    return [name for name in noted if isinstance(name, str)] if isinstance(noted, list) else []


def _remove(names: list[str], backup_dir: Path) -> list[str]:
    """Returns the names still in the folder (worker thread): the last one that holds the
    database stays until a newer one does."""
    delete_incomplete_backups(names, backup_dir)
    return [name for name in names if get_backup_path(name, backup_dir)]
