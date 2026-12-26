"""One recalculation at a time, behind the screen: simulated, applied or undone, whoever asks and however many times.

Minutes long: the answer to the admin comes at once, and the page is told how far it is each time it asks, were it
closed and opened again. One program serves the administration, so what runs is known in its memory; a setting tells
of it as well, for the program that starts after a restart to say what was cut, instead of nothing.
"""
import asyncio
import json
import logging
from collections.abc import Awaitable, Callable, Collection
from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.full_recalc import (
    ALREADY_RUNNING,
    HISTORY_IMPORTED_KEY,
    RECALC_AWAITED_KEY,
    RECALC_RUNNING_KEY,
    RECALCULATION_BROKE,
    Step,
    Work,
    WorkState,
)
from core.async_utils import safe_create_task
from core.database import AsyncSessionLocal
from core.errors import CodedError
from models.playback_stats import PlaybackSession
from services.portal.achievements import safe_check_all_achievements
from services.portal.playback_owner import load_bearers
from services.portal.trophy_rules import MAY_BE_OPEN
from services.settings import get_settings_map, set_setting

from ._all_or_nothing import FullRecalcRefused
from ._apply import apply_full_recalc, refuse_if_stale, refuse_unless_ready
from ._copy import load_undoable
from ._journal import Asked, load_runs
from ._simulate import simulate_full_recalc
from ._undo import refuse_unless_there, undo_full_recalc

logger = logging.getLogger("mediakeeper.portal.full_recalc")


class _Cut(Exception):
    """The program stops: the thread that plans has to be told, or it would go on to the end."""


@dataclass
class _Job:
    work: Work
    as_of: datetime
    started_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    step: Step = Step.PLANNING
    done: int = 0
    total: int = 0
    is_over: bool = False
    is_cut: bool = False
    error: str | None = None
    result: dict | None = None

    def told(self, step: Step, done: int, total: int) -> None:
        """From the loop or from the thread that plans."""
        if self.is_cut:
            raise _Cut
        self.step, self.done, self.total = step, done, total

    @property
    def state(self) -> WorkState:
        if not self.is_over:
            return WorkState.RUNNING
        return WorkState.FAILED if self.error else WorkState.DONE


# The one that runs, or the last one, and what the last simulation found: as it is sent, for it can be long.
_job: _Job | None = None
_simulation: bytes | None = None


async def start_simulation() -> None:
    """Asked twice, it is followed by both."""
    if _job and not _job.is_over and _job.work == Work.SIMULATE:
        return
    as_of = datetime.now(UTC)

    async def simulate(session: AsyncSession, job: _Job) -> None:
        global _simulation
        found = await simulate_full_recalc(session, as_of=as_of, told=job.told)
        _simulation = await asyncio.to_thread(lambda: json.dumps(found).encode())

    _begin(Work.SIMULATE, as_of, simulate)


async def start_application(db: AsyncSession, *, as_of: datetime, plan: str, keep: Collection[tuple[int, str]], asked: Asked) -> None:
    """What can be refused at once is; the rest is told by ``load_status``."""
    refuse_if_stale(as_of)
    await refuse_unless_ready(db, as_of)

    async def apply(session: AsyncSession, job: _Job) -> None:
        job.result = await apply_full_recalc(session, as_of=as_of, plan=plan, keep=keep, asked=asked, told=job.told)
        _forget_the_simulation()

    _begin(Work.APPLY, as_of, apply)


async def start_undoing(db: AsyncSession, *, as_of: datetime, asked: Asked) -> None:
    await refuse_unless_there(db, as_of)

    async def undo(session: AsyncSession, job: _Job) -> None:
        job.result = await undo_full_recalc(session, as_of=as_of, asked=asked, told=job.told)
        _forget_the_simulation()

    _begin(Work.UNDO, as_of, undo)


def _forget_the_simulation() -> None:
    global _simulation
    _simulation = None


def last_simulation() -> bytes | None:
    return _simulation


def _begin(work: Work, as_of: datetime, do: Callable[[AsyncSession, _Job], Awaitable[None]]) -> None:
    """Nothing is awaited between the question and the start: of two clicks at once, one starts it."""
    global _job
    if _job and not _job.is_over:
        raise FullRecalcRefused(ALREADY_RUNNING)
    _job = _Job(work, as_of)
    safe_create_task(_run(_job, do), name=f"portal.full_recalc.{work}", logger=logger)


