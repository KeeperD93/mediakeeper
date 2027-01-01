"""Refuses, and tells, whatever the code under test would write outside the folder of its test: some
paths are set for a container (``/data``), and creating them on a computer breaks other tests there."""
import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

_CHANGES = {"os.mkdir", "os.remove", "os.rename", "os.rmdir", "shutil.move", "shutil.rmtree"}
_WRITING = os.O_WRONLY | os.O_RDWR | os.O_CREAT
_watch: tuple[Path, list[str]] | None = None
_listening = False


def _is_change(event: str, args: tuple) -> bool:
    if event != "open":
        return event in _CHANGES
    _, mode, flags = args
    return bool(set(mode) & set("wax+")) if isinstance(mode, str) else bool(flags & _WRITING)


def _witness(event: str, args: tuple) -> None:
    if _watch is None or not (event == "open" or event in _CHANGES) or isinstance(args[0], int) or not _is_change(event, args):
        return
    folder, refused = _watch
    path = Path(os.path.abspath(os.fsdecode(args[0])))
    if path.is_relative_to(folder) or "__pycache__" in path.parts or os.fsdecode(args[0]) == os.devnull:
        return
    refused.append(f"{event} {path}")
    raise PermissionError(f"outside the folder of the test: {path}")


@contextmanager
def nothing_written_outside(folder: Path) -> Iterator[list[str]]:
    """The list of what was refused, as it fills up."""
    global _watch, _listening
    if not _listening:
        sys.addaudithook(_witness)  # for the life of the process: it does nothing in between
        _listening = True
    _watch = folder.resolve(), []
    try:
        yield _watch[1]
    finally:
        _watch = None
