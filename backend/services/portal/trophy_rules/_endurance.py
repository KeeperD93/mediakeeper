"""Trophies of time spent watching: in all, in a day, in one go, through a night.

The exploits only count what the collector measured, once the play has closed: the time of older
plays, or of imported ones, is an estimate."""
from collections import defaultdict
from collections.abc import Iterable, Iterator
from datetime import UTC, datetime, time, timedelta
from operator import attrgetter, itemgetter
from typing import NamedTuple

from ._play import Break, DatedPlay, Play
from ._player import Need, Player, Rule
from ._progress import Progress, adds_up_to, in_order, once

_HOUR = 3600
_SUNDAY = 6
_SUNDAY_HOURS = 6
_MARATHON_HOURS = 8
_BACKGROUND_NOISE_HOURS = 8
_ULTRAMARATHON_HOURS = 24
_NO_LIFE_HOURS = 24
_NO_LIFE_WINDOW = timedelta(hours=48)
# What still counts as going on without a break: the end of a film to the start of the next one, a
# door bell. A longer pause cuts a play in two.
_LONGEST_BREAK = timedelta(minutes=5)
# The night of the all-nighter, on the clock of the instance, and what its breaks may add up to.
_NIGHT_BEGINS, _NIGHT_ENDS = time(22), time(6)
_NIGHT_BREAKS = timedelta(minutes=40)


def _end(play: Play) -> datetime | None:
    if play.ended_at is None or play.started_at is None:
        return None
    return max(play.started_at, play.ended_at)


def _as_they_ended(watched: Iterable[tuple[int, Play]]) -> list[tuple[int, datetime | None]]:
    """The seconds of each play with the moment they surely all counted, its end, in that order.

    A play that never closed may have counted any time from its start: no moment after it is known.
    """
    counted = [(seconds, play) for seconds, play in watched if seconds]
    never_closed = [play.started_at for _, play in counted if play.started_at and play.ended_at is None]
    doubt = min(never_closed, default=None)
    ended = sorted(((end, seconds) for seconds, play in counted if (end := _end(play))), key=itemgetter(0))
    dated = [(seconds, end if doubt is None or end <= doubt else None) for end, seconds in ended]
    return dated + [(seconds, None) for seconds, play in counted if not _end(play)]


