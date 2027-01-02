"""Do the gestures, one line at a time, in the program of the pages: the files it works on are kept to it there."""
import asyncio
import logging
import time
from collections.abc import Sequence
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Thread
from typing import cast

from constants.file_gestures import (
    ARRIVED,
    CONTENTS_CHANGED,
    DONE,
    ITEM_BUSY,
    LEFT_IN_TRASH,
    NOT_DONE,
    NOT_KNOWN,
    OLD_BACK_ALONE,
    OPEN_STATUSES,
    PLACE_NOT_FREED,
    SAME,
    Kind,
    Status,
)
from core import database
from core.datetimes import assume_utc
from services.media_manager import MEDIA_FOLDERS
from services.media_manager._claims import claim, in_use
from services.media_manager.files import count_files

from . import _store as store
from ._afterwards import look_again_soon, look_before_leaving
from ._judge import finish_exchanges, is_waiting, judge
from ._line import Line
from ._order import Part, Step, same_name
from ._places import known_places
from ._plan import plan_deletions, plan_moves
from ._wanted import Wanted
from ._work import do

logger = logging.getLogger("mediakeeper.file_gestures")

# How often what is done is written down: a brutal stop is judged on the disks for the rest.
_WRITE_EVERY_S = 1.0
# The time a clean stop leaves to the line under way.
_STOP_S = 5.0
# The time left to each copy cut short, as the application starts.
_SETTLE_S = 60.0
_LOOK_AGAIN_S = 0.1
# The time somebody who looks waits for it: it goes on without them.
_LOOK_S = 3.0
# A gesture is written a moment before it begins.
_ABOUT_TO_BEGIN = timedelta(minutes=1)


@dataclass
class _Work:
    """A gesture under way."""
    task: asyncio.Task | None = None
    is_stopped: bool = False
    lines: list[Line] = field(default_factory=list)


_works: dict[str, _Work] = {}


class _Start:
    """Whether what the last stop left was settled, and whose turn it is to settle."""
    is_over = False
    turn = asyncio.Lock()
    # What is being settled, by gesture, and the judgements a disk does not answer.
    settled: dict[str, asyncio.Task]
    unanswered: set[asyncio.Task]

    def __init__(self) -> None:
        self.settled, self.unanswered = {}, set()


_start = _Start()


def start(gesture_id: str) -> asyncio.Task:
    """Do a gesture that is written and asked for."""
    work = _works[gesture_id] = _Work()
    work.task = asyncio.create_task(_run(gesture_id, work))
    work.task.add_done_callback(lambda _: _works.pop(gesture_id, None))
    return work.task


def ask_to_stop(gesture_id: str) -> bool:
    """Stop between two files; ``False`` when it is over already."""
    work = _works.get(gesture_id)
    if work:
        work.is_stopped = True
    return work is not None


async def stop_all() -> None:
    """Before the program goes: nothing new is begun, and the line under way has a little time to end."""
    tasks = [work.task for work in _works.values() if work.task]
    for work in _works.values():
        work.is_stopped = True
    if tasks:
        await asyncio.wait(tasks, timeout=_STOP_S)
    await look_before_leaving()


async def _run(gesture_id: str, work: _Work) -> None:
    try:
        async with database.AsyncSessionLocal() as db:
            taken = await store.take(db, gesture_id)
        if taken is None:
            return
        status = await _do_all(gesture_id, work, taken)
        async with database.AsyncSessionLocal() as db:
            if taken.undoes:
                await store.mark_undone(db, taken.undoes, _taken_back(work.lines))
            await store.finish(db, gesture_id, status)
        # An undo may have moved files whatever it says of its lines.
        if taken.undoes or any(line.result in ARRIVED | {LEFT_IN_TRASH} for line in work.lines):
            look_again_soon()
        await _note_arrivals(work.lines)
    except Exception:
        logger.exception("[FILES] Gesture %s cut short", gesture_id)
        # Should the database be away, the next one to look at it settles it.
        with suppress(Exception):
            await _settle(gesture_id)


def _taken_back(lines: Sequence[Line]) -> list[int]:
    """The lines of the first gesture these ones put back, each whole: several files may have left for one line."""
    # What was not found in the trash may be on a disk of a pool that is away: it can be asked for again.
    over = {DONE, SAME, OLD_BACK_ALONE}
    waiting = {line.of_rank for line in lines if line.result not in over}
    return [rank for rank in dict.fromkeys(line.of_rank for line in lines) if rank is not None and rank not in waiting]


