"""Move, delete and create folders."""
import asyncio
import logging
from collections.abc import Callable
from pathlib import Path

from services.path_config import is_in_trash

from ._claims import claim, in_use, is_claimed
from ._io import MoveStopped, _force_delete, _is_link, _name_taken, _sync_delete
from ._paths import (
    _ensure_within_media_roots,
    _entry_within_media_roots,
    _must_stay,
    _validate_name,
)
from ._scratch import out_of_sight
from ._transfer import _fast_move

logger = logging.getLogger("mediakeeper.media_manager")


type _Asked = Callable[[Path], str | None]


def _sync_delete_unless(target: Path, refuses: _Asked, put_away: _Asked | None = None) -> str | None:
    with out_of_sight(target) as aside:
        refusal = refuses(aside.hidden)
        if refusal is None:
            refusal = put_away(aside.hidden) if put_away else _sync_delete(aside.hidden)
            aside.deleted = refusal is None
        return refusal


async def _delete_unless(target: Path, refuses: _Asked, put_away: _Asked | None) -> str | None:
    """In one thread from end to end: a request given up half way leaves nothing out of sight."""
    return await asyncio.to_thread(_sync_delete_unless, target, refuses, put_away)


async def delete_file(path: str, refuses: _Asked | None = None, put_away: _Asked | None = None) -> dict:
    """Delete a file, a folder with all it holds, or a link and nothing else.

    ``refuses``: asked last, once the file is out of sight under the path it is given. The code it
    answers gives the file its name back. ``put_away``: what then takes the file instead of deleting it, given
    the same path; its code gives the name back too."""
    target = _entry_within_media_roots(path)
    if target is None or _must_stay(target):
        return {"error": "path_not_allowed"}

    if not _name_taken(target):
        return {"error": "not_found"}
    if in_use(target):
        return {"error": "item_busy"}

    try:
        with claim(target):
            if refuses is None:
                await _force_delete(target)
            elif refusal := await _delete_unless(target, refuses, put_away):
                return {"error": refusal}
        return {"success": True}
    except Exception:
        logger.exception("[DELETE] failed")
        return {"error": "delete_failed"}


async def create_folders_batch(folders: list) -> dict:
    """Create the folders described in ``folders``.

    Always returns a ``dict`` for a uniform service contract: ``{"results":
    [...]}`` on the nominal path (each item carries its own ``success`` or
    soft ``error`` code), ``{"error": "create_folders_failed", "results":
    []}`` only if an unexpected exception escapes the per-item loop.
    """
    try:
        results = []
        for f in folders:
            parent_path = f["parent_path"]
            folder_name = f["folder_name"]

            parent = _ensure_within_media_roots(parent_path)
            if parent is None or is_in_trash(parent / folder_name):
                results.append({"parent_path": parent_path, "folder_name": folder_name, "error": "path_not_allowed"})
                continue

            name_err = _validate_name(folder_name)
            if name_err:
                results.append({"parent_path": parent_path, "folder_name": folder_name, "error": name_err})
                continue

            target_candidate = parent / folder_name
            target = target_candidate.resolve(strict=False)
            try:
                target.relative_to(parent)
            except ValueError:
                results.append({"parent_path": parent_path, "folder_name": folder_name, "error": "path_not_allowed"})
                continue

            if in_use(target):
                results.append({"parent_path": parent_path, "folder_name": folder_name, "error": "item_busy"})
                continue

            already = target.exists()
            try:
                target.mkdir(parents=True, exist_ok=True)
                results.append({
                    "parent_path": parent_path,
                    "folder_name": folder_name,
                    "success":     True,
                    "path":        str(target),
                    "already_existed": already,
                })
            except Exception:
                logger.exception("[CREATE_FOLDER] failed for %s/%s", parent_path, folder_name)
                results.append({
                    "parent_path": parent_path,
                    "folder_name": folder_name,
                    "error": "create_folder_failed",
                })

        return {"results": results}
    except Exception:
        logger.exception("[CREATE_FOLDERS] batch failed")
        return {"error": "create_folders_failed", "results": []}


async def move_file(src_path: str, dest_folder: str) -> dict:
    """Move a file or a folder, never over something already there."""
    return await _move(src_path, dest_folder, overwrite=False)


