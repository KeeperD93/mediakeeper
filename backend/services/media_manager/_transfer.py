"""Move a file or a folder: renamed when the volume allows it, copied otherwise.

A copy is made aside, checked, then put in place at once; the source goes last.
Whatever fails before that leaves the source and the file to replace as they were;
should the source itself go away, its copy is kept.
"""
import asyncio
import contextlib
import errno
import logging
import os
import shutil
from collections.abc import Callable
from pathlib import Path

from ._copies import State, is_unchanged, is_whole, state_of
from ._io import (
    MoveStopped,
    _flush_folder,
    _is_link,
    _name_taken,
    _put_in_place,
    _sync_remove_emptied,
)
from ._room import room_for
from ._scratch import scratch_beside

logger = logging.getLogger("mediakeeper.media_manager")

type _Room = Callable[[], contextlib.AbstractContextManager[None]]


async def _fast_move(src: str, target: str, *, replace: bool = False, with_neighbours: bool = False) -> None:
    """Async move — non-blocking for uvicorn.

    ``with_neighbours``: all the folder moves the same way, a relative link
    keeps its text to go on leading to the file beside it.
    """
    await asyncio.to_thread(
        _sync_move, Path(src), Path(target), replace=replace, with_neighbours=with_neighbours,
    )


def _sync_move(
    src: Path, target: Path, *, replace: bool, with_neighbours: bool = False, room: _Room | None = None, goes_back: bool = False,
) -> None:
    """``room``: what takes the file to replace out of the way, just before its place is filled, and gives it back
    should that fail. Without it, that file is lost. ``goes_back``: it was there a moment ago, and has the room it left."""
    aim = None if with_neighbours else _aimed_from(src, target.parent)
    # What the user agreed to lose is this file, not one that would land meanwhile.
    replaced = state_of(target) if replace and _name_taken(target) else None
    # The file to replace does not leave its place to find out that the other one has to be copied first.
    is_far = replaced is not None and room is not None and src.lstat().st_dev != target.parent.stat().st_dev
    if aim is None and not is_far:
        try:
            _into_place(src, target, replaced, room)
            return
        except OSError as exc:
            # Tried rather than guessed: two mounts of one volume share a device
            # number, and the rename is refused all the same.
            if exc.errno != errno.EXDEV:
                raise
            if room and isinstance(replaced, list):
                # It left its place and came back: only its size and its own date are still those.
                replaced = replaced[:2]
    if aim is None:
        logger.info("[MOVE] Between two volumes, copying: %r → %r", src, target)
    _move_by_copy(src, target, replaced, aim, room, goes_back=goes_back)


def _into_place(src: Path, target: Path, replaced: State | None, room: _Room | None) -> None:
    if replaced is None or room is None:
        _put_in_place(src, target, replace=replaced is not None)
        return
    if _is_link(src) and not _is_link(target):
        # As when the old one is lost: a link holds nothing, and may lead to the very file it would replace.
        raise MoveStopped("link_over_file")
    with room():
        _put_in_place(src, target, replace=False)


def _aimed_from(src: Path, folder: Path) -> str | None:
    """What a relative link must say to lead to the same place from ``folder``;
    ``None`` when nothing has to change."""
    if not _is_link(src) or src.parent == folder or os.path.isabs(os.readlink(src)):
        return None
    return os.path.relpath(os.path.realpath(src), folder)


def _move_by_copy(
    src: Path, target: Path, replaced: State | None, aim: str | None, room: _Room | None = None, *, goes_back: bool = False,
) -> None:
    if not _is_link(src) and any(folder.samefile(src) for folder in target.parents):
        raise OSError(errno.EINVAL, "A folder cannot move into itself")
    before = state_of(src)
    with scratch_beside(target, src, before) as copy:
        if aim is not None:
            os.symlink(aim, copy)
        else:
            with room_for(copy, before, goes_back=goes_back):
                _copy(src, copy, copy.with_name("half"))
            # What the source loses is what this copy holds: never on trust.
            if not is_whole(copy, before):
                logger.warning("[MOVE] The copy is not the same as its source: %r", src)
                raise MoveStopped("copy_mismatch")
        if not is_unchanged(src, before):
            logger.warning("[MOVE] Changed while it was copied: %r", src)
            raise MoveStopped("copy_mismatch")
        if replaced is not None and not is_unchanged(target, replaced):
            logger.warning("[MOVE] The file to replace changed meanwhile: %r", target)
            raise MoveStopped("target_changed")
        _into_place(copy, target, replaced, room)
        try:
            # The new name reaches the disk before the source leaves it.
            _flush_folder(target.parent)
            _remove_copied(src, before)
        except OSError as exc:
            logger.warning("[MOVE] In place, but the source stays: %r", src, exc_info=True)
            raise MoveStopped("source_kept") from exc


def _copy(src: Path, copy: Path, half: Path) -> None:
    """Copy a file, a link as a link, or all a folder holds; stop at the first failure.

    A file is written as ``half`` and takes its name once whole: whatever stops
    the copy, what has a name in it can be kept.
    """
    if _is_link(src):
        os.symlink(os.readlink(src), copy)
        return
    if src.is_dir():
        copy.mkdir()
        for inside in src.iterdir():
            _copy(inside, copy / inside.name, half)
        _flush_folder(copy)
        _copy_dates_and_rights(src, copy)
        return
    sizes = {src.stat().st_size}
    shutil.copyfile(src, half)
    with contextlib.suppress(OSError):  # gone meanwhile: read to its end all the same
        sizes.add(src.stat().st_size)
    # A full disk may only say so here, and the source goes on the strength of it.
    with half.open("rb+") as copied:
        os.fsync(copied.fileno())
    if half.stat().st_size not in sizes:
        logger.warning("[MOVE] Copy of another size than its source: %r", src)
        raise MoveStopped("copy_mismatch")
    _copy_dates_and_rights(src, half)
    os.replace(half, copy)


def _copy_dates_and_rights(src: Path, copy: Path) -> None:
    try:
        shutil.copystat(src, copy)
    except OSError as exc:
        # Some network shares keep neither: the content is what matters.
        logger.warning("[MOVE] Date and rights not copied for %r: %r", src, exc)


def _remove_copied(path: Path, copied: State) -> None:
    """Remove what was copied and nothing else: what changed or landed since stays."""
    if isinstance(copied, dict):
        for name, state in copied.items():
            _remove_copied(path / name, state)
        gone = _sync_remove_emptied(path)
    elif gone := is_unchanged(path, copied):
        path.unlink()
    if not gone:
        raise MoveStopped("source_kept")
