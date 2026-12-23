"""Trophies that look at the other players: alone, together, or first.

They all take somebody else who watches: an instance with a single player gives none of them. A
title the admin left out counts for nobody, and neither does music. Alone and together are only
judged on what the collector measured, once the play has closed.
"""
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator
from datetime import datetime, timedelta

from ._others import DatedOtherPlay, Timeline
from ._player import (
    DatedPlay,
    FinishedPlay,
    Need,
    Player,
    Rule,
    with_start,
)
from ._progress import Progress, once

_NIGHT_ENDS = 5
# The two eves, from eight in the evening to two in the morning.
_EVE_BEGINS, _EVE_ENDS = 20, 2
_EVES, _DAYS_AFTER = ((12, 24), (12, 31)), ((12, 25), (1, 1))
_TOGETHER = timedelta(minutes=5)
# How recent a title must be, counted from the day it joined the library, for the
# first-viewer claim to count: the window of the "recently added" shelf of the portal.
PILOT_FRESHNESS = timedelta(days=30)


def _alone(player: Player, on: Callable[[datetime], bool]) -> Iterator[datetime]:
    """The titles watched to the end while nobody else was watching, started when ``on`` accepts."""
    if not player.others.plays:
        return
    for play in with_start(player.finished):
        if (
            play.measured and play.ended_at and on(play.local_start)
            and not any(player.others.timeline.between(play.started_at, play.ended_at))
        ):
            yield play.completed_at


def _with_somebody_else(player: Player, moments: Iterable[datetime]) -> Progress:
    """Nothing was given before somebody else played: what came first then counted some later day."""
    since = player.others.since
    return once(moment if since and since <= moment else None for moment in moments)


def ghost(player: Player) -> Progress:
    return _with_somebody_else(player, _alone(player, lambda at: at.hour < _NIGHT_ENDS))


def lonely(player: Player) -> Progress:
    return _with_somebody_else(player, _alone(player, lambda at: (
        (at.month, at.day) in _EVES if at.hour >= _EVE_BEGINS
        else at.hour < _EVE_ENDS and (at.month, at.day) in _DAYS_AFTER
    )))


def _idle(play: DatedPlay | DatedOtherPlay, until: datetime) -> timedelta:
    """How long a play was open without playing."""
    return max(until - play.started_at - timedelta(seconds=play.watched_seconds), timedelta())


def synchronized(player: Player) -> Progress:
    """Five minutes of the same title at the same time as somebody else. Nothing says when either of
    them paused: that time is taken off."""
    played = {play.item_id for play in player.dated}
    theirs: dict[str, list[DatedOtherPlay]] = defaultdict(list)
    for other in player.others.dated:
        if other.measured and other.item_id in played:
            theirs[other.item_id].append(other)
    timelines = {item_id: Timeline(plays) for item_id, plays in theirs.items()}
    together = []
    for play in player.dated:
        if not play.measured or not play.ended_at or play.item_id not in timelines:
            continue
        for other in timelines[play.item_id].between(play.started_at, play.ended_at):
            until = min(play.ended_at, other.until)
            shared = until - max(play.started_at, other.started_at)
            if shared - _idle(play, play.ended_at) - _idle(other, other.until) >= _TOGETHER:
                together.append(until)
    return once(sorted(together))


def pilot(player: Player) -> Progress:
    """The first of all players to watch a title to the end, freshly added: an episode is as new as its
    series.

    Under the id of the series, an imported episode is anybody's: hers proves nothing, and one of
    somebody else may have been this very one."""
    if not player.others.plays:
        return Progress()
    theirs: dict[str, datetime] = {}
    for play in player.others.plays:
        if play.completed_at:
            theirs[play.item_id] = min(play.completed_at, theirs.get(play.item_id, play.completed_at))

    def came_first(play: FinishedPlay) -> bool:
        return all(theirs[key] >= play.completed_at for key in (play.item_id, play.index_id) if key in theirs)

    return _with_somebody_else(player, (
        play.completed_at for play in with_start(player.finished)
        if (title := player.title_of(play)) and title.date_created is not None and not play.bears_its_series
        # Older than its title, the play is of the one the server has recreated since.
        and title.date_created <= play.started_at and play.completed_at - title.date_created <= PILOT_FRESHNESS
        and came_first(play)
    ))


_WITH_OTHERS = frozenset({Need.PLAYS, Need.OTHERS})
_WITH_THEIR_TITLES = _WITH_OTHERS | {Need.THEIR_TITLES}
RULES = {
    "secret_ghost": Rule(ghost, _WITH_OTHERS, by_the_clock=True),
    "secret_lonely": Rule(lonely, _WITH_OTHERS, by_the_clock=True),
    "secret_sync": Rule(synchronized, _WITH_THEIR_TITLES),
    "secret_pilot": Rule(pilot, _WITH_THEIR_TITLES | {Need.TITLES}, title_field="date_created"),
}
