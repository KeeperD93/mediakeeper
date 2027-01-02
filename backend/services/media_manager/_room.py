"""Room for a copy on the disk it goes to: refused before a byte is written. A full disk fails all that writes on it."""
import contextlib
import logging
import os
import shutil
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Final

from ._copies import State
from ._io import MoveStopped

logger = logging.getLogger("mediakeeper.media_manager")

# What is left free for the others: a share of the disk, and never more than this.
_LEFT_BYTES: Final[int] = 5 * 1024**3
_LEFT_SHARE: Final[float] = 0.02

# The copies under way, by the folder each is made in: its volume, and its size once whole.
_going: dict[Path, tuple[int, int]] = {}
_lock = threading.Lock()


@contextlib.contextmanager
def room_for(copy: Path, state: State) -> Iterator[None]:
    """Keep the room a copy of this takes, in the folder of ``copy``, for as long as it is made."""
    folder, size = copy.parent, _size_of(state)
    with _lock:
        volume = _take(folder, size)
        if volume is not None:
            _going[folder] = volume, size
    try:
        yield
    finally:
        with _lock:
            _going.pop(folder, None)


def _take(folder: Path, size: int) -> int | None:
    """The volume this goes to, once it has room for it; ``None`` when it does not say how much it has, as some shares."""
    try:
        volume, usage = folder.stat().st_dev, shutil.disk_usage(folder)
    except OSError as exc:
        logger.warning("[MOVE] Room not read, copied all the same: %r (%s)", str(folder), exc)
        return None
    # The others have written a part of theirs, which is no longer free.
    promised = sum(max(0, whole - _written_in(other)) for other, (where, whole) in _going.items() if where == volume)
    left = min(_LEFT_BYTES, int(usage.total * _LEFT_SHARE))
    if size + promised + left > usage.free:
        logger.warning("[MOVE] No room for %d bytes in %r: %d free, %d promised", size, str(folder), usage.free, promised)
        raise MoveStopped("not_enough_room")
    return volume


def _size_of(state: State) -> int:
    if isinstance(state, dict):
        return sum(map(_size_of, state.values()))
    return state[0] if isinstance(state, list) else 0


def _written_in(folder: Path) -> int:
    written = 0
    for root, _, names in os.walk(folder):
        for name in names:
            with contextlib.suppress(OSError):
                written += os.lstat(os.path.join(root, name)).st_size
    return written


__all__ = ["room_for"]
