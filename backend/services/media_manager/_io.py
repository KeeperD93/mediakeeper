"""Filesystem operations — portable delete, rename at once."""
import asyncio
import errno
import logging
import os
import shutil
import stat
from collections.abc import Callable
from pathlib import Path

logger = logging.getLogger("mediakeeper.media_manager")

# What a NAS or a desktop writes in every folder and writes again on its own:
# never worth keeping an emptied folder for.
_REBUILT_BY_THE_SYSTEM = frozenset({"@eaDir", ".DS_Store", "Thumbs.db", "desktop.ini"})


class MoveStopped(OSError):
    """A move that stopped by itself, with the error code to answer."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


# The answers of a system that cannot flush a folder; Windows does not even open one.
_NO_FOLDER_FLUSH = frozenset(
    {errno.EINVAL, errno.ENOSYS, errno.ENOTSUP, errno.EOPNOTSUPP} | ({errno.EACCES} if os.name == "nt" else set())
)


def _flush_folder(folder: Path) -> None:
    """Have the names a folder holds reach the disk, on a system that can: a real failure is raised."""
    try:
        handle = os.open(folder, os.O_RDONLY)
        try:
            os.fsync(handle)
        finally:
            os.close(handle)
    except OSError as exc:
        if exc.errno not in _NO_FOLDER_FLUSH:
            raise


def _name_taken(path: Path) -> bool:
    """Whether something carries this name, a link leading nowhere included."""
    return os.path.lexists(path)


def _is_link(path: Path) -> bool:
    """Whether a path is only a way to another place (a Windows junction included)."""
    return path.is_symlink() or path.is_junction()


def _put_in_place(src: Path, target: Path, *, replace: bool) -> None:
    """Rename at once: ``target`` is the old one or the new one, never half of either."""
    if replace:
        # A link holds nothing: the file it replaced would be nowhere.
        if _is_link(src) and _name_taken(target) and not _is_link(target):
            raise MoveStopped("link_over_file")
        os.replace(src, target)
        return
    if _name_taken(target):
        raise MoveStopped("destination_exists")
    # Landed since that look, a file would be replaced by another one; a folder
    # takes at most the place of an empty one.
    if (src.is_dir() and not _is_link(src)) or not _take_free_name(src, target):
        os.replace(src, target)


def _take_free_name(src: Path, target: Path) -> bool:
    """Rename a file or a link in the one way that refuses a taken name; ``False`` where there is none."""
    try:
        if _is_link(src):
            os.symlink(os.readlink(src), target)
        else:
            os.link(src, target)
    except FileExistsError as exc:
        raise MoveStopped("destination_exists") from exc
    except OSError:  # a volume without hard links, or a file of another account
        return False
    try:
        os.unlink(src)
    except OSError:
        os.unlink(target)
        raise
    return True


def _delete_read_only(path: Path, delete: Callable[[], object]) -> None:
    """Try again what Windows refuses for a read-only file, its rights given back if it still refuses."""
    rights = stat.S_IMODE(path.lstat().st_mode)
    logger.warning("[DELETE] Refused, trying again as writable: %r", path)
    os.chmod(path, rights | stat.S_IWRITE)
    try:
        delete()
    except Exception:
        os.chmod(path, rights)
        raise


def _sync_delete(path: Path) -> None:
    """Portable deletion with read-only permission handling.

    Works on Linux, macOS and Windows. A link goes alone, what it leads to stays.
    """
    def _onexc(func, fpath, exc):
        # Only what deletes is tried again: on Linux a refusal comes back for the
        # folder around, whose listing would succeed and leave it with other rights.
        # Never through a link: the rights changed would be those of the original.
        if func not in (os.unlink, os.rmdir) or _is_link(Path(fpath)):
            raise exc
        try:
            _delete_read_only(Path(fpath), lambda: func(fpath))
        except Exception as e:
            raise OSError(f"Unable to delete {fpath}") from e

    if _is_link(path):
        path.unlink()
    elif path.is_dir():
        logger.debug("[DELETE] rmtree : %r", path)
        shutil.rmtree(str(path), onexc=_onexc)
    else:
        logger.debug("[DELETE] unlink : %r", path)
        try:
            path.unlink()
        except PermissionError:
            _delete_read_only(path, path.unlink)


async def _force_delete(path: Path) -> None:
    """Async deletion — non-blocking for uvicorn."""
    await asyncio.to_thread(_sync_delete, path)


def _sync_remove_emptied(folder: Path) -> bool:
    """Remove a folder everything left; ``False`` when it holds something after all."""
    if any(p.name not in _REBUILT_BY_THE_SYSTEM for p in folder.iterdir()):
        return False
    for name in _REBUILT_BY_THE_SYSTEM:
        leftover = folder / name
        if _name_taken(leftover):
            _sync_delete(leftover)
    try:
        # Never ``rmtree``: ``rmdir`` refuses when something landed there since.
        folder.rmdir()
    except OSError as exc:
        if exc.errno != errno.ENOTEMPTY:
            raise
        return False
    return True


async def _remove_emptied(folder: Path) -> bool:
    """Async removal of an emptied folder — non-blocking for uvicorn."""
    return await asyncio.to_thread(_sync_remove_emptied, folder)
