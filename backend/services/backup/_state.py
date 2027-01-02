"""Constants, what makes a backup complete, backup destination directory resolution."""
import asyncio
from collections.abc import Iterable
from pathlib import Path
from typing import Literal

from pydantic import StrictBool, TypeAdapter
from sqlalchemy.ext.asyncio import AsyncSession

from services.path_config import get_backup_dir, is_backup_dir_locked

DEFAULT_COMPONENTS = {
    "settings":    True,   # tool config
    "preferences": True,   # user preferences
    "scheduler":   True,   # scheduler
    "watchlist":   True,   # watchlist scan data
    "logs":        False,  # log files
    "pg_dump":     True,   # full PostgreSQL dump
}

# The parts a backup can hold (the keys above): a selection naming another
# part, or giving anything but a boolean, is refused wherever it comes in.
ComponentName = Literal["settings", "preferences", "scheduler", "watchlist", "logs", "pg_dump"]
COMPONENTS_ADAPTER = TypeAdapter(dict[ComponentName, StrictBool])

# In the archive: the database, and the key its secrets are read with.
DATABASE_ENTRY = "pg_dump.sql"
ENCRYPTION_KEY_ARCHIVE_NAME = "secrets/.encryption_key"

# Optional and never restored: a backup missing only its log files still counts
# as complete, so it cannot hold retention up.
OPTIONAL_PARTS = frozenset({"logs"})

RETENTION_DAYS_KEY = "backup.retention_days"
DEFAULT_RETENTION = 30
KEEP_LAST_COMPLETE_KEY = "backup.keep_last_complete"


def is_complete_without(failed: Iterable[str]) -> bool:
    """Whether a backup that lacks these parts counts as complete: the only place that says so."""
    return not set(failed) - OPTIONAL_PARTS


async def get_retention_days(db: AsyncSession) -> int:
    """The configured retention policy (see ``apply_retention_for_setting``)."""
    from services.settings import get_setting

    return int(await get_setting(db, RETENTION_DAYS_KEY) or DEFAULT_RETENTION)


async def keeps_last_complete(db: AsyncSession) -> bool:
    """Whether the last complete backups stay whatever the policy: yes, until an administrator says no."""
    from services.settings import get_setting

    return await get_setting(db, KEEP_LAST_COMPLETE_KEY) != "false"


async def resolve_backup_dir(db: AsyncSession) -> Path:
    """Resolve the active backup directory from the DB setting (single source
    of truth), falling back to the env/default when unset.

    No per-process cache: every caller — including the background worker, which
    previously only read this at boot — sees the directory the admin configured.
    """
    from services.settings import get_setting

    # BACKUP_PATH always wins: when the directory is env-locked, ignore any
    # stale DB override (a value persisted before the lock was added) so backups
    # never land somewhere other than the operator-pinned path.
    saved = "" if is_backup_dir_locked() else await get_setting(db, "backup.directory")
    # BACKUP_PATH is resolved on its disk: a share that froze would hold the whole program.
    return Path(saved).expanduser() if saved else await asyncio.to_thread(get_backup_dir)
