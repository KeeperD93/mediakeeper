"""Whether a trophy of the hour is earned on one clock, for one player.

Same rules as the check, read on the plays and the rankings it would read, with nothing written; and
those the trophy may have been earned with before them (``_former``).
"""
from dataclasses import replace
from datetime import UTC, date, datetime

from services.instance_time import to_local
from services.portal.monthly_ranking import podiums_of
from services.portal.play_streak import current_streak, longest_streak
from services.portal.trophy_rules import (
    RULES,
    Player,
    Rule,
    on_clock,
    rule_key,
)
from services.portal.watch_days import watch_days

from ._context import AchievementInfo, Context, Side
from ._former import ALL_NIGHT, THRESHOLDS, former_value

_STREAK = "streak_days"


def hour_rule(ach: AchievementInfo) -> Rule | None:
    """The rule of a trophy that a time zone can give or take, ``None`` for any other."""
    key = rule_key(ach.id, ach.condition_type)
    return RULES[key] if key and RULES[key].by_the_clock else None


def run_days(player: Player, *, started: bool) -> set[date]:
    """What a run of days was counted on: the days a play started, then the days watched."""
    # Generous: in a zone off by half an hour, an hour across midnight never costs a day.
    return set(player.days) if started else watch_days(player.plays, player.zone, generous=True)


class Judge:
    """``native`` drops the imported history: a removal it changes rests on that history.

    ``every_title`` is the same player with the titles the admin left out, to judge a night."""

    def __init__(self, ctx: Context, user_id: int, player: Player, every_title: Player | None = None) -> None:
        self._ctx = ctx
        self._user_id = user_id
        self._loaded = player
        self._every_title = every_title or player
        self._players: dict[tuple[int, bool, bool], Player] = {}
        self._days: dict[tuple[int, bool, bool], set[date]] = {}
        self._former: dict[tuple[int, bool, str], int] = {}

    def _player(self, side: Side, native: bool, every_title: bool = False) -> Player:
        key = (id(side), native, every_title)
        if key not in self._players:
            loaded = self._every_title if every_title else self._loaded
            kept = (play for play in loaded.plays if not (native and play.imported))
            self._players[key] = replace(
                loaded, now=datetime.now(UTC), zone=side.zone, plays=on_clock(kept, side.zone),
                paused_days=self._paused(side), podiums=podiums_of(self._user_id, side.rankings),
            )
        return self._players[key]

    def _paused(self, side: Side) -> frozenset[date]:
        """Pause days on the zone only: on UTC, they could only take a trophy back."""
        return self._ctx.paused if side is self._ctx.local else frozenset()

    def _streak(self, ach: AchievementInfo, side: Side, native: bool, *, started: bool) -> int:
        """The day streak on the start days of the plays, or on the days watched."""
        key = (id(side), native, started)
        if key not in self._days:
            self._days[key] = run_days(self._player(side, native), started=started)
        days = self._days[key]
        paused = self._paused(side)
        today = to_local(datetime.now(UTC), side.zone).date()
        longest = longest_streak((day for day in days if day <= today), paused)
        return longest if longest >= ach.threshold else current_streak(days, today, paused)

    def holds(self, ach: AchievementInfo, side: Side, *, native: bool = False) -> bool:
        """Whether the rule of today, or the one it replaced, gives this tier on that clock."""
        if self.value(ach, side, native=native) >= ach.threshold:
            return True
        rule = rule_key(ach.id, ach.condition_type)
        if rule is None or ach.condition_type == _STREAK:
            return False  # both rules of Regular are in its value
        key = (id(side), native, rule)
        if key not in self._former:
            self._former[key] = former_value(rule, self._player(side, native, every_title=rule == ALL_NIGHT))
        return self._former[key] >= THRESHOLDS.get(ach.id, ach.threshold)

    def value(self, ach: AchievementInfo, side: Side, *, native: bool = False) -> int:
        """What a check would store."""
        rule = hour_rule(ach)
        if rule is None:
            raise ValueError(f"not a trophy of the hour: {ach.id}")
        if ach.condition_type == _STREAK:
            # Regular moved from start days to days watched: on each clock, a tier either
            # rule holds counts as held.
            return max(
                self._streak(ach, side, native, started=False),
                self._streak(ach, side, native, started=True),
            )
        progress = rule.read(self._player(side, native))
        return progress.toward(ach.threshold) if progress else 0
