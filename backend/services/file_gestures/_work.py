"""Do a line of a gesture on the disk, and say how it ended."""
import errno
import logging
from collections.abc import Sequence
from pathlib import Path
from typing import cast

from constants.file_gestures import (
    DELETE_FAILED,
    DESTINATION_EXISTS,
    DONE,
    FILE_REPLACED,
    MOVE_FAILED,
    SOURCE_NOT_FOUND,
    TARGET_CHANGED,
)
from services.media_manager._io import MoveStopped, _sync_delete, _sync_remove_emptied
from services.media_manager._transfer import _sync_move

from ._line import Carried, Line, is_there, mark_of
from ._order import Part

logger = logging.getLogger("mediakeeper.file_gestures")

# The file is in its place, and its original could not go: what went with it is where it should be.
_IN_PLACE = frozenset({"source_kept", "source_changed"})


def do(part: Part, line: Line) -> str:
    """Move the files of a line, or delete them; how it ended. Nothing else works on them meanwhile."""
    main = line.files[0]
    if line.is_husk:
        remove_empty(line.leaves)
        return DONE
    if part in {Part.WHOLE, Part.ASIDE} and (refusal := _what_changed(main)):
        return refusal
    if main.after is None:
        return _delete(line)
    if line.replaced and not _is_as_agreed(line.replaced[0]):
        # It may have waited for hours behind the other lines.
        line.blocker = main.after.name
        return TARGET_CHANGED
    try:
        _carry(part, line)
    except MoveStopped as stopped:
        logger.warning("[FILES] Stopped (%s): %r", stopped.code, str(main.before))
        if stopped.code not in _IN_PLACE:
            return stopped.code
        _note(line)
        return stopped.code
    except OSError as exc:
        logger.exception("[FILES] Not moved: %r → %r", str(main.before), str(main.after))
        return MOVE_FAILED if exc.errno != errno.EEXIST else DESTINATION_EXISTS
    if part in {Part.WHOLE, Part.BACK}:
        _note(line)
        remove_empty(line.leaves)
    return DONE


def _what_changed(main: Carried) -> str | None:
    """Whether the file is still the one the plan was made for."""
    if not is_there(main.before):
        return SOURCE_NOT_FOUND
    return FILE_REPLACED if main.was and not main.was.fits(mark_of(main.before)) else None


def _is_as_agreed(old: Carried) -> bool:
    """Whether the file to replace is the one somebody agreed to lose, or is gone."""
    return not is_there(old.before) or old.was is not None and old.was.fits(mark_of(old.before))


def _carry(part: Part, line: Line) -> None:
    """Move what goes with a video first, and the video last: as long as it has not moved, all of it comes back."""
    pairs = [_from_to(part, one) for one in (*line.files[1:], line.files[0])]
    if part in {Part.WHOLE, Part.BACK}:
        pairs[-1][1].parent.mkdir(parents=True, exist_ok=True)
    if line.replaced and part is Part.WHOLE:
        _take_place(line)
        return
    moved: list[tuple[Path, Path]] = []
    try:
        for src, target in pairs:
            _sync_move(src, target, replace=False)
            moved.append((src, target))
    except BaseException as exc:
        if not (isinstance(exc, MoveStopped) and exc.code in _IN_PLACE and len(moved) == len(pairs) - 1):
            _bring_back(moved)
            if part in {Part.WHOLE, Part.BACK}:
                remove_empty(line.made)
        raise


def _from_to(part: Part, one: Carried) -> tuple[Path, Path]:
    aside, after = one.via or one.before, one.after or one.before
    return {
        Part.WHOLE: (one.before, after), Part.ASIDE: (one.before, aside),
        Part.BACK: (aside, after), Part.HOME: (aside, one.before),
    }[part]


def _take_place(line: Line) -> None:
    """Take the place of a file, then of those whose name what goes with it needs.

    Nothing of the old one goes before the new one is there, and the rest of what went with it stays."""
    main, *companions = line.files
    _sync_move(main.before, cast(Path, main.after), replace=True)
    agreed = {old.before for old in line.replaced[1:] if _is_as_agreed(old)}
    for one in companions:
        place = cast(Path, one.after)
        try:
            _sync_move(one.before, place, replace=place in agreed)
        except OSError:
            logger.warning("[FILES] Left behind its video: %r", str(one.before), exc_info=True)
            line.files.remove(one)
            line.left.append(one.before.name)


def _bring_back(moved: Sequence[tuple[Path, Path]]) -> None:
    for src, target in reversed(moved):
        try:
            _sync_move(target, src, replace=False)
        except OSError:
            logger.exception("[FILES] Could not be put back: %r", str(target))


def _note(line: Line) -> None:
    """What each file is once it is there: a share may not keep its date, and it is what an undo will know it by."""
    for one in line.files:
        if one.after:
            one.now = mark_of(one.after)


def _delete(line: Line) -> str:
    """The video first: should it stay, so does what goes with it."""
    for one in line.files:
        try:
            _sync_delete(one.before)
        except FileNotFoundError:
            continue
        except OSError:
            logger.exception("[FILES] Not deleted: %r", str(one.before))
            return DELETE_FAILED
    return DONE


def remove_empty(folders: Sequence[Path]) -> None:
    """Remove the folders a gesture made, as long as nothing else was put in them."""
    for folder in reversed(folders):
        try:
            if not _sync_remove_emptied(folder):
                return
        except OSError:
            return


__all__ = ["do", "remove_empty"]
