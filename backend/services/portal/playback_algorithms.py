"""Pure-Python algorithms over ``playback_sessions`` for the
``secret_allnight`` and ``secret_no_life`` trophies.

Both checks share the same data dependency as the cross-user overlap
helpers in :mod:`playback_overlap`: a single read of the viewer's own
``PlaybackSession`` rows. All date arithmetic is performed in Python so
the helpers behave identically on SQLite (tests) and PostgreSQL (prod),
and ``OPEN_SESSION_FALLBACK`` is reused so an unclosed session is
treated the same way the rest of the pipeline already does (4h cap from
the collector). The monthly leaderboard of ``secret_king`` lives in
:mod:`playback_king`, the only algorithmic trophy that ranks players
against each other.

Conventions:

* All timestamps are normalised to UTC via :func:`core.datetimes.to_utc` before any
  comparison; naive datetimes are assumed UTC.
* The night of ``secret_allnight`` starts on the clock of the instance
  zone; durations stay real seconds.
* ``PlaybackSession.user_id`` stores the **Emby user_id string**, not
  the MK ``users.id``. Callers resolve the matching Emby IDs upstream
  (the secrets-b module already does this for ``secret_sync``) and pass
  them down via ``emby_user_ids``.
* ``secret_allnight`` allows up to 5-minute gaps between consecutive
  sessions (and a 40-minute cumulative budget across the night) to
  absorb very short pauses (toilet breaks, device handoff) without
  invalidating an otherwise-continuous all-nighter.
"""
from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, date, datetime, time, timedelta, tzinfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.datetimes import to_utc
from models.playback_stats import PlaybackSession
from services.instance_time import to_local
from services.portal.playback_overlap import (
    OPEN_SESSION_FALLBACK,
    _effective_end,
)

__all__ = [
    "OPEN_SESSION_FALLBACK",
    "all_night_chain_in",
    "has_all_night_chain",
    "has_24h_in_48h_window",
    "session_spans",
]


# Tunables for ``secret_allnight``. Kept module-level so the values are
# discoverable from tests and the docstrings above stay authoritative.
ALL_NIGHT_MAX_GAP = timedelta(minutes=5)
ALL_NIGHT_TOTAL_GAP_BUDGET = timedelta(minutes=40)
ALL_NIGHT_WINDOW_START_HOUR = 22  # inclusive (local clock)
ALL_NIGHT_WINDOW_END_HOUR = 6     # inclusive (local clock, on day J+1)

NO_LIFE_WINDOW = timedelta(hours=48)
NO_LIFE_TARGET_SECONDS = 24 * 3600


async def _load_user_sessions(
    db: AsyncSession, emby_user_ids: list[str]
) -> list[tuple[datetime, datetime]]:
    """Return ``[(start_utc, end_utc), ...]`` sorted by start, NULL ends bounded."""
    if not emby_user_ids:
        return []
    rows = (await db.execute(
        select(PlaybackSession.started_at, PlaybackSession.ended_at)
        .where(PlaybackSession.user_id.in_(emby_user_ids))
    )).all()
    return session_spans(rows)


def session_spans(
    rows: Iterable[tuple[datetime | None, datetime | None]],
) -> list[tuple[datetime, datetime]]:
    """``(started_at, ended_at)`` pairs as UTC spans sorted by start; NULL ends bounded."""
    sessions: list[tuple[datetime, datetime]] = []
    for started_at, ended_at in rows:
        start = to_utc(started_at)
        if start is None:
            continue
        end = _effective_end(start, to_utc(ended_at))
        sessions.append((start, end))
    sessions.sort(key=lambda pair: pair[0])
    return sessions


# ── secret_allnight ────────────────────────────────────────────────────


async def has_all_night_chain(
    db: AsyncSession, emby_user_ids: list[str], zone: tzinfo
) -> bool:
    """``True`` iff a continuous chain of sessions covers 22:00 → 06:00 in ``zone``.

    Definition of "chain": consecutive sessions are part of the same chain
    when ``next.start - prev.end <= ALL_NIGHT_MAX_GAP`` AND the cumulative
    gap budget of the chain stays under ``ALL_NIGHT_TOTAL_GAP_BUDGET``.
    The window spans ``[22:00 day J, 06:00 day J+1]`` on the clock of ``zone``
    and a chain is considered to "cover" it iff ``chain_start <= 22:00`` and
    ``chain_end >= 06:00`` for some anchor day ``J`` derived from the chain's
    own time range.
    """
    return all_night_chain_in(await _load_user_sessions(db, emby_user_ids), zone)


