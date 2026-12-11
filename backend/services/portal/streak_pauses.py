"""Pause days: the dates the server was down, which break no day streak.

Saved in the settings table as a JSON list of periods, each with its ``start`` and ``end``
day included (ISO dates on the calendar of the instance), and read on every use, like the
time zone: the web process and the background worker are separate.
"""
import json
import logging
from datetime import date, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from services.settings import get_setting

logger = logging.getLogger("mediakeeper.portal.streak_pauses")

STREAK_PAUSES_KEY = "portal.streak_pauses"


def _days(periods: list[dict]) -> frozenset[date]:
    days: set[date] = set()
    for period in periods:
        start, end = date.fromisoformat(period["start"]), date.fromisoformat(period["end"])
        days.update(start + timedelta(days=n) for n in range((end - start).days + 1))
    return frozenset(days)


async def load_paused_days(db: AsyncSession) -> frozenset[date]:
    """Every pause day. An unreadable value pauses nothing: the streaks count as without it."""
    raw = await get_setting(db, STREAK_PAUSES_KEY)
    if not raw:
        return frozenset()
    try:
        return _days(json.loads(raw))
    except (ValueError, TypeError, KeyError, RecursionError) as exc:
        logger.warning("[STREAK] pause days unreadable, none applied: %s", exc)
        return frozenset()
