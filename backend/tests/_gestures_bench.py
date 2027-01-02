"""Files on a disk, moved by a gesture as the server plans and does it, without a page or a database."""
import os
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from zlib import crc32

from constants.duplicate_trash import TRASH_FOLDER
from services.file_gestures import _plan
from services.file_gestures._line import Line, Mark, mark_of
from services.file_gestures._order import Part, Step, same_name
from services.file_gestures._plan import plan_deletions, plan_moves
from services.file_gestures._runner import _do_step
from services.file_gestures._wanted import Wanted
from services.path_config import is_in_trash

LONG_AGO = 1_700_000_000


def write(path: Path, content: str | None = None) -> Path:
    """A file that holds its own name, unless told otherwise: wherever it goes, one knows which it was.

    Each has a date of its own, as files that came one after the other."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = path.name if content is None else content
    path.write_text(text, encoding="utf-8")
    at = LONG_AGO + crc32(text.encode()) % 1_000_000 * 10
    os.utime(path, (at, at))
    return path


def tree(folder: Path) -> dict[str, str]:
    """Every file under a folder, with what it holds, but for what waits in its trash."""
    return {
        path.relative_to(folder).as_posix(): path.read_text(encoding="utf-8")
        for path in sorted(folder.rglob("*")) if path.is_file() and not is_in_trash(path)
    }


def in_trash(folder: Path) -> list[tuple[str, str]]:
    """What waits in the trash of a folder: the name of each file, with what it holds."""
    held = (path for path in (folder / TRASH_FOLDER).glob("*/content/**/*") if path.is_file())
    return sorted((path.name, path.read_text(encoding="utf-8")) for path in held)


def as_a_disk(monkeypatch, top: Path) -> None:
    """Make a folder the mount point of a disk: the numbers of the folders around a file stop there."""
    def around(path: Path) -> list[int]:
        return [one.stat().st_ino for one in path.parents if one == top or top in one.parents]

    monkeypatch.setattr(_plan, "folders_around", around)


@contextmanager
def unplugged(top: Path) -> Iterator[None]:
    """That disk is away: its mount point is there, and empty."""
    away = top.with_name(f"{top.name} away")
    top.rename(away)
    top.mkdir()
    try:
        yield
    finally:
        top.rmdir()
        away.rename(top)


def rename(folder: Path, *names: tuple[str, str], **more) -> list[Wanted]:
    return [Wanted(str(folder / old), name=new, **more) for old, new in names]


async def run(wanted: list[Wanted], *, before: Callable[[int, Step], bool | None] | None = None, delete: bool = False, trash: bool = False) -> dict[str, Line]:
    """Plan a gesture and do it, by the path each line was asked for. ``before`` sees each step and may cut it all short."""
    lines, steps = plan_deletions(wanted, to_trash=trash) if delete or trash else plan_moves(wanted)
    stuck: set[str] = set()
    aside: set[int] = set()
    for i, (part, line) in enumerate(steps):
        if before and before(i, (part, line)) is False:
            break
        await _do_step(part, line, stuck, aside)
    return {Path(line.asked).name: line for line in lines}


def results(lines: dict[str, Line]) -> dict[str, str | None]:
    return {name: line.result for name, line in lines.items()}


def back(line: Line) -> Wanted:
    """What puts a line back."""
    main = line.files[0]
    assert main.after
    return Wanted(
        str(main.after), str(main.before.parent), main.before.name, seen=main.now, is_exact=True,
        files=tuple((str(one.after), one.before.name, one.now) for one in line.files[1:]), around=tuple(line.around),
    )


__all__ = ["LONG_AGO", "Mark", "Part", "back", "in_trash", "mark_of", "rename", "results", "run", "same_name", "tree", "write"]
