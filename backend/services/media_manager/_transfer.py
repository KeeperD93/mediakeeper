"""Move a file or a folder: renamed when the volume allows it, copied otherwise.

A copy is made aside, checked, then put in place at once; the source goes last.
Whatever fails before that leaves the source and the file to replace as they were.
"""
import asyncio
import contextlib
import errno
import logging
import os
import shutil
import stat
from pathlib import Path

from ._io import _REBUILT_BY_THE_SYSTEM, _is_link, _name_taken, _sync_remove_emptied
from ._scratch import scratch_beside

logger = logging.getLogger("mediakeeper.media_manager")

# A file: its size and date. A link: what it leads to. A folder: the state of all it holds.
type _State = tuple[int, int] | str | dict[str, _State]


class MoveStopped(OSError):
    """A move that stopped by itself, with the error code to answer."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


async def _fast_move(src: str, target: str, *, replace: bool = False) -> None:
    """Async move — non-blocking for uvicorn."""
    await asyncio.to_thread(_sync_move, Path(src), Path(target), replace=replace)


def _sync_move(src: Path, target: Path, *, replace: bool) -> None:
    if _aimed_from(src, target.parent) is None:
        try:
            _put_in_place(src, target, replace=replace)
            return
        except OSError as exc:
            # Tried rather than guessed: two mounts of one volume share a device
            # number, and the rename is refused all the same.
            if exc.errno != errno.EXDEV:
                raise
        logger.info("[MOVE] Between two volumes, copying: %r → %r", src, target)
    _move_by_copy(src, target, replace=replace)


def _aimed_from(src: Path, folder: Path) -> str | None:
    """What a relative link must say to lead to the same place from ``folder``;
    ``None`` when nothing has to change."""
    if not _is_link(src) or src.parent == folder or os.path.isabs(os.readlink(src)):
        return None
    return os.path.relpath(os.path.realpath(src), folder)


def _put_in_place(src: Path, target: Path, *, replace: bool) -> None:
    """Rename at once: ``target`` is the old one or the new one, never half of either."""
    # A link holds nothing: the file it replaced would be nowhere.
    if replace and _is_link(src) and _name_taken(target) and not _is_link(target):
        raise MoveStopped("link_over_file")
    if not replace and _name_taken(target):
        raise MoveStopped("destination_exists")
    os.replace(src, target)


def _move_by_copy(src: Path, target: Path, *, replace: bool) -> None:
    if not _is_link(src) and any(folder.samefile(src) for folder in target.parents):
        raise OSError(errno.EINVAL, "A folder cannot move into itself")
    before = _state(src)
    with scratch_beside(target) as scratch:
        copy = scratch / "content"
        if aim := _aimed_from(src, target.parent):
            os.symlink(aim, copy)
        else:
            _copy(src, copy)
        if _state(src) != before:
            logger.warning("[MOVE] Changed while it was copied: %r", src)
            raise MoveStopped("copy_mismatch")
        _put_in_place(copy, target, replace=replace)
    # The new name reaches the disk before the source leaves it. Not every
    # system can flush a folder.
    with contextlib.suppress(OSError):
        folder = os.open(target.parent, os.O_RDONLY)
        try:
            os.fsync(folder)
        finally:
            os.close(folder)
    try:
        _remove_copied(src, before)
    except OSError as exc:
        logger.warning("[MOVE] In place, but the source stays: %r", src, exc_info=True)
        raise MoveStopped("source_kept") from exc


def _state(path: Path) -> _State:
    """What a file, a link or a folder is made of: two equal states, nothing changed."""
    if _is_link(path):
        return os.readlink(path)
    found = path.lstat()
    if stat.S_ISDIR(found.st_mode):
        return {p.name: _state(p) for p in path.iterdir() if p.name not in _REBUILT_BY_THE_SYSTEM}
    return found.st_size, found.st_mtime_ns


def _copy(src: Path, copy: Path) -> None:
    """Copy a file, a link as a link, or all a folder holds; stop at the first failure."""
    if _is_link(src):
        os.symlink(os.readlink(src), copy)
        return
    if src.is_dir():
        copy.mkdir()
        for inside in src.iterdir():
            _copy(inside, copy / inside.name)
    else:
        shutil.copyfile(src, copy)
        # A full disk may only say so here, and the source goes on the strength of it.
        with copy.open("rb+") as copied:
            os.fsync(copied.fileno())
        if copy.stat().st_size != src.stat().st_size:
            logger.warning("[MOVE] Copy of another size than its source: %r", src)
            raise MoveStopped("copy_mismatch")
    try:
        shutil.copystat(src, copy)
    except OSError as exc:
        # Some network shares keep neither dates nor rights: the content is what matters.
        logger.warning("[MOVE] Date and rights not copied for %r: %r", src, exc)


def _remove_copied(path: Path, copied: _State) -> None:
    """Remove what was copied and nothing else: what changed or landed since stays."""
    if isinstance(copied, dict):
        for name, state in copied.items():
            _remove_copied(path / name, state)
        gone = _sync_remove_emptied(path)
    elif gone := _state(path) == copied:
        path.unlink()
    if not gone:
        raise MoveStopped("source_kept")