async def _plan(taken: store.Taken) -> tuple[list[Line], list[Step]]:
    if taken.kind in {Kind.DELETE, Kind.TRASH}:
        return await asyncio.to_thread(plan_deletions, taken.wanted, to_trash=taken.kind is Kind.TRASH)
    async with known_places() as places:
        return await asyncio.to_thread(plan_moves, taken.wanted, places)


async def _do_all(gesture_id: str, work: _Work, taken: store.Taken) -> Status:
    try:
        lines, steps = await _plan(taken)
    except OSError:
        # A folder went while it was read: nothing was touched yet.
        logger.exception("[FILES] Gesture %s not planned", gesture_id)
        lines, steps = [Line(rank, asked=one.path, result=NOT_DONE) for rank, one in enumerate(taken.wanted)], []
    work.lines = lines
    if taken.expected_files is not None and (await _files_of(lines))["files"] != taken.expected_files:
        # Not what was agreed to: nothing goes.
        for line in lines:
            line.result = line.result or CONTENTS_CHANGED
        steps = []
    await _write(gesture_id, lines)

    changed: dict[int, Line] = {}
    written = time.monotonic()
    # The places of the lines that failed, and the lines that wait aside.
    stuck: set[str] = set()
    aside: set[int] = set()
    for part, line in steps:
        if work.is_stopped and not aside:
            break
        await _do_step(part, line, stuck, aside)
        changed[line.rank] = line
        if time.monotonic() - written > _WRITE_EVERY_S:
            await _write(gesture_id, list(changed.values()))
            changed, written = {}, time.monotonic()
    for line in lines:
        if line.result is None:
            line.result = NOT_DONE
            changed[line.rank] = line
    await _write(gesture_id, list(changed.values()))
    if work.is_stopped and any(line.result == NOT_DONE for line in lines):
        return Status.STOPPED
    return Status.DONE if all(line.result in {DONE, SAME} for line in lines) else Status.PARTIAL


async def _do_step(part: Part, line: Line, stuck: set[str], aside: set[int]) -> None:
    """Do a line, or a half of it, unless the place it waits for is not free after all."""
    waits_for = next((one.after for one in line.files if one.after and same_name(one.after) in stuck), None)
    if waits_for is None:
        ended = await _do_claimed(part, line)
    else:
        line.blocker, ended = waits_for.name, PLACE_NOT_FREED
    if part is Part.ASIDE and ended == DONE:
        aside.add(line.rank)
        return
    if part is Part.BACK:
        aside.discard(line.rank)
        if ended != DONE:
            await _do_claimed(Part.HOME, line)
    line.result = ended
    if ended != DONE:
        stuck.update(same_name(one.before) for one in line.files)
    main = line.files[0]
    logger.info("[FILES] %s: %r → %r", ended, str(main.before), main.after and str(main.after))


async def _do_claimed(part: Part, line: Line) -> str:
    paths = line.paths()
    # Nothing is awaited between the two: another operation would slip in.
    if in_use(*paths):
        return ITEM_BUSY
    with claim(*paths):
        return await asyncio.to_thread(do, part, line)


async def _judge_claimed(line: Line) -> str:
    """Judge a line once nothing else works on its files: a gesture asked since may."""
    paths = line.paths()
    while in_use(*paths):  # noqa: ASYNC110 -- nothing tells when a claim ends
        await asyncio.sleep(_LOOK_AGAIN_S)
    with claim(*paths):
        return await asyncio.to_thread(judge, line)


async def _judge_all(lines: Sequence[Line]) -> None:
    """Judge these lines from the last one: each finds its place as it left it. Once a disk does not answer, the others
    are not asked: each would hold a thread of the application for ever."""
    for i, line in enumerate(reversed(lines)):
        judging = asyncio.create_task(_judge_claimed(line))
        _start.unanswered.add(judging)
        judging.add_done_callback(_start.unanswered.discard)
        await asyncio.wait({judging}, timeout=_SETTLE_S)
        if not judging.done():
            logger.warning("[FILES] No answer from its disk: %r", line.asked)
            for other in lines[: len(lines) - i]:
                other.result = NOT_KNOWN
            return
        line.result = judging.result()
    paths = [path for line in lines if line.files for path in line.paths()]
    if any(map(is_waiting, lines)) and not in_use(*paths):
        with claim(*paths):
            await asyncio.to_thread(finish_exchanges, lines)


