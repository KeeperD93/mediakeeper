"""After a brutal stop: what became of a line, as the disks tell. Each file is looked for at both of its places."""
import logging
from pathlib import Path

from constants.file_gestures import DONE, NOT_DONE, NOT_KNOWN, TWICE
from services.media_manager._io import _is_link
from services.media_manager._transfer import _sync_move

from ._line import Carried, Line, is_there, mark_of
from ._plan import is_disk_there

logger = logging.getLogger("mediakeeper.file_gestures")


def judge(line: Line) -> str:
    """How a line cut short ended. Whatever was half way is first put where it belongs."""
    main = line.files[0]
    if line.is_husk:
        return NOT_DONE if is_there(main.before) else DONE
    if main.after is None:
        return NOT_DONE if _is_it(main.before, main, line) else DONE
    for one in line.files:
        _out_of_aside(one)
    was_left, is_arrived = _is_it(main.before, main, line), _is_it(main.after, main, line)
    if line.around and not is_disk_there(main.before.parent, line.around):
        # Its disk may come back with the original still there.
        return NOT_KNOWN
    if was_left == is_arrived:
        return TWICE if is_arrived else NOT_KNOWN
    for one in line.files[1:]:
        _join(one, is_arrived)
    if is_arrived:
        for one in line.files:
            one.now = one.after and mark_of(one.after)
    return DONE if is_arrived else NOT_DONE


def _is_it(path: Path, one: Carried, line: Line) -> bool:
    """Whether the file of this line is there, and not another one that took its name since."""
    if line.is_folder:
        return path.is_dir() and not _is_link(path)
    found = mark_of(path)
    return found is not None and (one.was is None or one.was.fits(found))


def _out_of_aside(one: Carried) -> None:
    """A file left under the name it waited with takes its own, or the one it had."""
    if one.via and one.after and is_there(one.via):
        _move(one.via, one.before if is_there(one.after) else one.after)


def _join(one: Carried, is_arrived: bool) -> None:
    """What goes with a video is found beside it."""
    if one.after is None:
        return
    src, target = (one.before, one.after) if is_arrived else (one.after, one.before)
    found = mark_of(src)
    if found and one.was and one.was.fits(found) and not is_there(target):
        _move(src, target)


def _move(src: Path, target: Path) -> None:
    try:
        _sync_move(src, target, replace=False)
    except OSError:
        logger.exception("[FILES] Left where a brutal stop put it: %r", str(src))
