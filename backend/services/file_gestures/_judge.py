"""After a brutal stop: what became of a line, as the disks tell. Each file is looked for at both of its places."""
import logging
import os
from pathlib import Path

from constants.file_gestures import DONE, HALF_DELETED, NOT_DONE, NOT_KNOWN, SAME, TWICE
from services.media_manager._io import _is_link
from services.media_manager._transfer import _sync_move

from ._line import Carried, Line, is_there, mark_of
from ._order import same_name
from ._plan import is_disk_there

logger = logging.getLogger("mediakeeper.file_gestures")


def judge(line: Line) -> str:
    """How a line cut short ended. Whatever was half way is first put where it belongs."""
    main = line.files[0]
    if line.is_husk:
        return NOT_DONE if is_there(main.before) else SAME
    if main.after is None:
        return _judge_deletion(line)
    for one in line.files:
        _out_of_aside(one)
    was_left, is_arrived = _is_it(main.before, main, line), _is_it(main.after, main, line)
    if line.around and not is_disk_there(main.before.parent, line.around):
        # Its disk may come back with the original still there.
        return NOT_KNOWN
    if was_left == is_arrived:
        return TWICE if is_arrived else NOT_KNOWN
    for one in line.files[1:]:
        _join(one, line, is_arrived)
    if is_arrived:
        for one in line.files:
            one.now = one.after and mark_of(one.after)
    return DONE if is_arrived else NOT_DONE


def _judge_deletion(line: Line) -> str:
    main = line.files[0]
    if line.around and not is_disk_there(main.before.parent, line.around):
        return NOT_KNOWN
    if _is_it(main.before, main, line):
        # A folder may have lost some of its files already.
        return HALF_DELETED if line.is_folder else NOT_DONE
    line.left += [one.before.name for one in line.files[1:] if is_there(one.before)]
    return DONE


def _is_it(path: Path, one: Carried, line: Line) -> bool:
    """Whether the file of this line is there, and not another one that took its name since."""
    if not _is_written_so(path, one):
        return False
    if line.is_folder:
        return path.is_dir() and not _is_link(path)
    found = mark_of(path)
    return found is not None and (one.was is None or one.was.fits(found))


def _is_written_so(path: Path, one: Carried) -> bool:
    """Whether its folder has this very name. Some disks find a file by other capitals than its own: when nothing else
    changes, both names would be there."""
    if one.after is None or one.after.parent != one.before.parent or same_name(one.after) != same_name(one.before):
        return True
    try:
        return path.name in os.listdir(path.parent)
    except OSError:
        return False


def _out_of_aside(one: Carried) -> None:
    """A file left under the name it waited with takes its own, or the one it had."""
    if one.via and one.after and is_there(one.via):
        _move(one.via, one.before if is_there(one.after) else one.after)


def _join(one: Carried, line: Line, is_arrived: bool) -> None:
    """What goes with a video is found beside it, in place of what was agreed to."""
    if one.after is None:
        return
    src, target = (one.before, one.after) if is_arrived else (one.after, one.before)
    found = mark_of(src)
    if not (found and one.was and one.was.fits(found)) or not _is_written_so(src, one):
        return
    is_agreed = is_arrived and line.may_replace(target)
    if is_agreed or not is_there(target) or same_name(src) == same_name(target):
        _move(src, target, replace=is_agreed)
    if not is_arrived or not is_there(src) or not _is_written_so(src, one):
        return
    if one.was.fits(mark_of(target)):
        # Copied to another disk, and its original not removed yet.
        line.left.append(src.name)
    else:
        line.leave(one, src)


def _move(src: Path, target: Path, *, replace: bool = False) -> None:
    try:
        _sync_move(src, target, replace=replace)
    except OSError:
        logger.exception("[FILES] Left where a brutal stop put it: %r", str(src))
