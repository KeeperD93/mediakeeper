"""The rules the trophies of the hour were earned with before a title had to be watched to the end.

Asked beside those of today: what one of them gives on the saved clock is not the doing of the UTC
one, and stays. No check reads them.
"""
from collections import defaultdict
from collections.abc import Callable
from dataclasses import replace
from datetime import date, datetime, timedelta

from services.portal.play_streak import longest_streak
from services.portal.trophy_rules import EPISODE, MOVIE, RULES, Player, Progress

_HOUR = 3600
_SUNDAY = 6
_NEW_YEAR_DAYS = ((12, 31), (1, 1))
# How long a play nobody saw the end of was lent.
_NEVER_CLOSED = timedelta(hours=4)
# The tiers that asked for another number than today.
THRESHOLDS = {"weekend_warrior_2": 25, "weekend_warrior_3": 50, "secret_dedication": 365, "marathoner_5": 50}
# Two genres counted on an episode too.
_SUMMER = "secret_summer"
_ANY_VIDEO = frozenset({"secret_friday13", _SUMMER})
_SUMMER_MONTHS = (7, 8)
# The one rule that also counted the titles the admin left out.
ALL_NIGHT = "secret_allnight"
# Judged on the hours of everybody, that nothing adds up any more: what gave it cannot be told.
UNTOLD = "secret_king"


def _value(progress: Progress | None) -> int:
    return progress.value if progress else 0


def _started(on: Callable[[datetime], bool]) -> Callable[[Player], int]:
    return lambda player: int(any(on(play.local_start) for play in player.dated))


def _lonely(player: Player) -> int:
    return int(bool(player.others.plays) and any(
        not any(player.others.timeline.between(play.started_at, play.ended_at or play.started_at + _NEVER_CLOSED))
        for play in player.dated if (play.local_start.month, play.local_start.day) in _NEW_YEAR_DAYS
    ))


def _indecisive(player: Player) -> int:
    """A day of ten titles, none of them watched for half an hour."""
    return int(any(
        len({play.item_id for play in plays}) >= 10 and max(play.counted_seconds for play in plays) < _HOUR // 2
        for plays in player.days.values()
    ))


def _triple(player: Player) -> int:
    """Three films in a day, of one collection or not."""
    return int(any(
        len({play.item_id for play in plays if play.item_type == MOVIE}) >= 3 for plays in player.days.values()
    ))


def _binges(player: Player) -> int:
    """Two ids were two episodes, whatever their numbers."""
    episodes: dict[tuple[date, str], set[str]] = defaultdict(set)
    for play in player.dated:
        if play.item_type == EPISODE and play.series_name is not None:
            episodes[play.local_start.date(), play.series_name].add(play.item_id)
    return sum(len(different) >= 10 for different in episodes.values())


def _days_of(hours: int, on: Callable[[date], bool] = lambda _: True) -> Callable[[Player], int]:
    """Days of ``hours`` watched, all counted on the day their play started."""
    return lambda player: sum(
        on(day) and sum(play.counted_seconds for play in plays) >= hours * _HOUR for day, plays in player.days.items()
    )


def _all_night(player: Player) -> int:
    """By the clock: a play lasted from its start to its end, pauses included."""
    plays = []
    for play in player.dated:
        end = play.ended_at or play.started_at + _NEVER_CLOSED
        seconds = max(1, int((end - play.started_at).total_seconds()))
        plays.append(play._replace(ended_at=end, measured=True, watched_seconds=seconds, counted_seconds=seconds))
    return _value(RULES[ALL_NIGHT].judge(replace(player, plays=plays, breaks=())))


def _longest_run(player: Player) -> int:
    today = player.now.astimezone(player.zone).date()
    return longest_streak((day for day in player.days if day <= today), player.paused_days)


# Those that differ from today's by more than the end of the title.
_RULES: dict[str, Callable[[Player], int]] = {
    "secret_newyear": _started(lambda at: (at.month, at.day, at.hour) == (1, 1, 0)),
    "secret_ghost": _started(lambda at: 1 <= at.hour < 4),
    "secret_lonely": _lonely,
    "secret_indecisive": _indecisive,
    "secret_triple": _triple,
    "binge_session": _binges,
    "marathon_hours": _days_of(8),
    "secret_sunday": _days_of(6, lambda day: day.weekday() == _SUNDAY),
    ALL_NIGHT: _all_night,
    "secret_dedication": _longest_run,
}


def former_value(key: str, player: Player) -> int:
    """What the rule ``key`` then gave ``player``, on the clock they are read on."""
    if key in _RULES:
        return _RULES[key](player)
    any_video = key in _ANY_VIDEO
    # Within today's summer, which begins before and ends after.
    plays = player.plays if key != _SUMMER else [
        play for play in player.dated if play.local_start.month in _SUMMER_MONTHS
    ]
    # Nor did it know more of a title than its play says.
    as_finished = replace(player, titles={}, plays=[
        play._replace(
            completed_at=play.completed_at or play.ended_at or play.started_at,
            item_type=MOVIE if any_video else play.item_type,
        ) for play in plays
    ])
    return _value(RULES[key].judge(as_finished))
