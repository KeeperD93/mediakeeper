"""How far each running task is.

A task tells it in the process that runs it, and the screen is answered by another one
(``MK_SEPARATE_BACKGROUND_WORKER``): it goes through the database, once a second at most.
"""
import asyncio
import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from services.settings import get_setting, set_setting

logger = logging.getLogger("mediakeeper.scheduler")

PROGRESS_KEY = "scheduler.progress"
SECONDS_BETWEEN_WRITES = 1.0

_progress: dict[str, dict] = {}


def update_progress(task_key: str, current: int, total: int, label: str = "") -> None:
    """Called by the task as it goes."""
    _progress[task_key] = {"current": current, "total": total, "label": label}


@asynccontextmanager
async def progress_shown(engine: AsyncEngine, task_key: str) -> AsyncIterator[None]:
    """What the task tells in the block reaches the screen, and leaves it with the task."""
    over = asyncio.Event()
    writer = asyncio.create_task(_write_as_it_moves(engine, over))
    try:
        yield
    finally:
        _progress.pop(task_key, None)
        over.set()
        await writer


async def _write_as_it_moves(engine: AsyncEngine, over: asyncio.Event) -> None:
    told: dict[str, dict] = {}
    while not over.is_set():
        with suppress(TimeoutError):
            await asyncio.wait_for(over.wait(), SECONDS_BETWEEN_WRITES)
        now = {key: progress for key, progress in _progress.items() if progress["total"]}
        if now == told:
            continue
        told = now
        try:
            async with AsyncSession(engine) as db:
                await set_setting(db, PROGRESS_KEY, json.dumps(now))
        except Exception as exc:  # A bar on a screen: never worth the task itself.
            logger.warning("[scheduler] progress not written: %s", exc)


async def load_progress(db: AsyncSession) -> dict[str, dict]:
    """Task -> how far it is. One that a stop cut short is still there: believe those that run."""
    try:
        stored = json.loads(await get_setting(db, PROGRESS_KEY) or "{}")
    except ValueError:
        return {}
    return stored if isinstance(stored, dict) else {}
