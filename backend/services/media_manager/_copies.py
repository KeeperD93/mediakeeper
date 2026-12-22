"""What a copy is judged by: the state of its source when it began."""
import os
import stat
from pathlib import Path

from ._io import _REBUILT_BY_THE_SYSTEM, _is_link, _name_taken

# A file: its size, its date, and when it was last touched in any way. A link: what it leads to. A folder: the state of
# all it holds. Lists and texts only, for the note of the copy to keep it.
type State = list[int] | str | dict[str, State]


def state_of(path: Path) -> State:
    """What a file, a link or a folder is made of, for ``is_unchanged`` to compare."""
    if _is_link(path):
        return os.readlink(path)
    found = path.lstat()
    if stat.S_ISDIR(found.st_mode):
        return {p.name: state_of(p) for p in path.iterdir() if p.name not in _REBUILT_BY_THE_SYSTEM}
    state = [found.st_size, found.st_mtime_ns]
    # A size and a date can be put back as they were, not this one. It says
    # nothing of a file with other names: it moves when one of them goes.
    return [*state, found.st_ctime_ns] if found.st_nlink == 1 else state


def is_unchanged(path: Path, state: State) -> bool:
    """Whether a path is as it was; what is gone or cannot be read is not."""
    try:
        return _same(state_of(path), state)
    except OSError:
        return False


def _same(now: State, before: State) -> bool:
    if isinstance(now, dict) and isinstance(before, dict):
        return now.keys() == before.keys() and all(_same(now[name], before[name]) for name in before)
    if isinstance(now, list) and isinstance(before, list):
        return now[:len(before)] == before
    return now == before


def is_whole(copy: Path, state: State) -> bool:
    """Whether a copy holds all that its source held: every name, as many of them, each file of its size."""
    try:
        if isinstance(state, dict):
            held = [p for p in copy.iterdir() if p.name not in _REBUILT_BY_THE_SYSTEM]
            # Counted as well: a disk that ignores the case finds one file under two names.
            return len(held) == len(state) and all(is_whole(copy / name, inside) for name, inside in state.items())
        if isinstance(state, str):
            return os.readlink(copy) == state
        return copy.lstat().st_size == state[0]
    except OSError:
        return False


def folders_around(path: Path) -> list[int]:
    """The numbers of the folders around a path, the nearest first, as far as its volume goes."""
    around: list[int] = []
    volume = path.parent.stat().st_dev
    for folder in path.parents:
        found = folder.stat()
        if found.st_dev != volume:
            break
        around.append(found.st_ino)
    return around


def is_volume_there(path: Path, around: list[int]) -> bool:
    """Whether the volume of a path is still there, whatever became of the path and of the folders around.

    A mount point left empty is another folder than the one that was mounted on it.
    """
    for folder, number in zip(path.parents, around, strict=False):
        try:
            return folder.stat().st_ino == number
        except FileNotFoundError:
            continue
    return False


def leave_out_latecomers(copy: Path, state: State | None, source: Path) -> bool:
    """Leave out of a kept copy what is not as it was at the start, a download under way
    for one, as long as its source has it; tell whether any file is left."""
    if _is_link(copy):
        return True
    if copy.is_dir():
        inside = state if isinstance(state, dict) else {}
        return any([
            leave_out_latecomers(p, inside.get(p.name), source / p.name)
            for p in copy.iterdir() if p.name not in _REBUILT_BY_THE_SYSTEM
        ])
    as_it_was = isinstance(state, list) and copy.stat().st_size == state[0]
    if as_it_was or not _name_taken(source):
        return True
    copy.unlink()
    return False
