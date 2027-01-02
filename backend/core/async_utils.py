"""Async helpers shared across the backend."""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Coroutine, Iterable
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

_default_logger = logging.getLogger("mediakeeper.background")

# The event loop only keeps a weak reference to a task: one that nothing else
# holds can be collected halfway through.
_running: set[asyncio.Task] = set()


def safe_create_task(
    coro: Coroutine[Any, Any, Any],
    *,
    name: str | None = None,
    logger: logging.Logger | None = None,
) -> asyncio.Task:
    """Schedule a fire-and-forget coroutine and log any exception it raises.

    A bare ``asyncio.create_task(coro)`` swallows unhandled exceptions
    silently (``RuntimeWarning: coroutine ... was never awaited``). This
    wrapper attaches a ``done_callback`` that reports unhandled
    exceptions via the standard logger so background failures do not
    disappear.

    Returns the task so callers that need to track it (cancel, await,
    expose status) keep the same handle as before.
    """
    task = asyncio.create_task(coro, name=name)
    _running.add(task)
    log = logger or _default_logger

    def _finish(t: asyncio.Task) -> None:
        _running.discard(t)
        if t.cancelled():
            return
        exc = t.exception()
        if exc is not None:
            log.exception(
                "Background task %r failed: %s",
                t.get_name(),
                exc,
            )

    task.add_done_callback(_finish)
    return task


async def each_in_turn[T](
    db: AsyncSession, steps: Iterable[tuple[str, Callable[[AsyncSession], Awaitable[T]]]],
) -> dict[str, T]:
    """Give every step its turn on a clean session, whatever became of the one before: one that fails
    each time would otherwise hold the next ones back for good. What they returned, by name; the first
    error is raised once they all had their turn. Ids rather than rows in the steps: a rollback
    expires what was loaded."""
    done: dict[str, T] = {}
    first: Exception | None = None
    for name, step in steps:
        try:
            done[name] = await step(db)
        except Exception as exc:
            _default_logger.error("%s failed, the next ones go on: %r", name, exc)
            first = first or exc
            await db.rollback()
    if first:
        raise first
    return done