async def _write(gesture_id: str, lines: Sequence[Line]) -> None:
    if lines:
        async with database.AsyncSessionLocal() as db:
            await store.write_lines(db, gesture_id, lines)


async def _files_of(lines: Sequence[Line]) -> dict:
    """How many files would go with these lines: ``files`` all told, ``beside`` those that go with a video."""
    good = [line for line in lines if line.result is None]
    folders = [str(line.files[0].before) for line in good if line.is_folder]
    told = await count_files(folders) if folders else {"files": 0, "hidden": 0, "links": 0, "complete": True}
    beside = sum(len(line.files) - 1 for line in good if not line.is_folder)
    videos = len(good) - len(folders)
    return told | {"files": told["files"] + videos + beside, "beside": beside, "videos": videos, "folders": len(folders)}


async def count_going(wanted: Sequence[Wanted]) -> dict:
    """What deleting these would take away, to say it before it is done."""
    lines, _ = await asyncio.to_thread(plan_deletions, wanted)
    return await _files_of(lines) | {"left": [name for line in lines for name in line.left]}


async def settle_left(told: store.Told) -> None:
    """Settle a gesture that is said to be under way and that nothing does any more, once the start is over: before,
    a copy it cut short may still be put in its place. One that was just written is about to begin."""
    is_young = datetime.now(UTC) - cast(datetime, assume_utc(told.asked_at)) < _ABOUT_TO_BEGIN
    if not _start.is_over or told.id in _works or told.status == Status.ASKED and is_young:
        return
    settling = _start.settled.get(told.id)
    if settling is None:
        settling = _start.settled[told.id] = asyncio.create_task(_settle(told.id))
        settling.add_done_callback(lambda _: _start.settled.pop(told.id, None))
    await asyncio.wait({settling}, timeout=_LOOK_S)
    if settling.done() and (wrong := settling.exception()):
        raise wrong


async def settle_interrupted(copies: Sequence[Thread] = ()) -> None:
    """Judge what a brutal stop left half way, once the ``copies`` it cut short are settled: they are part of it.
    A share that no longer answers may hold one of these for ever: its gesture is then judged as the disks are."""
    # Read first: one asked while the copies are waited for is under way, not left behind.
    async with database.AsyncSessionLocal() as db:
        left = await store.open_gestures(db)
    for copy in copies:
        await asyncio.to_thread(copy.join, _SETTLE_S)
    for gesture_id in left:
        if gesture_id in _works:
            continue
        with suppress(Exception):
            await _settle(gesture_id)
    _start.is_over = True
    with suppress(Exception):
        await _know_places()


async def _know_places() -> None:
    """Note the places that hold something, before any file goes to them. One that does not answer keeps nobody waiting."""
    async with known_places() as places:
        for root in MEDIA_FOLDERS.values():
            with suppress(TimeoutError):
                await asyncio.wait_for(asyncio.to_thread(places.is_away, Path(root)), _LOOK_S)


async def _note_arrivals(lines: Sequence[Line]) -> None:
    """The places that were empty hold something now."""
    folders = {one.after.parent for line in lines if line.result in ARRIVED for one in line.files[:1] if one.after}
    async with known_places() as places:
        for folder in folders:
            await asyncio.to_thread(places.is_away, folder)


async def _settle(gesture_id: str) -> None:
    # One at a time: two pages may find it at once, and each judgement moves what is half way.
    async with _start.turn:
        await _settle_alone(gesture_id)


async def _settle_alone(gesture_id: str) -> None:
    async with database.AsyncSessionLocal() as db:
        found = await store.read_gesture(db, gesture_id)
        if found is None or found.status not in OPEN_STATUSES:
            return
        told = [line for line, _ in await store.read_lines(db, gesture_id)] if found.status == Status.RUNNING else []
    lines = [line for line in told if line.result is None]
    try:
        await _judge_all(lines)
    except Exception:
        logger.exception("[FILES] Gesture %s could not be judged", gesture_id)
        raise
    await _write(gesture_id, lines)
    async with database.AsyncSessionLocal() as db:
        undoes = await store.undoes_of(db, gesture_id)
        if undoes:
            await store.mark_undone(db, undoes, _taken_back(told))
        await store.finish(db, gesture_id, Status.INTERRUPTED)
