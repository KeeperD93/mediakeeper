"""The value a check pass would store for a trophy of the hour, on one clock, for one player.

Same rules as the pass, read on the plays it would read, with nothing written: the local
clock rules, the day streak, the gourmet, the lonely new year, the all-nighter, the king,
Competitor.
"""
from dataclasses import dataclass
from datetime import UTC, date, datetime

from sqlalchemy import ColumnElement
from sqlalchemy.ext.asyncio import AsyncSession

from models.playback_stats import PlaybackSession
from services.instance_time import to_local
from services.portal.achievements_checks_local_time import (
    LONELY,
    START_DAY_STREAKS,
    STREAK,
    _is_lonely,
)
from services.portal.achievements_checks_progression import COMPETITOR_POSITIONS
from services.portal.achievements_local_time import (
    GOURMET,
    LOCAL_TIME_RULES,
    LocalPlay,
    gourmet,
    local_plays,
    new_year_rows,
)
from services.portal.play_streak import current_streak, longest_streak
from services.portal.playback_algorithms import all_night_chain_in
from services.portal.playback_king import (
    KING_REQUIRED_CONSECUTIVE_MONTHS,
    holds_12_consecutive_top1_months,
)
from services.portal.playback_overlap import someone_else_has_played
from services.portal.playback_owner import PlayerKey
from services.portal.watch_days import watch_days

from ._context import AchievementInfo, Context, Side, is_imported

_ALLNIGHT = "secret_allnight"
_KING = "secret_king"
_COMPETITOR_LIMITS = dict(COMPETITOR_POSITIONS)
HOUR_CONDITIONS = frozenset({
    *LOCAL_TIME_RULES, STREAK, GOURMET, LONELY, _ALLNIGHT, _KING, *_COMPETITOR_LIMITS,
})


@dataclass(frozen=True)
class PlayerPlays:
    user_id: int
    # The WHERE clause naming this player's rows, ``None`` when no account matches.
    played: ColumnElement[bool] | None
    rows: list[PlaybackSession]
    spans: list[tuple[datetime, datetime]]
    native_spans: list[tuple[datetime, datetime]]
    keys: set[PlayerKey]


class Judge:
    """``native`` drops the imported history: a removal it changes rests on that history."""

    def __init__(self, db: AsyncSession, ctx: Context, plays: PlayerPlays) -> None:
        self._db = db
        self._ctx = ctx
        self._plays = plays
        self._local: dict[tuple[int, bool], list[LocalPlay]] = {}
        self._days: dict[tuple[int, bool, bool], set[date]] = {}

    def _rows(self, native: bool) -> list[PlaybackSession]:
        rows = self._plays.rows
        return [row for row in rows if not is_imported(row.session_key)] if native else rows

    def _paused(self, side: Side) -> frozenset[date]:
        """Pause days on the zone only: on UTC, they could only take a trophy back."""
        return self._ctx.paused if side is self._ctx.local else frozenset()

    def _local_plays(self, side: Side, native: bool) -> list[LocalPlay]:
        key = (id(side), native)
        if key not in self._local:
            self._local[key] = local_plays(self._rows(native), side.zone)
        return self._local[key]

    def _streak(self, ach: AchievementInfo, side: Side, native: bool, *, started: bool) -> int:
        """The day streak on the start days of the plays, or on the days watched."""
        key = (id(side), native, started)
        if key not in self._days:
            self._days[key] = (
                {play.at.date() for play in self._local_plays(side, native)} if started
                # Generous: in a zone off by half an hour, an hour across midnight never costs a day.
                else watch_days(self._rows(native), side.zone, generous=True)
            )
        days = self._days[key]
        paused = self._paused(side)
        today = to_local(datetime.now(UTC), side.zone).date()
        longest = longest_streak((day for day in days if day <= today), paused)
        return longest if longest >= ach.threshold else current_streak(days, today, paused)

    async def value(self, ach: AchievementInfo, side: Side, *, native: bool = False) -> int:
        condition = ach.condition_type
        if condition in _COMPETITOR_LIMITS:
            limit = _COMPETITOR_LIMITS[condition]
            return sum(rank <= limit for rank in side.competitor_ranks.get(self._plays.user_id, []))
        if condition == _KING:
            leaders = self._ctx.king_leaders_native if native else side.king_leaders
            held = bool(self._plays.keys) and (
                await someone_else_has_played(self._db, self._plays.played)
                and holds_12_consecutive_top1_months(leaders, self._plays.keys)
            )
            return KING_REQUIRED_CONSECUTIVE_MONTHS if held else 0
        if condition == _ALLNIGHT:
            spans = self._plays.native_spans if native else self._plays.spans
            return int(all_night_chain_in(spans, side.zone))
        if condition == STREAK:
            if ach.id in START_DAY_STREAKS:
                return self._streak(ach, side, native, started=True)
            # Regular moved from start days to days watched: on each clock, a tier either
            # rule holds counts as held.
            return max(
                self._streak(ach, side, native, started=False),
                self._streak(ach, side, native, started=True),
            )

        plays = self._local_plays(side, native)
        if condition == GOURMET:
            return gourmet(plays, self._paused(side))
        if condition in LOCAL_TIME_RULES:
            return LOCAL_TIME_RULES[condition](plays)
        if condition == LONELY:
            return int(await _is_lonely(self._db, self._plays.played, new_year_rows(plays)))
        raise ValueError(f"not a trophy of the hour: {condition}")