async def move_file_overwrite(src_path: str, dest_folder: str) -> dict:
    """Move a file or a folder in place of the file that carries its name."""
    return await _move(src_path, dest_folder, overwrite=True)


def _why_it_cannot_move(src: Path, dest: Path, target: Path, overwrite: bool) -> str | None:
    """The error code that keeps ``src`` where it is, ``None`` when it may move."""
    # Compared on the disk, not by path: replacing a file with itself deletes it.
    if src.parent.samefile(dest):
        return "already_in_folder"
    name_taken = _name_taken(target)
    # The files of one selection move side by side, and two of the same name
    # must not both find the place free.
    if not overwrite and (name_taken or is_claimed(target)):
        return "destination_exists"
    # A folder holds far more than the name the user agreed to replace, down to
    # the very file being moved when that one comes from inside it.
    if target.is_dir():
        return "folder_not_replaced"
    # Nor does a folder take the place of a file: no single step does both.
    if name_taken and src.is_dir() and not _is_link(src):
        return "destination_exists"
    # A link and what it leads to: one replaced by the other, both would be gone.
    if target.exists() and src.exists() and target.samefile(src):
        return "already_in_folder"
    if in_use(src, target):
        return "item_busy"
    return None


async def _move(src_path: str, dest_folder: str, *, overwrite: bool) -> dict:
    tag = "MOVE-OW" if overwrite else "MOVE"
    logger.info("[%s] %r → %r", tag, src_path, dest_folder)
    src = _entry_within_media_roots(src_path)
    dest = _ensure_within_media_roots(dest_folder)
    if src is None or dest is None or _must_stay(src) or is_in_trash(dest):
        logger.warning("[%s] Containment rejected: src=%r dest=%r", tag, src_path, dest_folder)
        return {"error": "path_not_allowed"}

    if not _name_taken(src):
        logger.warning("[%s] Source not found: %r", tag, src_path)
        return {"error": "source_not_found"}
    if not dest.is_dir():
        logger.warning("[%s] Invalid destination: %r", tag, dest_folder)
        return {"error": "destination_not_a_directory"}

    try:
        # A link of that name is what gets replaced, not the file it leads to.
        target = _entry_within_media_roots(str(dest / src.name))
        if target is None:
            logger.warning("[%s] Target escape: %r in %r", tag, src.name, dest_folder)
            return {"error": "path_not_allowed"}

        # No await between this check and the claim: a second operation on the
        # same files would otherwise slip in between.
        refusal = _why_it_cannot_move(src, dest, target, overwrite)
        if refusal:
            logger.warning("[%s] Refused (%s): %r → %r", tag, refusal, src_path, target)
            return {"error": refusal}
        with claim(src, target):
            await _fast_move(str(src), str(target), replace=overwrite)
        logger.info("[%s] OK : %r → %r", tag, src_path, target)
        result = {"success": True, "src": src_path, "dest": dest_folder}
        return result | {"overwritten": True} if overwrite else result
    except MoveStopped as stopped:
        logger.warning("[%s] Stopped (%s): %r → %r", tag, stopped.code, src_path, dest_folder)
        return {"error": stopped.code}
    except Exception:
        logger.exception("[%s] failed", tag)
        return {"error": "move_overwrite_failed" if overwrite else "move_failed"}


async def check_move_conflicts(file_names: list[str], dest_folder: str) -> dict:
    """Check whether files already exist in the destination folder."""
    dest = _ensure_within_media_roots(dest_folder)
    if dest is None:
        return {"error": "path_not_allowed"}

    if not dest.is_dir():
        return {"error": "destination_not_found"}

    try:
        conflicts = []
        for name in file_names:
            name_err = _validate_name(name)
            if name_err:
                return {"error": name_err}
            target = _entry_within_media_roots(str(dest / name))
            if target is None:
                return {"error": "path_not_allowed"}
            if _name_taken(target):
                size = target.stat().st_size if target.is_file() else 0
                conflicts.append({
                    "name": name,
                    "existing_path": str(target),
                    "existing_size": size,
                })
        return {"conflicts": conflicts}
    except Exception:
        logger.exception("[CHECK_CONFLICTS] failed")
        return {"error": "check_conflicts_failed"}
