"""Take a gesture back: another one, made of the lines of the first that were done, each to its very place and name."""
from collections.abc import Sequence
from datetime import datetime

from constants.file_gestures import DONE

from ._line import Line
from ._wanted import Wanted


def to_take_back(lines: Sequence[tuple[Line, datetime | None]]) -> list[Wanted]:
    """What puts back the files that were moved, and were not put back since. What was deleted stays so."""
    return [_back(line) for line, undone_at in lines if undone_at is None and line.result == DONE and line.files[0].after]


def _back(line: Line) -> Wanted:
    main = line.files[0]
    return Wanted(
        str(main.after), str(main.before.parent), main.before.name, seen=main.now, is_exact=True,
        files=tuple((str(one.after), one.before.name, one.now) for one in line.files[1:]),
        around=tuple(line.around), made=tuple(map(str, line.made)), of_rank=line.rank,
    )
