"""Take a gesture back: another one, made of the lines of the first that were done, each to its very place and name."""
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

from constants.file_gestures import DONE, LEFT_IN_TRASH

from ._line import Carried, Line
from ._wanted import GivenBack, Wanted


def to_take_back(lines: Sequence[tuple[Line, datetime | None]]) -> list[Wanted]:
    """What puts back the files that were moved or put in the trash, and were not put back since, each with those it took
    the place of. What was deleted for good stays so."""
    left = [line for line, undone_at in lines if undone_at is None and line.result == LEFT_IN_TRASH]
    done = [line for line, undone_at in lines if undone_at is None and line.result == DONE]
    return [
        *(_back(line) for line in done if line.files[0].after),
        *(
            _out_of_trash(line.files[0], tuple(line.around), of_rank=line.rank)
            for line in done if not line.files[0].after and line.files[0].trashed
        ),
        *(_out_of_trash(old, old.around, of_rank=line.rank) for line in left for old in line.replaced if old.trashed),
    ]


def _out_of_trash(one: Carried, around: tuple[int, ...], *, of_rank: int) -> Wanted:
    return Wanted(str(one.before), seen=one.was, is_exact=True, entry_id=one.trashed, around=around, of_rank=of_rank)


def _name_beside(video: Path, file: Path) -> str:
    """Its name, with the folder it was in when that one was beside the video: "Subs/2_French.srt"."""
    return file.relative_to(video.parent).as_posix() if file.is_relative_to(video.parent) else file.name


def _back(line: Line) -> Wanted:
    main = line.files[0]
    return Wanted(
        str(main.after), str(main.before.parent), main.before.name, seen=main.now, is_exact=True,
        files=tuple((str(one.after), _name_beside(main.before, one.before), one.now) for one in line.files[1:]),
        around=tuple(line.around), made=tuple(map(str, line.made)), of_rank=line.rank,
        gives_back=tuple(GivenBack(str(old.before), old.trashed, old.was, old.around) for old in line.replaced if old.trashed),
    )
