"""Pure-Python algorithms over the plays of one player, for the
``secret_allnight`` and ``secret_no_life`` trophies.

All date arithmetic is performed in Python so the helpers behave
identically on SQLite (tests) and PostgreSQL (prod). The monthly
leaderboard of ``secret_king`` lives in :mod:`playback_king`, the only
algorithmic trophy that ranks players against each other.

Conventions:

* All timestamps are normalised to UTC via :func:`core.datetimes.to_utc` before any
  comparison; naive datetimes are assumed UTC.
* The night of ``secret_allnight`` starts on the clock of the instance
  zone; durations stay real seconds.
* A play whose end is unknown (still active or never closed by the
  collector) is treated as if it ran for ``OPEN_SESSION_FALLBACK`` — the
  same 4h cap the collector itself uses to reap orphaned rows.
* ``secret_allnight`` allows up to 5-minute gaps between consecutive
  sessions (and a 40-minute cumulative budget across the night) to
  absorb very short pauses (toilet breaks, device handoff) without
  invalidating an otherwise-continuous all-nighter.
"""
from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, date, datetime, time, timedelta, tzinfo

from core.datetimes import to_utc
from services.instance_time import to_local

__all__ = [
    "NO_LIFE_WINDOW",
    "OPEN_SESSION_FALLBACK",
    "all_night_end",
    "day_in_two_days_end",
    "effective_end",
    "session_spans",
]

OPEN_SESSION_FALLBACK = timedelta(hours=4)

# Tunables for ``secret_allnight``. Kept module-level so the values are
# discoverable from tests and the docstrings above stay authoritative.
ALL_NIGHT_MAX_GAP = timedelta(minutes=5)
ALL_NIGHT_TOTAL_GAP_BUDGET = timedelta(minutes=40)
ALL_NIGHT_WINDOW_START_HOUR = 22  # inclusive (local clock)
ALL_NIGHT_WINDOW_END_HOUR = 6     # inclusive (local clock, on day J+1)

NO_LIFE_WINDOW = timedelta(hours=48)
NO_LIFE_TARGET_SECONDS = 24 * 3600


def effective_end(started_at: datetime, ended_at: datetime | None) -> datetime:
    """Closed sessions use ``ended_at``; open ones get a bounded fallback."""
    return ended_at if ended_at is not None else started_at + OPEN_SESSION_FALLBACK


def session_spans(
    rows: Iterable[tuple[datetime | None, datetime | None]],
) -> list[tuple[datetime, datetime]]:
    """``(started_at, ended_at)`` pairs as UTC spans sorted by start; NULL ends bounded."""
    sessions: list[tuple[datetime, datetime]] = []
    for started_at, ended_at in rows:
        start = to_utc(started_at)
        if start is None:
            continue
        end = effective_end(start, to_utc(ended_at))
        sessions.append((start, end))
    sessions.sort(key=lambda pair: pair[0])
    return sessions


def all_night_end(sessions: list[tuple[datetime, datetime]], zone: tzinfo) -> datetime | None:
    """The end of the first night a chain of sessions covers, 22:00 → 06:00 in ``zone``.

    Definition of "chain": consecutive sessions are part of the same chain
    when ``next.start - prev.end <= ALL_NIGHT_MAX_GAP`` AND the cumulative
    gap budget of the chain stays under ``ALL_NIGHT_TOTAL_GAP_BUDGET``.
    ``sessions`` come from :func:`session_spans`.
    """
    if not sessions:
        return None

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
        if night := _night_covered(chain_start, chain_end, zone):
            return night
        chain_start, chain_end = next_start, next_end
        cumulative_gap = timedelta(0)
    return _night_covered(chain_start, chain_end, zone)


def _clock_moment(day: date, hour: int, zone: tzinfo) -> datetime:
    """``hour`` o'clock of ``day`` on the clock of ``zone``, as a UTC moment."""
    return datetime.combine(day, time(hour), tzinfo=zone).astimezone(UTC)


def _night_covered(
    chain_start: datetime, chain_end: datetime, zone: tzinfo
) -> datetime | None:
    """06:00 of the first day ``J+1`` such that ``chain_start <= 22:00 of J`` and
    ``chain_end >= 06:00 of J+1`` in ``zone``; ``None`` when no night fits in the chain.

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
                return anchor_06
            day += timedelta(days=1)
    except OverflowError:
        return None
    return None


def day_in_two_days_end(sessions: list[tuple[datetime, datetime]]) -> datetime | None:
    """The end of the session that first brings a 48h window to 24h of viewing.

    The window is anchored on each session start and extends forward by
    ``NO_LIFE_WINDOW``; durations of all sessions starting within that
    window are summed. Two-pointer sweep over the time-sorted ``sessions``
    of :func:`session_spans`, so the algorithm stays O(n).
    """
    right = 0
    running_total = 0.0
    for anchor, anchor_end in sessions:
        # Advance right pointer as long as its session starts within the window.
        while right < len(sessions) and sessions[right][0] - anchor <= NO_LIFE_WINDOW:
            start, end = sessions[right]
            running_total += (end - start).total_seconds()
            right += 1
            if running_total >= NO_LIFE_TARGET_SECONDS:
                return end
        # Slide the anchor: shrink running total by the dropped session.
        running_total -= (anchor_end - anchor).total_seconds()
    return None
