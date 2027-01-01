"""Works the plan out beside the server: minutes of calculation, that every page would wait for."""
import asyncio
from collections.abc import Callable, Collection
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from core.database import engine_apart

from ._plan import Plan, plan_all


async def plan_apart(
    as_of: datetime | None = None, *, keep: Collection[tuple[int, str]] = (),
    progress: Callable[[int, int], None] = lambda done, total: None,
) -> Plan:
    """The same as ``plan_all``, in a thread that has a loop and a connection of its own. ``progress`` is
    called from there."""
    async def work() -> Plan:
        # A transaction again, that the connections held for long do without.
        engine = engine_apart.execution_options(isolation_level="READ COMMITTED")
        async with AsyncSession(engine, expire_on_commit=False) as db:
            return await plan_all(db, as_of, keep=keep, progress=progress)

    return await asyncio.to_thread(lambda: asyncio.run(work()))
