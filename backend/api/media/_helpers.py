"""Shared helpers for the media router (navigation roots + validation)."""
import asyncio
import os
import stat
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from services.media_manager import MEDIA_FOLDERS, _entry_within_media_roots
from services.path_config import (
    get_existing_media_path_roots,
    is_path_within_backup_dir,
    validate_path_in_roots,
)

# Some network shares round the dates they keep.
_SAME_DATE_SECONDS = 2


class FileState(BaseModel):
    """A file as ``file_state`` gave it, to tell it from one that took its place since."""
    model_config = ConfigDict(extra="forbid")
    size: int = Field(..., ge=0)
    mtime: float


async def _stat(path: str) -> os.stat_result | None:
    """What is at ``path`` itself: a link is moved and renamed alone, whatever becomes of its original."""
    entry = _entry_within_media_roots(path)
    try:
        return await asyncio.to_thread(entry.lstat) if entry else None
    except OSError:
        return None


async def file_state(path: str) -> dict | None:
    """What an undo will know the file at ``path`` by. A folder has nothing of the kind."""
    found = await _stat(path)
    if found is None or stat.S_ISDIR(found.st_mode):
        return None
    return {"size": found.st_size, "mtime": found.st_mtime}


async def is_replaced(path: str, expected: FileState | None) -> bool:
    """Whether another file is now at ``path``. One that is missing is not replaced:
    the operation itself says that better."""
    found = await _stat(path) if expected else None
    return found is not None and (
        found.st_size != expected.size
        or abs(found.st_mtime - expected.mtime) > _SAME_DATE_SECONDS
    )


def _get_browse_roots() -> list[dict]:
    roots: dict[str, dict] = {}
    # Media-only roots: the backup zone must never be browsable through the
    # media manager, even when it lives inside a media root.
    configured_roots = get_existing_media_path_roots()

    def _add_root(path: Path | None):
        if path is None:
            return
        try:
            resolved = path.resolve()
        except (ValueError, OSError, RuntimeError):
            return
        if not resolved.exists() or not resolved.is_dir():
            return
        if is_path_within_backup_dir(resolved):
            return
        _, error = validate_path_in_roots(
            resolved,
            must_be_dir=True,
            roots=configured_roots,
            label="Browse root",
        )
        if error:
            return
        key = str(resolved)
        roots[key] = {
            "name": resolved.name or key,
            "path": key,
        }

    for root in configured_roots:
        _add_root(root)
    for base in MEDIA_FOLDERS.values():
        _add_root(Path(base) if base else None)

    return sorted(roots.values(), key=lambda item: item["path"].lower())


def _confine_browse_path(target: str | Path) -> str | None:
    """Return the real path of *target* when it is confined to an allowed media
    browse root and outside the backup zone, else ``None``.

    Containment is ``os.path.realpath`` + a ``startswith(root + os.sep)`` string
    check; nothing reads the filesystem with the user path after the guard (the
    check is the last operation), so no path-injection sink survives.
    """
    try:
        resolved = os.path.realpath(target)
    except (ValueError, OSError, RuntimeError):
        return None

    # The backup zone is off-limits even when it sits inside a media root.
    if is_path_within_backup_dir(resolved):
        return None

    for root in _get_browse_roots():
        try:
            root_real = os.path.realpath(root["path"])
        except (ValueError, OSError, RuntimeError):
            continue
        if resolved == root_real or resolved.startswith(root_real + os.sep):
            return resolved
    return None


def _is_allowed_browse_path(target: Path) -> bool:
    return _confine_browse_path(target) is not None