def total_hours(player: Player) -> Progress:
    """One step per hour watched, taken at the end of the play that completes it."""
    hours, total = [], 0
    for seconds, end in _as_they_ended((play.counted_seconds, play) for play in player.plays):
        total += seconds
        hours += [end] * (total // _HOUR - len(hours))
    return Progress(hours)


def _hours_in(watched: Iterable[tuple[int, Play]], hours: int) -> list[datetime | None]:
    """When ``watched`` adds up to ``hours``, if it ever does."""
    return adds_up_to(_as_they_ended(watched), hours * _HOUR)


def marathon_days(player: Player) -> Progress:
    return Progress(in_order(
        moment for watched in player.watched_on.values() for moment in _hours_in(watched, _MARATHON_HOURS)
    ))


def sunday(player: Player) -> Progress:
    return once(in_order(
        moment for day, watched in player.watched_on.items() if day.weekday() == _SUNDAY
        for moment in _hours_in(watched, _SUNDAY_HOURS)
    ))


class _Stretch(NamedTuple):
    """What a play watched without a long pause."""

    start: datetime
    end: datetime
    # Those surely watched in it.
    seconds: int
    # When its play did, and its seconds were all known.
    closed_at: datetime

    def seconds_between(self, first: datetime, last: datetime) -> int:
        """Those surely watched in between: the time out of it may well be the one that counted."""
        outside = max(first - self.start, timedelta()) + max(self.end - last, timedelta())
        return max(0, self.seconds - int(outside.total_seconds()))


def _stretches(player: Player) -> list[_Stretch]:
    """The measured plays by start, cut at each pause longer than a break."""
    pauses: dict[str, list[Break]] = defaultdict(list)
    for pause in sorted(player.breaks, key=attrgetter("paused_at")):
        pauses[pause.item_id].append(pause)
    stretches = []
    for play in player.dated:
        end = _end(play)
        if play.measured and play.counted_seconds and end:
            stretches += _cut(play, end, pauses.get(play.item_id, ()))
    return sorted(stretches)


def _cut(play: DatedPlay, end: datetime, pauses: Iterable[Break]) -> list[_Stretch]:
    edges, playing = [play.started_at], [timedelta()]
    for pause in pauses:
        if not (edges[-1] <= pause.paused_at and pause.resumed_at <= end):
            continue  # of another play of the title
        if pause.resumed_at - pause.paused_at > _LONGEST_BREAK:
            edges += [pause.paused_at, pause.resumed_at]
            playing.append(timedelta())
        else:
            playing[-1] -= pause.resumed_at - pause.paused_at
    spans = list(zip(edges[::2], [*edges[1::2], end], strict=True))
    playing = [int((until - since + paused).total_seconds()) for (since, until), paused in zip(spans, playing, strict=True)]
    if sum(playing) - max(play.watched_seconds, play.counted_seconds) > _LONGEST_BREAK.total_seconds():
        return []  # the player went silent for longer than a break, and nothing says when
    # What another device took of the time counts there, and may be of any of these stretches.
    elsewhere = max(0, sum(playing) - play.counted_seconds)
    return [
        _Stretch(since, until, seconds - elsewhere, end)
        for (since, until), seconds in zip(spans, playing, strict=True) if seconds > elsewhere
    ]


def _in_one_go(stretches: Iterable[_Stretch]) -> Iterator[list[_Stretch]]:
    """Runs of ``stretches``, by start, each begun before the break after the others got too long."""
    run: list[_Stretch] = []
    until = datetime.min.replace(tzinfo=UTC)
    for stretch in stretches:
        if run and stretch.start - until > _LONGEST_BREAK:
            yield run
            run = []
        until = max(until, stretch.end) if run else stretch.end
        run.append(stretch)
    if run:
        yield run


def _hours_in_one_go(player: Player, hours: int) -> Progress:
    return once(in_order(
        moment for run in _in_one_go(_stretches(player)) for moment in _closed_in_one_go(run, hours * _HOUR)
    ))


def _closed_in_one_go(run: list[_Stretch], target: int) -> list[datetime]:
    """When enough of ``run`` had closed without a gap, alone in its list: on two screens, the play that
    links two others can be the last to close."""
    closed: list[_Stretch] = []
    total = 0
    for stretch in sorted(run, key=attrgetter("closed_at")):
        closed.append(stretch)
        total += stretch.seconds
        if total >= target and any(sum(part.seconds for part in piece) >= target for piece in _in_one_go(sorted(closed))):
            return [stretch.closed_at]
    return []


def background_noise(player: Player) -> Progress:
    return _hours_in_one_go(player, _BACKGROUND_NOISE_HOURS)


def ultramarathon(player: Player) -> Progress:
    return _hours_in_one_go(player, _ULTRAMARATHON_HOURS)


def _nights(player: Player, start: datetime, end: datetime) -> Iterator[tuple[datetime, datetime]]:
    """The nights whole between these two moments. They follow the clock: shorter when it goes
    forward, longer when it goes back."""
    day, last_day = player.on_clock(start).date(), player.on_clock(end).date()
    while day < last_day:
        next_day = day + timedelta(days=1)
        begins = datetime.combine(day, _NIGHT_BEGINS, tzinfo=player.zone).astimezone(UTC)
        ends = datetime.combine(next_day, _NIGHT_ENDS, tzinfo=player.zone).astimezone(UTC)
        if start <= begins and ends <= end:
            yield begins, ends
        day = next_day


def all_nighter(player: Player) -> Progress:
    """Watching from ten in the evening to six in the morning, short breaks and few of them."""
    for run in _in_one_go(_stretches(player)):
        for begins, ends in _nights(player, run[0].start, max(stretch.end for stretch in run)):
            watched = sum(stretch.seconds_between(begins, ends) for stretch in run)
            if (ends - begins).total_seconds() - watched <= _NIGHT_BREAKS.total_seconds():
                return once([ends])
    return Progress()


def no_life(player: Player) -> Progress:
    """A day of watching within two days, from the start of any play."""
    plays = [
        _Stretch(play.started_at, end, play.counted_seconds, end) for play in player.dated
        if play.measured and play.counted_seconds and (end := _end(play))
    ]
    last, total = 0, 0
    for first, play in enumerate(plays):
        while last < len(plays) and plays[last].start - play.start < _NO_LIFE_WINDOW:
            total += plays[last].seconds
            last += 1
        if total >= _NO_LIFE_HOURS * _HOUR:  # give or take the play the window cuts
            until = play.start + _NO_LIFE_WINDOW
            inside = sorted(plays[first:last], key=attrgetter("closed_at"))
            moments = adds_up_to(
                ((other.seconds_between(play.start, until), other.closed_at) for other in inside), _NO_LIFE_HOURS * _HOUR,
            )
            if moments:
                return once(moments)
        total -= play.seconds
    return Progress()


_WITH_PAUSES = frozenset({Need.PLAYS, Need.BREAKS})
RULES = {
    "marathon_hours": Rule(marathon_days, by_the_clock=True),
    "secret_sunday": Rule(sunday, by_the_clock=True),
    "total_watch_hours": Rule(total_hours),
    "secret_bgNoise": Rule(background_noise, _WITH_PAUSES),
    "secret_ultramarathon": Rule(ultramarathon, _WITH_PAUSES),
    "secret_allnight": Rule(all_nighter, _WITH_PAUSES, by_the_clock=True),
    "secret_no_life": Rule(no_life),
}
