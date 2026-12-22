"""What a copy is judged by: the state of its source when it began."""
import os
import shutil
import stat
from pathlib import Path

from ._io import _REBUILT_BY_THE_SYSTEM, _is_link

# A file: its size and date. A link: what it leads to. A folder: the state of
# all it holds. Lists and texts only, for the note of the copy to keep it.
type State = list[int] | str | dict[str, State]


def state_of(path: Path) -> State:
    """What a file, a link or a folder is made of: two equal states, nothing changed."""
    if _is_link(path):
        return os.readlink(path)
    found = path.lstat()
    if stat.S_ISDIR(found.st_mode):
        return {p.name: state_of(p) for p in path.iterdir() if p.name not in _REBUILT_BY_THE_SYSTEM}
    return [found.st_size, found.st_mtime_ns]


def is_unchanged(path: Path, state: State) -> bool:
    """Whether a path is as it was; what is gone or cannot be read is not."""
    try:
        return state_of(path) == state
    except OSError:
        return False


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


def drop_halves(copy: Path, state: State | None) -> bool:
    """Leave only whole files in a copy cut short, and tell whether it holds any."""
    if copy.is_dir() and not _is_link(copy):
        inside = state if isinstance(state, dict) else {}
        kept = [drop_halves(p, inside.get(p.name)) for p in copy.iterdir() if p.name not in _REBUILT_BY_THE_SYSTEM]
        if not any(kept):
            shutil.rmtree(copy)
        return any(kept)
    if isinstance(state, list) and copy.stat().st_size != state[0]:
        copy.unlink()
        return False
    return True
