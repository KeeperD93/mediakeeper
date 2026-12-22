"""What moves, renames and deletions are working on: never two of them on the same files."""
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

# Read and written from the event loop alone: safe without a lock as long as
# nothing is awaited between ``in_use`` and ``claim``.
_claimed: set[Path] = set()


def is_claimed(path: Path) -> bool:
    """Whether an operation works on this very path, a name it is about to give included."""
    return path in _claimed


def in_use(*paths: Path, but: tuple[Path, ...] = ()) -> bool:
    """Whether an operation works on one of these paths, on a folder above it or inside it.

    ``but`` holds what the caller claimed itself.
    """
    return any(
        path == held or path in held.parents or held in path.parents
        for path in paths for held in _claimed.difference(but)
    )


@contextmanager
def claim(*paths: Path) -> Iterator[None]:
    """Keep these paths, with all they hold, to one operation."""
    added = set(paths) - _claimed  # an operation may claim a path twice
    _claimed.update(added)
    try:
        yield
    finally:
        _claimed.difference_update(added)
