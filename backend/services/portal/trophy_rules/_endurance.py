"""Trophies of time spent watching: in all, in a day, in one sitting, through a night."""
from collections.abc import Iterable
from datetime import datetime
from itertools import pairwise
from operator import itemgetter

from services.portal.playback_algorithms import (
    NO_LIFE_WINDOW,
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
    if play.ended_at is None or play.started_at is None:
        return None
    return max(play.started_at, play.ended_at)


def _as_they_ended(plays: Iterable[Play]) -> list[tuple[int, datetime | None]]:
    """The seconds of each play with the moment they surely all counted, its end, in that order.

    A play that never closed may have counted any time from its start: no moment after it is known.
    """
    counted = [play for play in plays if play.counted_seconds]
    never_closed = [play.started_at for play in counted if play.started_at and play.ended_at is None]
    doubt = min(never_closed, default=None)
    ended = sorted(((end, play.counted_seconds) for play in counted if (end := _end(play))), key=itemgetter(0))
    dated = [(seconds, end if doubt is None or end <= doubt else None) for end, seconds in ended]
    return dated + [(play.counted_seconds, None) for play in counted if not _end(play)]


def total_hours(player: Player) -> Progress:
    """One step per hour watched, taken at the end of the play that completes it."""
    hours, total = [], 0
    for seconds, end in _as_they_ended(player.plays):
        total += seconds
        hours += [end] * (total // _HOUR - len(hours))
    return Progress(hours)


def _hours_in(plays: Iterable[Play], hours: int) -> list[datetime | None]:
    """When ``plays`` add up to ``hours``, if they ever do."""
    return adds_up_to(_as_they_ended(plays), hours * _HOUR)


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


def _spans(plays: Iterable[Play]) -> list[tuple[datetime, datetime]]:
    return session_spans((play.started_at, play.ended_at) for play in plays)


def _closed(player: Player) -> list[tuple[datetime, datetime]]:
    """Without the plays that never closed: they are given an end, which is no date."""
    return _spans(play for play in player.every_play if play.ended_at)


def all_nighter(player: Player) -> Progress:
    """Plays in a chain from ten in the evening to six in the morning, excluded titles included."""
    end = all_night_end(_spans(player.every_play), player.zone)
    if end is None:
        return Progress()
    return once([end if all_night_end(_closed(player), player.zone) == end else None])


def no_life(player: Player) -> Progress:
    """A day of plays within two days, by the clock, excluded titles included."""
    end = day_in_two_days_end(_spans(player.every_play))
    if end is None:
        return Progress()
    closed = _closed(player)
    last = max((start for start, until in closed if until == end), default=end)
    around = [span for span in closed if last - NO_LIFE_WINDOW <= span[0] < end]
    # Side by side, plays do not add up in the order they started: the last one is not the moment.
    one_by_one = all(until <= start for (_, until), (start, _) in pairwise(around))
    return once([end if one_by_one and day_in_two_days_end(around) == end else None])


RULES = {
    "marathon_hours": Rule(marathon_days, by_the_clock=True),
    "secret_sunday": Rule(sunday, by_the_clock=True),
    "total_watch_hours": Rule(total_hours),
    "secret_bgNoise": Rule(background_noise),
    "secret_ultramarathon": Rule(ultramarathon),
    "secret_allnight": Rule(all_nighter, every_play=True, by_the_clock=True),
    "secret_no_life": Rule(no_life, every_play=True),
}