async def _run(job: _Job, do: Callable[[AsyncSession, _Job], Awaitable[None]]) -> None:
    try:
        await _note({"work": job.work, "as_of": job.as_of.isoformat(), "started_at": job.started_at.isoformat()})
        async with AsyncSessionLocal() as db:
            await do(db, job)
    except asyncio.CancelledError:
        # The program stops. What was noted stays, for the next one to say so.
        job.is_cut = True
        raise
    except CodedError as refused:
        logger.warning("[FULL_RECALC] %s refused: %s", job.work, refused.code)
        job.error = refused.code
    except Exception:
        logger.exception("[FULL_RECALC] %s broke", job.work)
        job.error = RECALCULATION_BROKE
    if job.work != Work.SIMULATE:
        await _check_whoever_watched(job)
    try:
        await _note(None)
    except Exception:
        logger.exception("[FULL_RECALC] the end of %s could not be noted", job.work)
    finally:
        job.is_over = True


async def _note(running: dict | None) -> None:
    async with AsyncSessionLocal() as db:
        await set_setting(db, RECALC_RUNNING_KEY, json.dumps(running) if running else "")


async def _check_whoever_watched(job: _Job) -> None:
    """The check that follows a play was skipped while this one ran, or waited for its turn, and since the simulation
    as the portal was closed: refused or not, it is made now. A play ends at the last second it really played, that can
    be a while before it is over: the plan leaves it to the check as well."""
    since = min(job.started_at, job.as_of) if job.work == Work.APPLY else job.started_at
    job.told(Step.CHECKING, 0, 0)
    try:
        async with AsyncSessionLocal() as db:
            closed = select(PlaybackSession.user_id, PlaybackSession.user_name).where(PlaybackSession.ended_at >= since - MAY_BE_OPEN)
            bearers = {(emby_user_id, name) for emby_user_id, name in await db.execute(closed.distinct())}
            members = sorted(account for account, theirs in (await load_bearers(db)).items() if not bearers.isdisjoint(theirs)) if bearers else []
            for done, user_id in enumerate(members, 1):
                await safe_check_all_achievements(db, user_id, source="after_recalculation")
                job.told(Step.CHECKING, done, len(members))
    except Exception:
        logger.exception("[FULL_RECALC] the checks of whoever watched meanwhile were not all made")


async def load_status(db: AsyncSession) -> dict:
    """What runs, or how the last one ended, and what can be asked for."""
    undoable = await load_undoable(db)
    noted = await get_settings_map(db, [RECALC_AWAITED_KEY, HISTORY_IMPORTED_KEY, RECALC_RUNNING_KEY])
    return {
        "awaited_since": noted[RECALC_AWAITED_KEY] or None,
        "imported_since": noted[HISTORY_IMPORTED_KEY] or None,
        "undoable": {"as_of": undoable.as_of.isoformat(), "until": undoable.until.isoformat()} if undoable else None,
        "has_simulation": _simulation is not None,
        "job": await _told(db, _job) if _job else await _interrupted(db, noted[RECALC_RUNNING_KEY]),
    }


async def _told(db: AsyncSession, job: _Job) -> dict:
    told = {
        "work": job.work, "state": job.state, "as_of": job.as_of.isoformat(), "started_at": job.started_at.isoformat(),
        "step": job.step, "done": job.done, "total": job.total, "error": job.error, "result": job.result,
    }
    if job.error and job.work != Work.SIMULATE:
        # Whatever the reason says: a database lost at the last moment breaks more than its commit.
        told["is_written"] = await _is_written(db, job.work, job.as_of)
    return told


async def _interrupted(db: AsyncSession, noted: str) -> dict | None:
    if not noted:
        return None
    running = json.loads(noted)
    return {**running, "state": WorkState.INTERRUPTED, "is_written": await _is_written(db, Work(running["work"]), datetime.fromisoformat(running["as_of"]))}


async def _is_written(db: AsyncSession, work: Work, as_of: datetime) -> bool:
    """The journal goes with what it tells of."""
    stands = any(run.as_of == as_of for run in await load_runs(db))
    return work != Work.SIMULATE and stands is (work == Work.APPLY)
