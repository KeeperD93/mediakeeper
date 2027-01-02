"""List, manifest reading, deletion and retention of backups."""
import asyncio
import json
import logging
import os
import re
import threading
import time
import zipfile
from collections import Counter
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum, auto
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from ._state import (
    DATABASE_ENTRY,
    ENCRYPTION_KEY_ARCHIVE_NAME,
    get_retention_days,
    is_complete_without,
    keeps_last_complete,
    resolve_backup_dir,
)

logger = logging.getLogger("mediakeeper.backup")

# The label part allows BACKUP_LABEL_MAX_LENGTH characters (constants/backup.py).
_BACKUP_FILENAME_RE = re.compile(
    r"^mediakeeper_backup_\d{8}_\d{6}(?:_[A-Za-z0-9_-]{1,40})?\.zip$"
)

# Listing, deletion and retention run in worker threads (asyncio.to_thread):
# one lock keeps them from tripping over a file another one just removed.
_FILES_LOCK = threading.Lock()


class _Kind(Enum):
    """What a backup counts as, for those of which the most recent never go."""

    DATABASE = auto()
    COMPLETE = auto()  # it holds the database, and nothing asked for is missing
    WITH_KEY = auto()  # it holds the database, and the key its secrets are read with


# How many of each kind never go, whatever the policy; then what the box of the screen adds,
# which says "three" in words (backup.keepLastComplete).
_NEVER_GO: Mapping[_Kind, int] = {_Kind.DATABASE: 1, _Kind.WITH_KEY: 1}
_LAST_COMPLETE: Mapping[_Kind, int] = {_Kind.COMPLETE: 3}


def _mtime(f: Path) -> float | None:
    try:
        return f.stat().st_mtime
    except FileNotFoundError:  # removed meanwhile by the other process (web / worker)
        return None


@dataclass(frozen=True)
class _Archive:
    """What a backup says of itself, and whether it does hold the database."""

    manifest: dict
    failed: list[str] | None
    has_database: bool
    has_key: bool

    @property
    def complete(self) -> bool:
        # Before the manifest listed the failures, it said a part was in as soon as it
        # was asked for: the database the archive holds, or not, tells better.
        return self.has_database if self.failed is None else is_complete_without(self.failed)

    @property
    def kinds(self) -> set[_Kind]:
        held = {
            _Kind.DATABASE: self.has_database,
            _Kind.COMPLETE: self.has_database and self.complete,
            _Kind.WITH_KEY: self.has_database and self.has_key,
        }
        return {kind for kind, is_one in held.items() if is_one}


def _read_archive(zip_path: Path) -> _Archive | None:
    """None when nothing sure can be read: a damaged file, or a disk that does not answer."""
    try:
        with zipfile.ZipFile(zip_path) as zf:
            manifest = json.loads(zf.read("manifest.json"))
            held = {e.filename for e in zf.infolist() if e.file_size}
        failed = manifest.get("failed")
        if failed is not None and not (isinstance(failed, list) and all(isinstance(p, str) for p in failed)):
            raise ValueError("the list of failures is not one")
    except Exception as e:
        logger.debug("[backup] %s cannot be read: %r", zip_path.name, e)
        return None
    return _Archive(manifest, failed, DATABASE_ENTRY in held, ENCRYPTION_KEY_ARCHIVE_NAME in held)


def list_backups(backup_dir: Path) -> list[dict]:
    """Return the list of backups sorted from newest to oldest."""
    try:
        backup_dir.mkdir(parents=True, exist_ok=True)
    except PermissionError as e:
        logger.warning("[backup] Directory unreachable for backup listing: %s (%s)", backup_dir, e)
        return []
    backups = []
    with _FILES_LOCK:
        for f in sorted(backup_dir.glob("mediakeeper_backup_*.zip"), reverse=True):
            if f.is_symlink():  # not a backup: deleted from the screen, it would take the real one with it
                continue
            try:
                stat = f.stat()
            except FileNotFoundError:  # removed meanwhile by the other process (web / worker)
                continue
            archive = _read_archive(f)
            manifest = archive.manifest if archive else {}
            backups.append({
                "filename":   f.name,
                "size_bytes": stat.st_size,
                "created_at": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
                "label":      manifest.get("label", ""),
                "components": manifest.get("components", {}),
            })
    return backups


def get_backup_path(filename: str, backup_dir: Path) -> Path | None:
    """Return the full path of a backup if the file exists."""
    if not _BACKUP_FILENAME_RE.fullmatch(filename or ""):
        return None
    # Containment guard in the form CodeQL recognises for py/path-injection:
    # os.path.realpath normalisation + a startswith check on the resolved path
    # (see the query help). The filename allowlist above already blocks
    # traversal; downstream sinks must consume the returned Path.
    base = os.path.realpath(backup_dir)
    resolved = os.path.realpath(os.path.join(base, filename))
    if not resolved.startswith(base + os.sep):
        return None
    path = Path(resolved)
    return path if path.is_file() and path.suffix == ".zip" else None


def delete_backup(filename: str, backup_dir: Path) -> bool:
    with _FILES_LOCK:
        path = get_backup_path(filename, backup_dir)
        if not path:
            return False
        path.unlink(missing_ok=True)
        return True