def all_night_chain_in(sessions: list[tuple[datetime, datetime]], zone: tzinfo) -> bool:
    """The test of :func:`has_all_night_chain` on spans from :func:`session_spans`."""
    if not sessions:
        return False

    chains: list[tuple[datetime, datetime]] = []
    chain_start, chain_end = sessions[0]
    cumulative_gap = timedelta(0)

    for next_start, next_end in sessions[1:]:
        gap = next_start - chain_end
        if gap < timedelta(0):
            # Overlapping rows (e.g. multi-device): no gap, just extend.
            chain_end = max(chain_end, next_end)
            continue
        if (
            gap <= ALL_NIGHT_MAX_GAP
            and cumulative_gap + gap <= ALL_NIGHT_TOTAL_GAP_BUDGET
        ):
            cumulative_gap += gap
            chain_end = max(chain_end, next_end)
            continue
        chains.append((chain_start, chain_end))
        chain_start, chain_end = next_start, next_end
        cumulative_gap = timedelta(0)
    chains.append((chain_start, chain_end))

    for cs, ce in chains:
        if _chain_covers_all_night(cs, ce, zone):
            return True
    return False


def _clock_moment(day: date, hour: int, zone: tzinfo) -> datetime:
    """``hour`` o'clock of ``day`` on the clock of ``zone``, as a UTC moment."""
    return datetime.combine(day, time(hour), tzinfo=zone).astimezone(UTC)


def _chain_covers_all_night(
    chain_start: datetime, chain_end: datetime, zone: tzinfo
) -> bool:
    """A chain covers an all-nighter iff some anchor day ``J`` exists with
    ``chain_start <= 22:00 of J`` and ``chain_end >= 06:00 of J+1`` in ``zone``.

    The night follows the clock: it is shorter when the clocks go forward and
    longer when they go back. A chain at the edge of the calendar (year 1, from
    an import) has no night around it.
    """
    try:
        # Candidate anchor days range from the day before the local start up to
        # the local end; any anchor outside that interval cannot match.
        day = to_local(chain_start, zone).date() - timedelta(days=1)
        last_day = to_local(chain_end, zone).date()
        while day <= last_day:
            anchor_22 = _clock_moment(day, ALL_NIGHT_WINDOW_START_HOUR, zone)
            anchor_06 = _clock_moment(day + timedelta(days=1), ALL_NIGHT_WINDOW_END_HOUR, zone)
            if chain_start <= anchor_22 and chain_end >= anchor_06:
                return True
            day += timedelta(days=1)
    except OverflowError:
        return False
    return False


# ── secret_no_life ─────────────────────────────────────────────────────


async def has_24h_in_48h_window(
    db: AsyncSession, emby_user_ids: list[str]
) -> bool:
    """``True`` iff some 48h-wide sliding window contains 24h of viewing.

    The window is anchored on each session start and extends forward by
    ``NO_LIFE_WINDOW``; durations of all sessions starting within that
    window are summed. Two-pointer sweep over the time-sorted session
    list keeps the algorithm O(n).
    """
    sessions = await _load_user_sessions(db, emby_user_ids)
    if not sessions:
        return False

    durations = [(start, (end - start).total_seconds()) for start, end in sessions]

    right = 0
    running_total = 0.0
    n = len(durations)
    for left in range(n):
        anchor = durations[left][0]
        if right < left:
            right = left
            running_total = 0.0
        # Advance right pointer as long as right-session start is within window.
        while right < n and durations[right][0] - anchor <= NO_LIFE_WINDOW:
            running_total += durations[right][1]
            right += 1
            if running_total >= NO_LIFE_TARGET_SECONDS:
                return True
        # Slide left pointer: shrink running total by the dropped session.
        running_total -= durations[left][1]
    return False
