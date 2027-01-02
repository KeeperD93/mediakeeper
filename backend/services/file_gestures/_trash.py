"""What a gesture puts in the trash of the disk instead of losing it, and what it takes out of it."""
import contextlib
import logging
import os
from collections.abc import Callable, Iterator, Sequence
from functools import partial
from pathlib import Path

from constants.duplicate_errors import ALREADY_DONE
from constants.file_gestures import (
    DESTINATION_EXISTS,
    DONE,
    MOVE_FAILED,
    NOT_DONE,
    NOT_IN_TRASH,
    NOT_KNOWN,
    OLD_BACK_ALONE,
    OLD_NOT_BACK,
    SOURCE_NOT_FOUND,
    VOLUME_AWAY,
)
from services.duplicate_trash import (
    content_of,
    give_back,
    put_asked,
    where_is,
)
from services.media_manager._io import (
    _REBUILT_BY_THE_SYSTEM,
    MoveStopped,
    _is_link,
    _sync_remove_emptied,
)

from ._beside import told_name
from ._line import Carried, Line, is_disk_there, is_there, mark_of
from ._order import same_name

logger = logging.getLogger("mediakeeper.file_gestures")

type Room = Callable[[], contextlib.AbstractContextManager[None]]


def put_in(line: Line, entry_id: str) -> str:
    """The file or the folder of a line, with all that goes with it. Refused, it stays: it is never deleted instead."""
    main, *beside = line.files
    refusal = put_asked(main.before, [one.before for one in beside], entry_id)
    if refusal is None:
        note_left(line)
    return refusal or DONE


def note_left(line: Line) -> None:
    """Tell which of the files that go with a video are still where it was."""
    left = [one for one in line.files[1:] if is_there(one.before)]
    line.left += [told_name(one.before) for one in left]
    line.files = [one for one in line.files if one not in left]


def take_out(line: Line) -> str:
    """Back to its place, and nowhere else: under another name, nobody would look for it."""
    [one] = line.files
    if one.after is None or one.trashed is None:
        return NOT_KNOWN
    if is_there(one.after) and not _gave_way(one.after):
        line.blocker = one.after.name
        return DESTINATION_EXISTS
    ended = _take_out(one.after, one.trashed, line.around)
    if ended == DONE and (entry := where_is(one.after, one.trashed)):
        # The video came first: what went with it and could not follow is still to be taken out, from the other page.
        line.left += [path.name for path in content_of(entry)]
    return ended


def is_empty_folder(there: Path) -> bool:
    """One that another program made again since: it holds nothing back."""
    try:
        return not _is_link(there) and there.is_dir() and all(one.name in _REBUILT_BY_THE_SYSTEM for one in there.iterdir())
    except OSError:
        return False


def _gave_way(there: Path) -> bool:
    try:
        return is_empty_folder(there) and _sync_remove_emptied(there)
    except OSError as exc:
        logger.warning("[FILES] Empty, and it stays: %r (%s)", str(there), exc)
        return False


def is_away(place: Path, around: Sequence[int]) -> bool:
    """Whether the disk of this place, and its trash with it, are away: what is not found there is not lost for that."""
    return bool(around) and not is_disk_there(place.parent, around)


def is_home(one: Carried) -> bool:
    """Whether what is at its place is this very file, and not another one that took it since. Of a folder nobody can
    tell: another program may have made one of that name again, and filled it."""
    return one.was is not None and one.was.fits(mark_of(one.before))


def is_gone(one: Carried, around: Sequence[int], roots: Sequence[Path]) -> bool:
    """Whether nothing can give this file its place back: it never went to the trash, or left it and is not home.
    ``roots``: the places of the media, read once for all the files that are asked about."""
    return one.trashed is None or not (is_home(one) or where_is(one.before, one.trashed, roots) or is_away(one.before, around))


def _take_out(place: Path, entry_id: str, around: Sequence[int]) -> str:
    entry = where_is(place, entry_id)
    if entry is None and is_away(place, around):
        return VOLUME_AWAY
    told = give_back(entry.parent, entry_id) if entry else ALREADY_DONE
    if isinstance(told, str):
        return NOT_IN_TRASH if told == ALREADY_DONE else MOVE_FAILED
    return DONE


def give_way(line: Line) -> str:
    """The file left the place it had taken: those that had it, and that of what went with it, come back there."""
    ended = [_come_back(old, old.trashed, line) for old in line.give_way if old.trashed]
    # It was no longer there to be taken back.
    is_alone = line.is_back and line.files[0].was is None
    if is_alone and all(one == OLD_NOT_BACK for one in ended):
        # Neither of them is anywhere: nothing moved.
        return SOURCE_NOT_FOUND
    return next((one for one in ended if one != DONE), OLD_BACK_ALONE if is_alone else DONE)


def _come_back(old: Carried, entry_id: str, line: Line) -> str:
    if where_is(old.before, entry_id) is None:
        if is_home(old):
            return DONE
        line.blocker = old.before.name
        return VOLUME_AWAY if is_away(old.before, old.around) else OLD_NOT_BACK
    if is_there(old.before):
        line.blocker = old.before.name
        return DESTINATION_EXISTS
    return _take_out(old.before, entry_id, old.around)


def judge_return(line: Line) -> str:
    """After a brutal stop. One that was half way is seen through."""
    [one] = line.files
    if one.after is None or one.trashed is None:
        return NOT_KNOWN
    entry = where_is(one.after, one.trashed)
    if entry is None:
        return DONE if is_there(one.after) else NOT_KNOWN
    return NOT_DONE if entry.name == one.trashed else take_out(line)


def room_of(old: Carried | None) -> Room | None:
    """What frees the place of this file, ``None`` when it is to be lost, or when there is none."""
    return partial(_away, old, old.trashed) if old and old.trashed else None


@contextlib.contextmanager
def _away(old: Carried, entry_id: str) -> Iterator[None]:
    if refusal := put_asked(_as_written(old.before), [], entry_id):
        raise MoveStopped(refusal)
    try:
        yield
    except BaseException:
        bring_home(old)
        raise


def _as_written(path: Path) -> Path:
    """This file under the name its folder gives it: some disks find it by other capitals, and it would come back so."""
    names = os.listdir(path.parent)
    same = (path.with_name(name) for name in names if same_name(path.with_name(name)) == same_name(path))
    return path if path.name in names else next(same, path)


def bring_home(old: Carried) -> None:
    """Give its place back to a file that left it for another one, which never came."""
    if old.trashed is None or is_there(old.before):
        return
    entry = where_is(old.before, old.trashed)
    if entry and isinstance(told := give_back(entry.parent, old.trashed), str):
        logger.error("[FILES] Left in the trash (%s): %r", told, str(old.before))


def is_place_empty(line: Line) -> bool:
    """Whether a file that was to be replaced is no longer in its place, nor any other: it is in the trash, or its disk
    is away, and then nobody can tell."""
    return any(old.trashed and not is_there(old.before) for old in line.replaced)


__all__ = ["bring_home", "give_way", "is_away", "is_empty_folder", "is_gone", "is_home", "is_place_empty", "judge_return", "note_left", "put_in", "room_of", "take_out"]