def _delete_backups(
    backup_dir: Path,
    expired: Callable[[Path, float, _Archive], bool],
    *,
    just_made: Path | None = None,
    never_go: Mapping[_Kind, int] = _NEVER_GO,
    why: str = "Retention",
) -> int:
    """Delete the backups for which ``expired``, asked from the newest to the oldest, is true.
    Returns the number removed.

    Never go: one that cannot be read, the one ``just_made``, and the most recent of each kind, as
    many as ``never_go`` says. What is dated after the one just made bears a wrong date, or is of the
    other process (web / worker), which can be cleaning up too and take ours for older: it stays, and
    does not count. A link is not a backup.
    """
    removed = 0
    staying: dict[_Kind, list[Path]] = {kind: [] for kind in never_go}
    with _FILES_LOCK:
        # Not glob: it takes a folder it cannot read for an empty one, and nobody would know.
        archives = [f for f in backup_dir.iterdir() if f.match("mediakeeper_backup_*.zip") and not f.is_symlink()]
        dates = {f: m for f in archives if (m := _mtime(f)) is not None}
        if just_made and just_made not in dates:
            return 0  # The other process has just cleaned up, or the folder was changed meanwhile.
        dated = [(f == just_made, m, f) for f, m in dates.items() if not just_made or f == just_made or m < dates[just_made]]
        for is_newest, mtime, f in sorted(dated, reverse=True):
            archive = _read_archive(f)
            if archive is None:
                logger.warning("[backup] %s: %s kept, it cannot be read", why, f.name)
                continue
            goes = expired(f, mtime, archive) and not is_newest
            # Looked for again each time: the other process (web / worker) may have deleted some.
            short_of = [
                kind for kind in archive.kinds & never_go.keys()
                if sum(one.exists() for one in staying[kind]) < never_go[kind]
            ]
            for kind in short_of:
                staying[kind].append(f)
            if short_of or not goes:
                continue
            try:
                f.unlink(missing_ok=True)
            except OSError as e:
                logger.warning("[backup] %s: %s could not be removed: %r", why, f.name, e)
                continue
            removed += 1
            logger.info("[backup] %s: removed %s", why, f.name)
    return removed


def apply_retention(
    retention_days: int,
    backup_dir: Path,
    just_made: Path | None = None,
    never_go: Mapping[_Kind, int] = _NEVER_GO,
) -> int:
    """Delete backups older than retention_days, but for those that never go.
    Returns the number removed."""
    if retention_days <= 0:
        return 0
    # Plain timestamps: an absurd number of days cannot overflow a date.
    cutoff = time.time() - retention_days * 86400
    return _delete_backups(
        backup_dir, lambda _, mtime, __: mtime < cutoff, just_made=just_made, never_go=never_go,
    )


def apply_retention_by_count(
    max_count: int,
    backup_dir: Path,
    just_made: Path | None = None,
    never_go: Mapping[_Kind, int] = _NEVER_GO,
) -> int:
    """Keep the N most recent complete backups that hold the database and the N most recent
    that do not, and delete what is older than them, but for those that never go.
    Returns the number removed."""
    if max_count <= 0:
        return 0
    complete: Counter[bool] = Counter()  # by whether they hold the database

    def older_than_the_kept(_: Path, __: float, archive: _Archive) -> bool:
        holds_it = archive.has_database
        # Incomplete and without the database, it goes with either kind: it would stay for
        # good on an installation that only makes the other one.
        kinds = [holds_it] if holds_it or archive.complete else [True, False]
        if any(complete[kind] >= max_count for kind in kinds):
            return True
        complete[holds_it] += archive.complete
        return False

    return _delete_backups(backup_dir, older_than_the_kept, just_made=just_made, never_go=never_go)


def delete_incomplete_backups(names: Collection[str], backup_dir: Path) -> int:
    """Delete the incomplete backups so named, but never the last one that holds the
    database. Returns the number removed."""
    return _delete_backups(
        backup_dir, lambda f, _, archive: f.name in names and not archive.complete, why="Earlier tries",
    )


def apply_retention_for_setting(
    retention: int,
    backup_dir: Path,
    just_made: Path | None = None,
    *,
    keep_last_complete: bool = False,
) -> int:
    """Apply the ``backup.retention_days`` policy. A negative value means "keep
    the N most recent complete ones of each kind" (count-based); a positive value
    means "delete older than N days". ``keep_last_complete``: the box of the screen."""
    never_go = {**_NEVER_GO, **_LAST_COMPLETE} if keep_last_complete else _NEVER_GO
    if retention < 0:
        return apply_retention_by_count(abs(retention), backup_dir, just_made, never_go)
    return apply_retention(retention, backup_dir, just_made, never_go)


async def apply_configured_retention(db: AsyncSession, just_made: Path | None = None) -> int:
    """Apply the configured policy to the backup directory, off the event loop
    (globbing and deleting archives can stall on a slow NAS). Every caller
    (manual backup, "apply now", scheduled backup) goes through here so the
    paths can't diverge. Returns the number of backups removed."""
    retention = await get_retention_days(db)
    keep_last_complete = await keeps_last_complete(db)
    backup_dir = await resolve_backup_dir(db)
    return await asyncio.to_thread(
        apply_retention_for_setting, retention, backup_dir, just_made, keep_last_complete=keep_last_complete,
    )
