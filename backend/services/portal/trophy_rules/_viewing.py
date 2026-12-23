"""Trophies counting films, series and episodes, by title, by day or in a row.

A title counts once it was watched to the end, on the day the play that finished it started.
Only the trophies about starting one, or giving it up, look at the other plays."""
from bisect import bisect_left
from collections import Counter, deque
from collections.abc import Hashable
from datetime import datetime, timedelta
from itertools import groupby
from operator import attrgetter

from constants.playback import WATCH_ITEM_TYPES

from ._player import EPISODE, MOVIE, DatedPlay, Need, Player, Rule
from ._progress import (
    Progress,
    first_times,
    in_order,
    nth_different,
    nth_times,
    once,
)

_REWATCHED_TIMES = 5
_NOSTALGIA_DAYS = 180
_SPEED_RUNNER_MOVIES = 5
_BINGE_EPISODES = 10
_TRIPLE_MOVIES = 3
_ZAPPER_ITEMS = 5
_ZAPPER_WINDOW = timedelta(minutes=10)
_INDECISIVE_ITEMS = 10
_BREAK_SECONDS = range(120, 301)
# "Back-to-back" means the next movie starts after the previous one ends, five
# minutes later at most. A negative gap is two players running at once.
_BACK_TO_BACK_MAX_GAP = timedelta(minutes=5)


def movies(player: Player) -> Progress:
    return Progress(first_times(
        (play.item_id, play.completed_at) for play in player.finished if play.item_type == MOVIE
    ))


def series(player: Player) -> Progress:
    return Progress(first_times(
        (play.series_name, play.completed_at) for play in player.finished
        if play.item_type == EPISODE and play.series_name is not None
    ))


def rewatched(player: Player) -> Progress:
    """Titles watched to the end five times."""
    return Progress(nth_times(
        ((play.title_key, play.completed_at) for play in player.finished), _REWATCHED_TIMES,
    ))


def first_play(player: Player) -> Progress:
    return once(play.started_at for play in player.plays)


def nostalgic(player: Player) -> Progress:
    """A title watched to the end again, six months after the first time."""
    first: dict[Hashable, datetime] = {}
    return once(
        play.completed_at for play in player.finished
        if (play.completed_at - first.setdefault(play.title_key, play.completed_at)).days >= _NOSTALGIA_DAYS
    )


def speed_runner(player: Player) -> Progress:
    """Days of enough different films."""
    return Progress(in_order(
        moment for plays in player.finished_on.values()
        for moment in nth_different(
            ((play.item_id, play.completed_at) for play in plays if play.item_type == MOVIE), _SPEED_RUNNER_MOVIES,
        )
    ))


def triple(player: Player) -> Progress:
    return once(in_order(
        moment for plays in player.days.values()
        for moment in nth_different(
            ((play.item_id, play.started_at) for play in plays if play.item_type == MOVIE), _TRIPLE_MOVIES,
        )
    ))


def binge_session(player: Player) -> Progress:
    """Days holding enough different episodes of one series."""
    by_series = attrgetter("series_name")
    return Progress(in_order(
        moment for plays in player.finished_on.values()
        for _, episodes in groupby(sorted(
            (play for play in plays if play.item_type == EPISODE and play.series_name), key=by_series,
        ), by_series)
        for moment in nth_different(((play.title_key, play.completed_at) for play in episodes), _BINGE_EPISODES)
    ))


def back_to_back(player: Player) -> Progress:
    """Two different movies, the second one starting right after the first one ends.

    Any play can be the second half, including one still running, so the starts are searched
    by bisection: a long movie with many plays started while it ran stays cheap to check.
    """
    starts = [play for play in player.dated if play.item_type == MOVIE]
    moments = [play.started_at for play in starts]
    found = []
    for first in player.plays:
        if first.item_type != MOVIE or first.ended_at is None:
            continue
        for position in range(bisect_left(moments, first.ended_at), len(starts)):
            second = starts[position]
            if second.started_at - first.ended_at > _BACK_TO_BACK_MAX_GAP:
                break
            if second.item_id != first.item_id:
                found.append(second.started_at)
                break
    return once(in_order(found))


def zapper(player: Player) -> Progress:
    """Five different titles started within ten minutes."""
    window: deque[DatedPlay] = deque()
    items: Counter[Hashable] = Counter()
    for play in player.dated:
        if play.item_type not in WATCH_ITEM_TYPES:
            continue
        window.append(play)
        items[play.title_key] += 1
        while play.started_at - window[0].started_at > _ZAPPER_WINDOW:
            gone = window.popleft().title_key
            items[gone] -= 1
            if not items[gone]:
                del items[gone]
        if len(items) >= _ZAPPER_ITEMS:
            return once([play.started_at])
    return Progress()


def indecisive(player: Player) -> Progress:
    """Ten titles given up in a day, before one of that day is finished.

    An imported title whose length nobody knows may well have been: it stands for a finished one."""
    tenth = []
    for plays in player.days.values():
        titles = [play for play in plays if play.item_type in WATCH_ITEM_TYPES]
        finished = min((
            play.completed_at or play.started_at for play in titles
            if play.completed_at or (play.imported and not play.runtime_ticks)
        ), default=None)
        given_up = sorted((play for play in titles if play.ended_at and not play.completed_at), key=attrgetter("ended_at"))
        tenth += [
            moment for moment in nth_different(((play.title_key, play.ended_at) for play in given_up), _INDECISIVE_ITEMS)
            if moment and (finished is None or moment < finished)
        ]
    return once(in_order(tenth))


def bathroom_breaks(player: Player) -> Progress:
    """Pauses of two to five minutes that ended."""
    return Progress([pause.resumed_at for pause in player.breaks if pause.seconds in _BREAK_SECONDS])


RULES = {
    "watch_movies": Rule(movies),
    "watch_series": Rule(series),
    "rewatch_count": Rule(rewatched),
    "speed_runner": Rule(speed_runner, by_the_clock=True),
    "binge_session": Rule(binge_session, by_the_clock=True),
    "secret_indecisive": Rule(indecisive, by_the_clock=True),
    "secret_triple": Rule(triple, by_the_clock=True),
    "secret_first_play": Rule(first_play),
    "secret_nostalgia": Rule(nostalgic),
    "secret_double": Rule(back_to_back),
    "secret_zapper": Rule(zapper),
    "secret_pipi": Rule(bathroom_breaks, frozenset({Need.BREAKS})),
}
