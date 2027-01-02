"""Do a line of a gesture on the disk, and say how it ended."""
import errno
import logging
from collections.abc import Sequence
from pathlib import Path

from constants.file_gestures import (
    ARRIVED,
    DELETE_FAILED,
    DESTINATION_EXISTS,
    DONE,
    FILE_REPLACED,
    LEFT_IN_TRASH,
    MOVE_FAILED,
    NOT_EMPTIED,
    PLACE_AWAY,
    SAME,
    SOURCE_NOT_FOUND,
    TARGET_CHANGED,
    TWICE,
)
from services.media_manager._io import MoveStopped, _sync_delete, _sync_remove_emptied
from services.media_manager._room import refuse_unless_room
from services.media_manager._transfer import _sync_move

from ._line import Carried, Line, is_as_agreed, is_there, mark_of
from ._order import Part
from ._places import number_of
from ._trash import give_way, is_place_empty, put_in, room_of, take_out

logger = logging.getLogger("mediakeeper.file_gestures")

# The file is in its place, and its original could not go: what went with it is where it should be.
_IN_PLACE = ARRIVED - {DONE, TWICE}


def do(part: Part, line: Line) -> str:
    """Move the files of a line, or delete them; how it ended. Nothing else works on them meanwhile."""
    if ended := _do_without_moving(part, line):
        return ended
    main = line.files[0]
    try:
        _carry(part, line)
    except MoveStopped as stopped:
        logger.warning("[FILES] Stopped (%s): %r", stopped.code, str(main.before))
        if stopped.code not in _IN_PLACE:
            return LEFT_IN_TRASH if is_place_empty(line) else stopped.code
        _note(line)
        return stopped.code
    except OSError as exc:
        logger.exception("[FILES] Not moved: %r → %r", str(main.before), str(main.after))
        refused = MOVE_FAILED if exc.errno != errno.EEXIST else DESTINATION_EXISTS
        return LEFT_IN_TRASH if is_place_empty(line) else refused
    if part in {Part.WHOLE, Part.BACK}:
        _note(line)
        remove_empty(line.leaves)
        return give_way(line)
    return DONE


def _do_without_moving(part: Part, line: Line) -> str | None:
    """How a line ended that only deletes, puts in the trash or takes out of it, or that can no longer be done."""
    main = line.files[0]
    if line.is_husk:
        remove_empty(line.leaves)
        # Nothing of it is to be taken back.
        return NOT_EMPTIED if is_there(main.before) else SAME
    if line.returns:
        return take_out(line)
    if line.is_back:
        return give_way(line)
    if part in {Part.WHOLE, Part.ASIDE} and (refusal := _what_changed(line)):
        return refusal
    if main.after is None:
        return put_in(line, main.trashed) if main.trashed else _delete(line)
    return None


def _what_changed(line: Line) -> str | None:
    """Whether the files are still those the plan was made for: it may have waited for hours behind the other lines."""
    main = line.files[0]
    if line.place and number_of(line.place[0]) != line.place[1]:
        # Unplugged since: its folder is empty, and would be filled.
        return PLACE_AWAY
    if not is_there(main.before):
        return SOURCE_NOT_FOUND
    if main.was and not main.was.fits(mark_of(main.before)):
        return FILE_REPLACED
    changed = next((old.before.name for old in line.replaced if not is_as_agreed(old)), None)
    line.blocker = changed or line.blocker
    return TARGET_CHANGED if changed else None


def _carry(part: Part, line: Line) -> None:
    """Move what goes with a video first, and the video last: as long as it has not moved, all of it comes back."""
    pairs = [_from_to(part, one) for one in (*line.files[1:], line.files[0])]
    if line.replaced and part in {Part.WHOLE, Part.BACK}:
        _take_place(part, line)
        return
    goes_back = part is Part.HOME or line.of_rank is not None
    if not goes_back:
        # Before its folder is made: refused, it would leave it empty.
        refuse_unless_room([src for src, _ in pairs], pairs[-1][1].parent)
    moved: list[tuple[Path, Path]] = []
    try:
        if part in {Part.WHOLE, Part.BACK}:
            for folder in dict.fromkeys(target.parent for _, target in reversed(pairs)):
                folder.mkdir(parents=True, exist_ok=True)
        for src, target in pairs:
            _sync_move(src, target, replace=False, goes_back=goes_back)
            moved.append((src, target))
    except BaseException as exc:
        if not (isinstance(exc, MoveStopped) and exc.code in _IN_PLACE and len(moved) == len(pairs) - 1):
            # There without its video: nobody would look for it, were it not named.
            line.blocker = ", ".join(_bring_back(moved)) or line.blocker
            if part in {Part.WHOLE, Part.BACK}:
                remove_empty(line.made)
        raise


def _from_to(part: Part, one: Carried) -> tuple[Path, Path]:
    aside, after = one.via or one.before, one.after or one.before
    return {
        Part.WHOLE: (one.before, after), Part.ASIDE: (one.before, aside),
        Part.BACK: (aside, after), Part.HOME: (aside, one.before),
    }[part]


def _take_place(part: Part, line: Line) -> None:
    """Take the place of the files that were agreed to, the video first.

    The old one only goes as the new one comes, and the rest of what went with it stays."""
    main, *companions = line.files
    src, place = _from_to(part, main)
    # The old one may have gone since, and its folder with it.
    place.parent.mkdir(parents=True, exist_ok=True)
    _move_on(line, src, place)
    for one in companions:
        src, place = _from_to(part, one)
        try:
            _move_on(line, src, place)
        except OSError as exc:
            logger.warning("[FILES] Left behind its video: %r", str(src), exc_info=True)
            if isinstance(exc, MoveStopped) and exc.code in _IN_PLACE:
                # It took its place, and is at both.
                line.left.append(src.name)
            else:
                line.leave(one, src)


def _move_on(line: Line, src: Path, place: Path) -> None:
    old = line.agreed_at(place)
    _sync_move(src, place, replace=old is not None, room=room_of(old))


def _bring_back(moved: Sequence[tuple[Path, Path]]) -> list[str]:
    """Put back what had moved, and give the names of those that could not be."""
    left = []
    for src, target in reversed(moved):
        try:
            _sync_move(target, src, replace=False, goes_back=True)
        except OSError:
            logger.exception("[FILES] Could not be put back: %r", str(target))
            left.append(target.name)
    return left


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
