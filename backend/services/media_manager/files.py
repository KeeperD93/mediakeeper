"""List the files of a media category, and count what a folder holds."""
import asyncio
import logging
import os
import re
from pathlib import Path

from constants.duplicate_trash import TRASH_FOLDER
from constants.video_files import DISC_FOLDERS
from services.path_config import is_in_trash, is_path_within_backup_dir

from ._io import _REBUILT_BY_THE_SYSTEM, _is_link
from ._paths import (
    VIDEO_EXTENSIONS,
    _ensure_within_media_roots,
    _entry_within_media_roots,
)
from .categories import MEDIA_FOLDERS

logger = logging.getLogger("mediakeeper.media_manager.files")


def _has_listable_name(name: str) -> bool:
    """Whether a list may carry this name: neither a hidden one, nor one that is
    not valid UTF-8 on the disk, which no JSON answer can hold."""
    if name.startswith((".", "@")):
        return False
    try:
        name.encode("utf-8")
    except UnicodeEncodeError:
        logger.warning("[files] name not in UTF-8, left out of the list: %r", name)
        return False
    return True


def _describe(entry: Path) -> dict | None:
    """The entry as the list shows it, ``None`` when the list leaves it out."""
    if not _has_listable_name(entry.name):
        return None
    try:
        # Hide entries that fall into the backup zone, even when the
        # backup directory legitimately lives inside a media root: the
        # backup ZIPs must never be browsable through media-manager.
        if is_path_within_backup_dir(entry.resolve(strict=False)):
            return None
        st = entry.stat()
    except (OSError, RuntimeError) as exc:
        logger.warning("[files] entry not readable, left out of the list: %s", exc)
        return None

    if entry.is_dir():
        kind, size = "folder", 0
    elif entry.is_file() and entry.suffix.lower() in VIDEO_EXTENSIONS and not is_in_disc(entry):
        kind, size = "file", st.st_size
    else:
        return None
    return {
        "name":       entry.name,
        "path":       str(entry),
        "type":       kind,
        "size":       size,
        "mtime":      st.st_mtime,
    }


def is_in_disc(entry: Path) -> bool:
    """Whether a file is a part of a disc kept as a folder."""
    return any(part.upper() in DISC_FOLDERS for part in entry.parent.parts)


def by_name(entry: Path) -> list[str | int]:
    """Sorts entries the way people count: "Season 2" before "Season 10"."""
    return [int(part) if part.isdecimal() else part.lower() for part in re.split(r"(\d+)", entry.name)]


def _scan_dir(target: Path) -> dict:
    """Synchronous directory scan, offloaded via ``asyncio.to_thread``:
    ``iterdir`` + per-entry ``stat``/``resolve`` block the event loop on large
    NAS directories.

    ``hidden`` counts what the list leaves out: without it, a folder of
    subtitles or disc images reads as an empty one. The trash of the Duplicates
    page is none of it: every media folder would say so for ever.
    """
    entries = sorted(target.iterdir(), key=by_name)
    described = [_describe(e) for e in entries if e.name not in _REBUILT_BY_THE_SYSTEM | {TRASH_FOLDER}]
    items = [item for item in described if item]
    return {"items": items, "hidden": len(described) - len(items)}


async def list_files(folder_key: str, subpath: str = "") -> dict:
    folder_base = MEDIA_FOLDERS.get(folder_key)
    if not folder_base:
        return {"error": "unknown_folder"}

    candidate = str(Path(folder_base) / subpath.strip('/')) if subpath else folder_base
    # _ensure_within_media_roots applies the os.path.realpath + prefix barrier
    # guard (CodeQL-recognised for py/path-injection) and returns the sanitised Path.
    # Downstream filesystem ops MUST consume this returned Path — reconstructing
    # Path(candidate) here would defeat the taint flow break.
    target = _ensure_within_media_roots(candidate)
    if target is None or is_in_trash(target):
        logger.warning("[files] path not allowed: %r", candidate)
        return {"error": "path_not_allowed"}
    target_str = str(target)

    if not target.exists():
        logger.warning("[files] directory not found: %r", target_str)
        return {"error": "directory_not_found"}

    if not target.is_dir():
        logger.warning("[files] not a directory: %r", target_str)
        return {"error": "not_a_directory"}

    try:
        return await asyncio.to_thread(_scan_dir, target)
    except PermissionError:
        logger.warning("[files] permission denied: %r", target_str)
        return {"error": "permission_denied"}
    except Exception:
        logger.exception("[files] list_files failed for %r", target_str)
        return {"error": "list_failed"}


def _count_files(paths: list[str]) -> dict:
    files = hidden = links = 0
    unreadable: list[object] = []
    for path in paths:
        folder = _entry_within_media_roots(path)
        if folder is None:
            unreadable.append(path)
            continue
        if _is_link(folder):
            links += 1
            continue
        for root, dirs, names in os.walk(folder, onerror=unreadable.append):
            dirs[:] = [d for d in dirs if d not in _REBUILT_BY_THE_SYSTEM and not _is_link(Path(root, d))]
            out_of_sight = is_path_within_backup_dir(root) or not all(
                _has_listable_name(part) for part in Path(root).relative_to(folder).parts
            )
            for name in names:
                if name in _REBUILT_BY_THE_SYSTEM:
                    continue
                files += 1
                if (
                    out_of_sight
                    or Path(name).suffix.lower() not in VIDEO_EXTENSIONS
                    or is_in_disc(Path(root, name))
                    or not _has_listable_name(name)
                ):
                    hidden += 1
    if unreadable:
        logger.warning("[files] contents not fully counted: %r", unreadable)
    return {"files": files, "hidden": hidden, "links": links, "complete": not unreadable}


async def count_files(paths: list[str]) -> dict:
    """What deleting these folders takes away: how many files, and how many of them
    (``hidden``) no list shows. ``links`` are deleted alone, what they lead to stays.
    ``complete`` is false when a part was not readable."""
    return await asyncio.to_thread(_count_files, paths)
