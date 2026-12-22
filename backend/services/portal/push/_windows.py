"""The first message of a situation leaves at once and opens a window; the next ones for
the same reader wait for its end, and leave as one.

A window lives in the database, not in memory: the web server and the background worker
both send, and a restart in the middle of one must not lose what it holds. It keeps the
number of each line that waits, and not only its hours: what may leave this instance is
settled as a line is written, which the bell does not tell afterwards.
"""
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from sqlalchemy import ColumnElement, select, tuple_
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from constants.notification_timing import GROUP_LATE_AT_MOST, GROUP_WINDOW
from core.datetimes import assume_utc
from models.portal.push_window import PushWindow


class Line(Protocol):
    """A line of the bell on its way to the devices of its reader."""

    user_id: int
    kind: str
    row_id: int | None


@dataclass(frozen=True, slots=True)
class Group:
    """What a window held when it was emptied."""

    user_id: int
    kind: str
    closes_at: datetime
    waiting: list[int]


async def _hold(
    db: AsyncSession, keys: set[tuple[int, str]], now: datetime,
) -> dict[tuple[int, str], PushWindow]:
    """The windows of these readers and situations, locked until the commit. One that
    never was is born closed."""
    insert = pg_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    # In order, for two batches at once never to wait for each other.
    born = [{"user_id": user, "kind": kind, "closes_at": now} for user, kind in sorted(keys)]
    await db.execute(
        insert(PushWindow).values(born).on_conflict_do_nothing(index_elements=["user_id", "kind"])
    )
    rows = await db.scalars(
        select(PushWindow)
        .where(tuple_(PushWindow.user_id, PushWindow.kind).in_(keys))
        .order_by(PushWindow.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return {(window.user_id, window.kind): window for window in rows}


async def admit[L: Line](
    db: AsyncSession, lines: Iterable[L], now: datetime,
) -> tuple[list[L], dict[datetime, list[int]]]:
    """Of these lines, those that leave now; and the windows somebody must come back to,
    by their end, the others being awaited already. The caller commits."""
    lines = list(lines)
    if not lines:
        return [], {}
    windows = await _hold(db, {(line.user_id, line.kind) for line in lines}, now)
    leaving: list[L] = []
    to_close: defaultdict[datetime, list[int]] = defaultdict(list)
    for line in lines:
        window = windows[line.user_id, line.kind]
        closes_at = assume_utc(window.closes_at)
        over = closes_at <= now
        if over and (not window.waiting or closes_at <= now - GROUP_LATE_AT_MOST):
            window.closes_at, window.waiting = now + GROUP_WINDOW, None
            leaving.append(line)
            continue
        # Over with lines still in it, it lost whoever was to close it.
        if over or not window.waiting:
            to_close[closes_at].append(window.id)
        window.waiting = [*(window.waiting or []), line.row_id]
    return leaving, to_close


async def take(db: AsyncSession, *which: ColumnElement[bool]) -> list[Group]:
    """Empty the windows that answer to ``which`` and hold something. Whoever asks for
    the same ones next finds nothing: what they held leaves once. The caller commits."""
    rows = await db.scalars(
        select(PushWindow)
        .where(PushWindow.waiting.is_not(None), *which)
        .order_by(PushWindow.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    groups = []
    for window in rows:
        groups.append(
            Group(window.user_id, window.kind, assume_utc(window.closes_at), window.waiting)
        )
        window.waiting = None
    return groups


def left_behind(now: datetime) -> tuple[ColumnElement[bool], ...]:
    """The windows a restart kept from being closed, and still worth it."""
    return PushWindow.closes_at <= now, PushWindow.closes_at > now - GROUP_LATE_AT_MOST
