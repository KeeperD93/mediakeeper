"""In which order the lines of a gesture are done, so that none takes a place before it is free."""
import unicodedata
from collections import defaultdict, deque
from collections.abc import Iterator, Sequence
from enum import Enum
from pathlib import Path

from services.media_manager._scratch import _visible_names

from ._line import Line, is_there


class Part(Enum):
    """A line goes at once, or in two times when its place is that of a line that waits for its own."""
    WHOLE = "whole"
    ASIDE = "aside"
    BACK = "back"
    # Its place was not freed after all: back to where it was.
    HOME = "home"


type Step = tuple[Part, Line]


def same_name(path: Path) -> str:
    """Two paths a disk may take for one."""
    return unicodedata.normalize("NFC", str(path)).casefold()


def _needs(lines: Sequence[Line]) -> dict[int, set[int]]:
    """The lines each of them comes after: those that have its place, and for a folder those that leave it."""
    at = {same_name(one.before): line.rank for line in lines for one in line.files}
    needs: dict[int, set[int]] = {line.rank: set() for line in lines}
    for line in lines:
        # One that is back already waits for nothing.
        places = (same_name(one.after) for one in line.files if one.after and not line.is_back)
        needs[line.rank].update(at[place] for place in places if place in at)
        for folder in map(same_name, line.files[0].before.parents):
            if folder in at:
                needs[at[folder]].add(line.rank)
    return needs


def in_order(lines: Sequence[Line]) -> Iterator[Step]:
    """First those whose place is free, then those it frees. What is left exchange their places: one of them waits aside,
    and takes its own as soon as it is free, so that an exchange that began is over as soon as it can be."""
    by_rank = {line.rank: line for line in lines}
    needs = _needs(lines)
    waited_by = defaultdict(list)
    for rank, others in needs.items():
        for other in others:
            waited_by[other].append(rank)

    ready = deque(rank for rank, others in needs.items() if not others)
    waiting = dict.fromkeys(rank for rank, others in needs.items() if others)
    aside: set[int] = set()
    while ready or waiting:
        if ready:
            rank = ready.popleft()
            yield (Part.BACK if rank in aside else Part.WHOLE), by_rank[rank]
            if rank in aside:
                continue  # what waited for its place had it when it went aside
        else:
            rank = next(one for one in waiting if one not in aside)
            _wait_aside(by_rank[rank])
            yield Part.ASIDE, by_rank[rank]
            aside.add(rank)
        for other in waited_by[rank]:
            needs[other].discard(rank)
            if not needs[other] and other in waiting:
                del waiting[other]
                ready.append(other)


def _wait_aside(line: Line) -> None:
    """Give its files names one can see, and that say where they come from, should the gesture be cut short."""
    main = line.files[0]
    for name in _visible_names(main.before, folder=line.is_folder, marked=True):
        # One that does not bear the name of its video keeps its own after it: two of them would else wait under one name.
        aside = [
            one.before.with_name((name.name if line.is_folder else name.stem) + one.before.name.removeprefix(main.before.name if line.is_folder else main.before.stem))
            for one in line.files
        ]
        if not any(map(is_there, aside)):
            for one, via in zip(line.files, aside, strict=True):
                one.via = via
            return
