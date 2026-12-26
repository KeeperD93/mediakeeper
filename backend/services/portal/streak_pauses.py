"""Pause days: the dates the server was down, which break no day streak.

Saved in the settings table as a JSON list of periods that never overlap, each with its
``start`` and ``end`` day included (ISO dates on the calendar of the instance), and read on
every use, like the time zone: the web process and the background worker are separate.
"""
import json
import logging
from collections.abc import Iterable
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from constants.streak_pauses import (
    FIRST_PAUSE_DAY,
    MAX_PAUSE_DAYS,
    MAX_PAUSE_DAYS_AHEAD,
    ORIGIN_AUTO,
    ORIGIN_MANUAL,
    PAUSE_END_BEFORE_START,
    PAUSE_OUT_OF_RANGE,
    PAUSE_TOO_LONG,
)
from core.errors import CodedError
from models.portal.audit import AdminAuditLog
from models.settings import Setting
from services.instance_time import get_instance_zone, to_local
from services.portal.admin_users_constants import (
    ACTION_SYSTEM_STREAK_PAUSE_ADDED,
    ACTION_SYSTEM_STREAK_PAUSE_REMOVED,
)
from services.settings import get_setting

logger = logging.getLogger("mediakeeper.portal.streak_pauses")

STREAK_PAUSES_KEY = "portal.streak_pauses"
_ONE_DAY = timedelta(days=1)
# One warning per value, not one per read.
_warned_values: set[str] = set()


class PauseRefused(CodedError):
    """The period cannot be saved; ``code`` tells the client why."""


def _span(period: dict) -> tuple[date, date]:
    start, end = date.fromisoformat(period["start"]), date.fromisoformat(period["end"])
    if not FIRST_PAUSE_DAY <= start <= end or (end - start).days >= MAX_PAUSE_DAYS:
        raise ValueError(f"period out of bounds: {start} to {end}")
    return start, end


def _parse(raw: str | None) -> list[dict]:
    """The stored periods. A value with anything unreadable in it holds none."""
    if not raw:
        return []
    try:
        periods = list(json.loads(raw))
        for period in periods:
            _span(period)
    except (ValueError, TypeError, KeyError, RecursionError) as exc:
        if raw not in _warned_values:
            _warned_values.add(raw)
            logger.warning("[STREAK] pause days unreadable, none applied: %s", exc)
        return []
    return periods


def _days(periods: list[dict]) -> frozenset[date]:
    days: set[date] = set()
    for start, end in map(_span, periods):
        days.update(start + timedelta(days=n) for n in range((end - start).days + 1))
    return frozenset(days)


def _contiguous(days: Iterable[date]) -> list[tuple[date, date]]:
    """``days`` as the first and last day of each unbroken run."""
    runs: list[tuple[date, date]] = []
    for day in sorted(days):
        if runs and day - runs[-1][1] == _ONE_DAY:
            runs[-1] = (runs[-1][0], day)
        else:
            runs.append((day, day))
    return runs


def _period(start: date, end: date, origin: str) -> dict:
    return {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "origin": origin,
        "created_at": datetime.now(UTC).isoformat(),
    }


async def load_paused_days(db: AsyncSession) -> frozenset[date]:
    """Every pause day. An unreadable value pauses nothing: the streaks count as without it."""
    return _days(_parse(await get_setting(db, STREAK_PAUSES_KEY)))


async def load_days_paused_once(db: AsyncSession) -> frozenset[date]:
    """Every day the journal knows a pause of: declared, then taken away or lost with a restored backup, or found by
    itself and taken away. A run of days may have rested on it."""
    entries = await db.scalars(select(AdminAuditLog.payload).where(
        AdminAuditLog.action.in_((ACTION_SYSTEM_STREAK_PAUSE_ADDED, ACTION_SYSTEM_STREAK_PAUSE_REMOVED)),
    ))
    return _days([period for payload in entries for key in ("added", "removed") if (period := (payload or {}).get(key))])


async def list_pauses(db: AsyncSession) -> list[dict]:
    """Every period, the latest first."""
    periods = _parse(await get_setting(db, STREAK_PAUSES_KEY))
    return sorted(periods, key=lambda period: period["start"], reverse=True)


async def _locked_row(db: AsyncSession) -> Setting:
    """The row of the periods, locked until the commit: of two writes at once, one would be lost.

    A missing row cannot be locked, so it is created first.
    """
    stmt = select(Setting).where(Setting.key == STREAK_PAUSES_KEY)
    if (await db.execute(stmt)).scalar_one_or_none() is None:
        try:
            async with db.begin_nested():
                db.add(Setting(key=STREAK_PAUSES_KEY, value=""))
                await db.flush()
        except IntegrityError:
            logger.debug("[STREAK] a concurrent first write created the row")
    if db.get_bind().dialect.name != "sqlite":
        stmt = stmt.with_for_update()
    return (await db.execute(stmt.execution_options(populate_existing=True))).scalar_one()


async def add_pause(db: AsyncSession, start: date, end: date) -> tuple[dict, list[dict]]:
    """Declare a pause. Returns it, stretched over the periods it overlaps, and those periods.

    The caller commits, or rolls back on ``PauseRefused``: the row may be locked by then.
    """
    if end < start:
        raise PauseRefused(PAUSE_END_BEFORE_START)
    today = to_local(datetime.now(UTC), await get_instance_zone(db)).date()
    if start < FIRST_PAUSE_DAY or end > today + timedelta(days=MAX_PAUSE_DAYS_AHEAD):
        raise PauseRefused(PAUSE_OUT_OF_RANGE)

    row = await _locked_row(db)
    apart: list[dict] = []
    absorbed: list[dict] = []
    first, last = start, end
    for period in _parse(row.value):
        other_start, other_end = _span(period)
        if other_end < start or other_start > end:
            apart.append(period)
            continue
        absorbed.append(period)
        first, last = min(first, other_start), max(last, other_end)
    if (last - first).days >= MAX_PAUSE_DAYS:
        raise PauseRefused(PAUSE_TOO_LONG)

    added = _period(first, last, ORIGIN_MANUAL)
    row.value = json.dumps([*apart, added])
    return added, absorbed


async def remove_pause(db: AsyncSession, start: date) -> dict | None:
    """Delete the period that starts on ``start``. Returns it, or ``None``. The caller commits."""
    row = await _locked_row(db)
    periods = _parse(row.value)
    removed = next((period for period in periods if _span(period)[0] == start), None)
    if removed is not None:
        row.value = json.dumps([period for period in periods if period is not removed])
    return removed


async def add_detected_pauses(db: AsyncSession, days: Iterable[date]) -> list[dict]:
    """Pause the days the server was found down, but for those already paused. The caller commits."""
    row = await _locked_row(db)
    periods = _parse(row.value)
    # A day before the first one allowed would make the whole list unreadable.
    missing = {day for day in days if day >= FIRST_PAUSE_DAY} - _days(periods)
    added = [_period(start, end, ORIGIN_AUTO) for start, end in _contiguous(missing)]
    if added:
        row.value = json.dumps([*periods, *added])
    return added
