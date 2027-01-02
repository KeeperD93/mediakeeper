"""After a brutal stop: what became of a line, as the disks tell. Each file is looked for at both of its places."""
import logging
import os
from collections.abc import Sequence
from pathlib import Path

from constants.file_gestures import (
    DONE,
    HALF_DELETED,
    LEFT_IN_TRASH,
    NOT_DONE,
    NOT_KNOWN,
    SAME,
    TWICE,
)
from services.duplicate_trash import where_is
from services.media_manager._io import _is_link
from services.media_manager._transfer import _sync_move

from ._line import Carried, Line, is_disk_there, is_there, mark_of
from ._order import same_name
from ._trash import (
    bring_home,
    give_way,
    is_place_empty,
    judge_return,
    note_left,
    room_of,
)

logger = logging.getLogger("mediakeeper.file_gestures")


def judge(line: Line) -> str:
    """How a line cut short ended. Whatever was half way is first put where it belongs."""
    main = line.files[0]
    if line.is_husk:
        return NOT_DONE if is_there(main.before) else SAME
    if line.returns:
        return judge_return(line)
    if main.after is None:
        return _judge_deletion(line)
    ended = _judge_move(line, main)
    if ended == DONE and line.give_way:
        return give_way(line)
    # What left its place for another file that never came has it back, and so does what an undo was giving back: the
    # file it waits for may have left, for a disk that is not there yet.
    for old in (*line.replaced, *line.give_way):
        bring_home(old)
    return LEFT_IN_TRASH if ended != DONE and is_place_empty(line) else ended


def _judge_move(line: Line, main: Carried) -> str:
    if line.is_back:
        # Back already: only those it gives way to were to come, and they do now.
        return DONE
    _out_of_aside(line)
    was_left, is_arrived = _is_it(main.before, main, line), main.after is not None and _is_it(main.after, main, line)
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


def is_waiting(line: Line) -> bool:
    """Whether a file of this line still bears the name it waited with."""
    return any(one.via is not None and is_there(one.via) for one in line.files)


def finish_exchanges(lines: Sequence[Line]) -> None:
    """Carry to their end the exchanges that were cut when neither place of a file was free: the lines that were to free
    them are done, the last one first, as they would have been."""
    left = {same_name(line.files[0].before): line for line in lines if line.result == NOT_DONE and not line.is_folder}
    for line in filter(is_waiting, lines):
        chain = [line]
        while (after := chain[-1].files[0].after) and (following := left.pop(same_name(after), None)):
            chain.append(following)
        for one in reversed(chain[1:]):
            for carried in one.files:
                if carried.after and not is_there(carried.after):
                    _move(carried.before, carried.after)
            one.result = judge(one)
        line.result = judge(line)


def _judge_deletion(line: Line) -> str:
    main = line.files[0]
    if line.around and not is_disk_there(main.before.parent, line.around):
        return NOT_KNOWN
    if main.trashed:
        if _is_it(main.before, main, line):
            return NOT_DONE
        note_left(line)
        return DONE if where_is(main.before, main.trashed) else NOT_KNOWN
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


def _out_of_aside(line: Line) -> None:
    """Files left under the names they waited with take their own once the video has its place, or can have it, else
    those they had."""
    main = line.files[0]
    if main.after is None:
        return
    is_waiting = main.via is not None and is_there(main.via)
    goes_on = not is_there(main.after) or line.agreed_at(main.after) is not None if is_waiting else _is_it(main.after, main, line)
    for one in line.files:
        if one.via is None or one.after is None or not is_there(one.via):
            continue
        old = line.agreed_at(one.after) if goes_on else None
        first, other = (one.after, one.before) if goes_on else (one.before, one.after)
        _move(one.via, first if old or not is_there(first) else other, old)


def _join(one: Carried, line: Line, is_arrived: bool) -> None:
    """What goes with a video is found beside it, in place of what was agreed to."""
    if one.after is None:
        return
    src, target = (one.before, one.after) if is_arrived else (one.after, one.before)
    found = mark_of(src)
    if not (found and one.was and one.was.fits(found)) or not _is_written_so(src, one):
        return
    old = line.agreed_at(target) if is_arrived else None
    if old or not is_there(target) or same_name(src) == same_name(target):
        _move(src, target, old)
    if not is_arrived or not is_there(src) or not _is_written_so(src, one):
        return
    if one.was.fits(mark_of(target)):
        # Copied to another disk, and its original not removed yet.
        line.left.append(src.name)
    else:
        line.leave(one, src)


def _move(src: Path, target: Path, old: Carried | None = None) -> None:
    try:
        _sync_move(src, target, replace=old is not None, room=room_of(old))
    except OSError:
        logger.exception("[FILES] Left where a brutal stop put it: %r", str(src))
