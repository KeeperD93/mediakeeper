"""The value a check would store for a trophy of the hour, on one clock, for one player.

Same rules as the check, read on the plays it would read, with nothing written: the local
clock rules, the day streak, the gourmet, the lonely new year, the all-nighter, the king,
Competitor.
"""
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime

from services.instance_time import to_local
from services.portal.play_streak import current_streak, longest_streak
from services.portal.playback_king import (
    KING_REQUIRED_CONSECUTIVE_MONTHS,
    king_month,
)
from services.portal.playback_owner import PlayerKey
from services.portal.trophy_rules import (
    COMPETITOR_POSITIONS,
    RULES,
    Others,
    Play,
    Player,
    on_clock,
)
from services.portal.watch_days import watch_days

from ._context import AchievementInfo, Context, Side

_STREAK = "streak_days"
_KING = "secret_king"
# The one streak that counts the days a play started on.
_FAITHFUL = "secret_dedication"
HOUR_CONDITIONS = frozenset({
    "night_watch", "marathon_hours", "weekend_plays", "speed_runner", "binge_session",
    "secret_early_bird", "secret_newyear", "secret_friday13", "secret_halloween",
    "secret_valentine", "secret_easter", "secret_christmas", "secret_indecisive",
    "secret_summer", "secret_ghost", "secret_countdown", "secret_sunday", "secret_butterfly",
    "secret_triple", "secret_gourmet", "secret_lonely", "secret_allnight",
    _STREAK, _KING, *COMPETITOR_POSITIONS,
})


@dataclass(frozen=True)
class PlayerPlays:
    # The titles the admin left out are only in ``every_play``.
    plays: Sequence[Play] = ()
    every_play: Sequence[Play] = ()
    others: Others = Others()
    keys: frozenset[PlayerKey] = frozenset()


class Judge:
    """``native`` drops the imported history: a removal it changes rests on that history."""

    def __init__(self, ctx: Context, user_id: int, plays: PlayerPlays) -> None:
        self._ctx = ctx
        self._user_id = user_id
        self._plays = plays
        self._players: dict[tuple[int, bool], Player] = {}
        self._days: dict[tuple[int, bool, bool], set[date]] = {}

    def _player(self, side: Side, native: bool) -> Player:
        key = (id(side), native)
        if key not in self._players:
            plays, every_play = (
                on_clock((play for play in kept if not (native and play.imported)), side.zone)
                for kept in (self._plays.plays, self._plays.every_play)
            )
            self._players[key] = Player(
                now=datetime.now(UTC), zone=side.zone, plays=plays, every_play=every_play,
                paused_days=self._paused(side), others=self._plays.others,
            )
        return self._players[key]

    def _paused(self, side: Side) -> frozenset[date]:
        """Pause days on the zone only: on UTC, they could only take a trophy back."""
        return self._ctx.paused if side is self._ctx.local else frozenset()

    def _streak(self, ach: AchievementInfo, side: Side, native: bool, *, started: bool) -> int:
        """The day streak on the start days of the plays, or on the days watched."""
        key = (id(side), native, started)
        if key not in self._days:
            player = self._player(side, native)
            self._days[key] = (
                set(player.days) if started
                # Generous: in a zone off by half an hour, an hour across midnight never costs a day.
                else watch_days(player.plays, side.zone, generous=True)
            )
        days = self._days[key]
        paused = self._paused(side)
        today = to_local(datetime.now(UTC), side.zone).date()
        longest = longest_streak((day for day in days if day <= today), paused)
        return longest if longest >= ach.threshold else current_streak(days, today, paused)

    def value(self, ach: AchievementInfo, side: Side, *, native: bool = False) -> int:
        condition = ach.condition_type
        if condition not in HOUR_CONDITIONS:
            raise ValueError(f"not a trophy of the hour: {condition}")
        if condition in COMPETITOR_POSITIONS:
            limit = COMPETITOR_POSITIONS[condition]
            return sum(rank <= limit for rank in side.competitor_ranks.get(self._user_id, []))
        if condition == _KING:
            leaders = self._ctx.king_leaders_native if native else side.king_leaders
            held = self._plays.others.plays and king_month(leaders, self._plays.keys)
            return KING_REQUIRED_CONSECUTIVE_MONTHS if held else 0
        if condition == _STREAK:
            if ach.id == _FAITHFUL:
                return self._streak(ach, side, native, started=True)
            # Regular moved from start days to days watched: on each clock, a tier either
            # rule holds counts as held.
            return max(
                self._streak(ach, side, native, started=False),
                self._streak(ach, side, native, started=True),
            )
        return RULES[condition].read(self._player(side, native)).toward(ach.threshold)
