"""Helpers BDD for le scheduler : creation, loading, statut d'execution."""
import logging
from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from models.scheduler_task import SchedulerTask, TaskStatus

from ._tasks import TASK_DEFINITIONS, held_back

logger = logging.getLogger("mediakeeper.scheduler")


async def _ensure_tasks_exist(db: AsyncSession) -> None:
    """Insert missing tasks and purge rows whose key was removed from
    ``TASK_DEFINITIONS`` (e.g. renamed without an Alembic migration).
    Without the purge the orphan row keeps surfacing in the admin UI
    and any ``/run`` call returns 404 because the handler is gone.

    A held back task also forgets the click its row may have been copied with:
    nobody asked this instance for it."""
    existing = (await db.execute(select(SchedulerTask))).scalars().all()
    existing_by_key = {row.key: row for row in existing}

    for key in list(existing_by_key):
        if key not in TASK_DEFINITIONS:
            logger.info(
                "[scheduler] Removing orphan task row: %s (orphan, no longer in TASK_DEFINITIONS)",
                key,
            )
            await db.delete(existing_by_key[key])
        elif held_back(key):
            existing_by_key[key].force_run_requested_at = None

    for key, defn in TASK_DEFINITIONS.items():
        if key not in existing_by_key:
            db.add(SchedulerTask(
                key          = key,
                label        = defn["label"],
                enabled      = defn["default_on"],
                interval_sec = defn["default_sec"],
            ))
    await db.commit()


async def forget_interrupted_runs(db: AsyncSession) -> None:
    """Clear the runs a stop cut short, or a copy of the database brought along:
    their row would refuse every new launch, and a task switched off would never
    leave that state.

    To be called as the process that runs the tasks starts, before its scheduler:
    a scheduler restarted later in the same process may still have runs going.
    """
    await db.execute(
        update(SchedulerTask)
        .where(SchedulerTask.last_status == TaskStatus.RUNNING.value)
        .values(last_status=None)
    )
    await db.commit()


async def _load_tasks(db: AsyncSession) -> dict[str, dict]:
    """Charge la config des tasks from la BDD."""
    result = await db.execute(select(SchedulerTask))
    rows = result.scalars().all()
    return {r.key: {"enabled": r.enabled, "interval_sec": r.interval_sec} for r in rows}


async def _mark_running(db: AsyncSession, key: str) -> None:
    row = (await db.execute(select(SchedulerTask).where(SchedulerTask.key == key))).scalar_one_or_none()
    if row:
        row.last_status = TaskStatus.RUNNING.value
        row.last_run    = datetime.now(timezone.utc)
        await db.commit()


async def _mark_done(db: AsyncSession, key: str, error: str | None = None) -> None:
    row = (await db.execute(select(SchedulerTask).where(SchedulerTask.key == key))).scalar_one_or_none()
    if row:
        row.last_status = TaskStatus.ERROR.value if error else TaskStatus.OK.value
        row.last_error  = error
        row.run_count   = (row.run_count or 0) + 1
        await db.commit()
