"""The daily task: what has waited long enough goes, as long as a version kept still stands for it."""
import logging
import time
from collections.abc import Mapping
from functools import partial

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.duplicate_trash import (
    DELETED,
    TASK_HELD,
    TASK_KEY,
    TASK_OFF,
    TASK_SLOW,
)
from core.database import release_connection
from models.scheduler_task import SchedulerTask
from services.media_manager import load_categories

from ._cards import is_replaced
from ._disks import ask
from ._folders import ANSWER_TIMEOUT_S, ask_each, still_there, trash_in
from ._gestures import erase
from ._history import remember
from ._settings import chosen_days
from ._sweep import Due, count_a_day
from ._trash import media_folders

logger = logging.getLogger("mediakeeper.duplicates")

# A disk at rest may take longer to wake than a page waits. This task is often what wakes it, every day anew.
WAKE_TIMEOUT_S = 120
# Eighty gigabytes may take a while to leave a slow disk, and the other tasks wait meanwhile.
ERASE_TIMEOUT_S = 600
A_DAY_S = 86400


async def empty_trash(db: AsyncSession) -> None:
    await load_categories(db)  # the folders as they are today: this program keeps those of its start
    days = await chosen_days(db)
    await release_connection(db)
    due = await ask_each(media_folders(), _count, days, time.time(), patience=WAKE_TIMEOUT_S)
    for folder, found in due.items():
        for one in found or ():
            # Nothing stands for it any more: it may be the last one, and only goes by hand.
            if not await _has_its_version(one, due):
                continue
            # Should its disk stop here for longer, the version kept may have gone when it wakes.
            work = partial(erase, by_hand=False, until=time.monotonic() + WAKE_TIMEOUT_S)
            try:
                done = await ask(folder, work, one.trash, one.entry_id, seconds=ERASE_TIMEOUT_S)
            except TimeoutError:
                logger.warning("[DUPLICATES] The disk of %r stopped answering, its trash waits for tomorrow", folder)
                break
            if isinstance(done, str):
                continue  # told in the log already
            logger.info("[DUPLICATES] Gone from the trash, its days are over: %r", done.name)
            await remember(db, DELETED, done)


async def _has_its_version(one: Due, answers: Mapping[str, object]) -> bool:
    """Asked for each, just before it goes: a version kept may leave while the others do."""
    if one.kept is None:
        return True  # nothing of it is left but its card
    asked = time.monotonic()
    there, _ = await still_there(one.kept, answers, patience=WAKE_TIMEOUT_S)
    if time.monotonic() - asked > ANSWER_TIMEOUT_S:
        # What the quick disks said is as old as the slowest answer, and that one is quick now.
        there, _ = await still_there(one.kept, answers, patience=WAKE_TIMEOUT_S)
    return is_replaced(one.kept, one.every, there)


def _count(folder: str, days: int | None, now: float) -> list[Due]:
    trash = trash_in(folder)
    return count_a_day(trash, days, now) if trash else []


async def why_it_does_not_empty(db: AsyncSession) -> str | None:
    """What keeps the days from being counted one by one, ``None`` when nothing does."""
    from services.scheduler import held_back

    row = (await db.execute(
        select(SchedulerTask.enabled, SchedulerTask.interval_sec).where(SchedulerTask.key == TASK_KEY),
    )).one_or_none()
    if held_back(TASK_KEY):
        return TASK_HELD
    if row is None:
        return None  # a program of the background work has not started since the update
    return TASK_OFF if not row.enabled else TASK_SLOW if row.interval_sec > A_DAY_S else None
