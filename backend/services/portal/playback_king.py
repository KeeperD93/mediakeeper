"""The ``secret_king`` trophy: twelve months in a row as the strict #1 of the instance.

The monthly leaderboard it reads is built here rather than in
:mod:`services.portal.playback_algorithms`: the two other algorithmic trophies only
ever look at the viewer's own rows, where this one has to rank every player against
each other. All date arithmetic is performed in Python so the helpers behave
identically on SQLite (tests) and PostgreSQL (prod), and ``OPEN_SESSION_FALLBACK``
is reused so an unclosed session is treated the same way the rest of the pipeline
already does (4h cap from the collector).

Conventions:

* All timestamps are normalised to UTC via :func:`core.datetimes.to_utc` before any
  comparison; naive datetimes are assumed UTC.
* The months start on the clock of the instance zone; durations stay real seconds.
* A **N >= 2 distinct active users per month** guard applies: a month with a single
  active user is *skipped* (it does not break the consecutive chain, but it does not
  count toward it either). This mirrors the anti-trivial guard applied to
  ``secret_lonely`` / ``secret_sync`` — a single-user instance must not unlock a
  leaderboard trophy by default.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from datetime import datetime, tzinfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.datetimes import to_utc
from models.playback_stats import PlaybackSession
from services.instance_time import to_local
from services.portal.playback_overlap import _effective_end

__all__ = [
    "has_12_consecutive_top1_months",
    "holds_12_consecutive_top1_months",
    "king_month_leaders",
    "king_monthly_totals",
]

KING_REQUIRED_CONSECUTIVE_MONTHS = 12
KING_MIN_DISTINCT_USERS_PER_MONTH = 2


async def has_12_consecutive_top1_months(
    db: AsyncSession, emby_user_ids: list[str], zone: tzinfo
) -> bool:
    """``True`` iff the observed user holds the monthly #1 spot for at
    least 12 consecutive *qualifying* months of the calendar of ``zone``.

    A month qualifies iff ``>= 2`` distinct Emby users have at least one
    session starting in that month (anti-trivial guard). Months that do
    not qualify are skipped — they neither count toward nor break the
    consecutive chain. A qualifying month where the strict #1 is in
    ``emby_user_ids`` adds 1 to the running streak; a qualifying month
    where it is not breaks the streak back to 0. Ties at the top are not
    counted as #1 (the trophy demands a strict win).
    """
    if not emby_user_ids:
        return False

    rows = (await db.execute(
        select(PlaybackSession.user_id, PlaybackSession.started_at, PlaybackSession.ended_at)
    )).all()
    leaders = king_month_leaders(king_monthly_totals(rows, zone))
    return holds_12_consecutive_top1_months(leaders, emby_user_ids)


def king_monthly_totals(
    rows: Iterable[tuple[str | None, datetime | None, datetime | None]], zone: tzinfo,
) -> dict[tuple[int, int], dict[str, float]]:
    """Seconds watched per Emby user in each month of the calendar of ``zone``."""
    monthly_totals: dict[tuple[int, int], dict[str, float]] = defaultdict(dict)
    for user_id, started_at, ended_at in rows:
        if user_id is None:
            continue
        start = to_utc(started_at)
        if start is None:
            continue
        end = _effective_end(start, to_utc(ended_at))
        local_start = to_local(start, zone)
        bucket = (local_start.year, local_start.month)
        seconds = (end - start).total_seconds()
        monthly_totals[bucket][user_id] = monthly_totals[bucket].get(user_id, 0.0) + seconds
    return monthly_totals


def king_month_leaders(
    monthly_totals: dict[tuple[int, int], dict[str, float]],
) -> dict[tuple[int, int], str | None]:
    """The strict #1 of each qualifying month; ``None`` when the top is tied."""
    leaders: dict[tuple[int, int], str | None] = {}
    for ym, per_user in monthly_totals.items():
        if len(per_user) < KING_MIN_DISTINCT_USERS_PER_MONTH:
            continue
        ranked = sorted(per_user.items(), key=lambda kv: kv[1], reverse=True)
        top_user, top_seconds = ranked[0]
        leaders[ym] = top_user if top_seconds > ranked[1][1] else None
    return leaders


def holds_12_consecutive_top1_months(
    leaders: dict[tuple[int, int], str | None], emby_user_ids: Iterable[str],
) -> bool:
    """Whether ``emby_user_ids`` lead 12 qualifying months in a row; a tie or another leader resets."""
    observed = set(emby_user_ids)
    streak = 0
    for ym in sorted(leaders):
        streak = streak + 1 if leaders[ym] in observed else 0
        if streak >= KING_REQUIRED_CONSECUTIVE_MONTHS:
            return True
    return False
