"""Trophies counting films, series and episodes started, by title, by day or in a row."""
from bisect import bisect_left
from collections import Counter, deque
from datetime import date, datetime, timedelta

from ._player import EPISODE, MOVIE, DatedPlay, Need, Player, Rule
from ._progress import Moments, Progress, first_times, in_order, nth_times, once

_REWATCHED_PLAYS = 5
_NOSTALGIA_DAYS = 180
_SPEED_RUNNER_MOVIES = 5
_BINGE_EPISODES = 10
_TRIPLE_MOVIES = 3
_ZAPPER_ITEMS = 5
_ZAPPER_WINDOW = timedelta(minutes=30)
_INDECISIVE_ITEMS = 10
_INDECISIVE_MAX_SECONDS = 30 * 60
_BREAK_SECONDS = range(120, 301)
# "Back-to-back" means the next movie starts after the previous one ends, five
# minutes later at most. A negative gap is two players running at once.
_BACK_TO_BACK_MAX_GAP = timedelta(minutes=5)


def movies(player: Player) -> Progress:
    return Progress(first_times(
        (play.item_id, play.started_at) for play in player.plays if play.item_type == MOVIE
    ))


def series(player: Player) -> Progress:
    return Progress(first_times(
        (play.series_name, play.started_at) for play in player.plays
        if play.item_type == EPISODE and play.series_name is not None
    ))


def rewatched(player: Player) -> Progress:
    """Titles started five times."""
    return Progress(nth_times(
        ((play.item_id, play.started_at) for play in player.plays), _REWATCHED_PLAYS,
    ))


def first_play(player: Player) -> Progress:
    return once(play.started_at for play in player.plays)


def nostalgic(player: Player) -> Progress:
    """A title started again six months after the first time."""
    first: dict[str, datetime] = {}
    return once(
        play.started_at for play in player.dated
        if (play.started_at - first.setdefault(play.item_id, play.started_at)).days >= _NOSTALGIA_DAYS
    )


def _busy_days(player: Player, item_type: str, count: int) -> Moments:
    """For each day holding ``count`` different titles, the moment the last of these started."""
    return [
        moment for plays in player.days.values()
        for moment in first_times(
            (play.item_id, play.started_at) for play in plays if play.item_type == item_type
        )[count - 1:count]
    ]


def speed_runner(player: Player) -> Progress:
    return Progress(in_order(_busy_days(player, MOVIE, _SPEED_RUNNER_MOVIES)))


def triple(player: Player) -> Progress:
    return once(in_order(_busy_days(player, MOVIE, _TRIPLE_MOVIES)))


def binge_session(player: Player) -> Progress:
    """Days holding enough different episodes of one series."""
    episodes: dict[tuple[date, str], dict[str, datetime]] = {}
    for play in player.dated:
        if play.item_type == EPISODE and play.series_name is not None:
            day = episodes.setdefault((play.local_start.date(), play.series_name), {})
            day.setdefault(play.item_id, play.started_at)
    return Progress(in_order(
        list(day.values())[_BINGE_EPISODES - 1] for day in episodes.values() if len(day) >= _BINGE_EPISODES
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
    """Five different titles started within half an hour."""
    window: deque[DatedPlay] = deque()
    items: Counter[str] = Counter()
    for play in player.dated:
        window.append(play)
        items[play.item_id] += 1
        while play.started_at - window[0].started_at > _ZAPPER_WINDOW:
            gone = window.popleft().item_id
            items[gone] -= 1
            if not items[gone]:
                del items[gone]
        if len(items) >= _ZAPPER_ITEMS:
            return once([play.started_at])
    return Progress()


def indecisive(player: Player) -> Progress:
    """A day of ten titles, none of them watched for half an hour."""
    return once(in_order(
        moment for plays in player.days.values()
        if max(play.counted_seconds for play in plays) < _INDECISIVE_MAX_SECONDS
        for moment in first_times((play.item_id, play.started_at) for play in plays)[
            _INDECISIVE_ITEMS - 1:_INDECISIVE_ITEMS
        ]
    ))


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
