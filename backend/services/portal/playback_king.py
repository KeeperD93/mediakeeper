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
* A **N >= 2 distinct active players per month** guard applies: a month with a single
  active player is *skipped* (it does not break the consecutive chain, but it does not
  count toward it either). This mirrors the anti-trivial guard applied to
  ``secret_lonely`` / ``secret_sync`` — a single-player instance must not unlock a
  leaderboard trophy by default.
* Rows are grouped by player, not by Emby id: wherever an id does not answer for one
  player alone, each name on it is a competitor of its own, with its own total, and
  none wins on another's hours. :func:`playback_owner.player_key` draws that line.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Iterable
from datetime import datetime, tzinfo

from core.datetimes import to_utc
from services.instance_time import to_local
from services.portal.playback_algorithms import effective_end
from services.portal.playback_owner import PlayerKey, player_key

__all__ = [
    "KING_REQUIRED_CONSECUTIVE_MONTHS",
    "king_month",
    "king_month_leaders",
    "king_monthly_totals",
]

KING_REQUIRED_CONSECUTIVE_MONTHS = 12
KING_MIN_DISTINCT_PLAYERS_PER_MONTH = 2


def king_monthly_totals(
    rows: Iterable[tuple[str | None, str | None, datetime | None, datetime | None]],
    zone: tzinfo,
    single_holder: Collection[str],
) -> dict[tuple[int, int], dict[PlayerKey, float]]:
    """Seconds watched per player in each month of the calendar of ``zone``.

    ``rows`` carries ``(user_id, lower(user_name), started_at, ended_at)``;
    ``single_holder`` comes from :func:`playback_owner.single_holder_ids`.
    """
    monthly_totals: dict[tuple[int, int], dict[PlayerKey, float]] = defaultdict(dict)
    for user_id, lowered_name, started_at, ended_at in rows:
        if user_id is None:
            continue
        start = to_utc(started_at)
        if start is None:
            continue
        end = effective_end(start, to_utc(ended_at))
        local_start = to_local(start, zone)
        bucket = (local_start.year, local_start.month)
        seconds = (end - start).total_seconds()
        key = player_key(user_id, lowered_name or "", single_holder)
        monthly_totals[bucket][key] = monthly_totals[bucket].get(key, 0.0) + seconds
    return monthly_totals


def king_month_leaders(
    monthly_totals: dict[tuple[int, int], dict[PlayerKey, float]],
) -> dict[tuple[int, int], PlayerKey | None]:
    """The strict #1 of each qualifying month; ``None`` when the top is tied."""
    leaders: dict[tuple[int, int], PlayerKey | None] = {}
    for ym, per_player in monthly_totals.items():
        if len(per_player) < KING_MIN_DISTINCT_PLAYERS_PER_MONTH:
            continue
        ranked = sorted(per_player.items(), key=lambda kv: kv[1], reverse=True)
        top_player, top_seconds = ranked[0]
        leaders[ym] = top_player if top_seconds > ranked[1][1] else None
    return leaders


def king_month(
    leaders: dict[tuple[int, int], PlayerKey | None], own_keys: Iterable[PlayerKey],
) -> tuple[int, int] | None:
    """The month that completes twelve qualifying ones in a row led by ``own_keys``, if any.

    A month that does not qualify is absent from ``leaders``: it neither counts nor breaks the
    run. A tie or another leader resets it.
    """
    observed = set(own_keys)
    streak = 0
    for month in sorted(leaders):
        streak = streak + 1 if leaders[month] in observed else 0
        if streak >= KING_REQUIRED_CONSECUTIVE_MONTHS:
            return month
    return None
