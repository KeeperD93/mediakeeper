"""Trophies of time spent watching: in all, in a day, in one sitting, through a night."""
from collections.abc import Iterable
from datetime import datetime

from services.portal.playback_algorithms import (
    all_night_end,
    day_in_two_days_end,
    session_spans,
)

from ._player import Play, Player, Rule
from ._progress import Progress, adds_up_to, in_order, once

_HOUR = 3600
_SUNDAY = 6
_SUNDAY_HOURS = 6
_MARATHON_HOURS = 8
_BACKGROUND_NOISE_HOURS = 8
_ULTRAMARATHON_HOURS = 24


def _end(play: Play) -> datetime | None:
    return play.ended_at or play.started_at


def total_hours(player: Player) -> Progress:
    """One step per hour watched, taken at the end of the play that completes it."""
    hours, seconds = [], 0
    for play in player.plays:
        seconds += play.counted_seconds
        hours += [_end(play)] * (seconds // _HOUR - len(hours))
    return Progress(hours)


def _hours_in(plays: Iterable[Play], hours: int) -> list[datetime | None]:
    """When ``plays`` add up to ``hours``, if they ever do."""
    return adds_up_to(((play.counted_seconds, _end(play)) for play in plays), hours * _HOUR)


def marathon_days(player: Player) -> Progress:
    return Progress(in_order(
        moment for plays in player.days.values() for moment in _hours_in(plays, _MARATHON_HOURS)
    ))


def sunday(player: Player) -> Progress:
    return once(in_order(
        moment for day, plays in player.days.items() if day.weekday() == _SUNDAY
        for moment in _hours_in(plays, _SUNDAY_HOURS)
    ))


def _one_sitting(player: Player, hours: int) -> Progress:
    return once(in_order(_end(play) for play in player.plays if play.counted_seconds >= hours * _HOUR))


def background_noise(player: Player) -> Progress:
    return _one_sitting(player, _BACKGROUND_NOISE_HOURS)


def ultramarathon(player: Player) -> Progress:
    return _one_sitting(player, _ULTRAMARATHON_HOURS)


def _spans(player: Player) -> list[tuple[datetime, datetime]]:
    return session_spans((play.started_at, play.ended_at) for play in player.every_play)


def all_nighter(player: Player) -> Progress:
    """Plays in a chain from ten in the evening to six in the morning, excluded titles included."""
    end = all_night_end(_spans(player), player.zone)
    return Progress() if end is None else once([end])


def no_life(player: Player) -> Progress:
    """A day of plays within two days, by the clock, excluded titles included."""
    end = day_in_two_days_end(_spans(player))
    return Progress() if end is None else once([end])


RULES = {
    "marathon_hours": Rule(marathon_days),
    "secret_sunday": Rule(sunday),
    "total_watch_hours": Rule(total_hours),
    "secret_bgNoise": Rule(background_noise),
    "secret_ultramarathon": Rule(ultramarathon),
    "secret_allnight": Rule(all_nighter),
    "secret_no_life": Rule(no_life),
}
