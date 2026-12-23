"""Trophies that look at the other players: alone, together, first, or ahead of them all."""
from collections.abc import Sequence
from datetime import datetime, timedelta

from services.portal.playback_algorithms import effective_end
from services.portal.playback_king import (
    KING_REQUIRED_CONSECUTIVE_MONTHS,
    king_month,
    king_month_leaders,
    king_monthly_totals,
)
from services.portal.playback_owner import player_key

from ._player import (
    DatedOtherPlay,
    DatedPlay,
    FinishedPlay,
    Month,
    Need,
    OtherPlay,
    Play,
    Player,
    Rule,
    month_end,
    with_start,
)
from ._progress import Progress, once

_NEW_YEAR_DAYS = ((12, 31), (1, 1))
# How recent a title must be, counted from the day it joined the library, for the
# first-viewer claim to count: the window of the "recently added" shelf of the portal.
PILOT_FRESHNESS = timedelta(days=30)


def ghost(player: Player) -> Progress:
    """A play in the small hours. It does not look at the others yet."""
    return once(play.started_at for play in player.dated if 1 <= play.local_start.hour < 4)


def _span(play: DatedPlay | DatedOtherPlay) -> tuple[datetime, datetime]:
    return play.started_at, effective_end(play.started_at, play.ended_at)


def lonely(player: Player) -> Progress:
    """A play of December 31 or January 1 while nobody else was watching.

    An instance with a single player gives nothing here, nor in the next three rules:
    being alone, together, first or ahead takes somebody else.
    """
    if not player.others.plays:
        return Progress()
    theirs = player.others.dated
    others = [_span(play) for play in theirs]

    def alone(play: DatedPlay) -> bool:
        start, end = _span(play)
        return not any(other < end and until > start for other, until in others)

    def surely(play: Play) -> bool:
        """Nobody knows when a play that never closed stopped, theirs or one begun by then."""
        return play.ended_at is not None and not any(
            other.ended_at is None and other.started_at < play.ended_at for other in theirs
        )

    return once(
        play.started_at if surely(play) else None for play in player.dated
        if (play.local_start.month, play.local_start.day) in _NEW_YEAR_DAYS and alone(play)
    )


def synchronized(player: Player) -> Progress:
    """The same title as somebody else at the same time, excluded titles included.

    No date when the one who was there first never closed: they may have left by then."""
    theirs: dict[str, list[DatedOtherPlay]] = {}
    for play in player.others.dated:
        if play.item_id:
            theirs.setdefault(play.item_id, []).append(play)
    together = []
    for play in player.every_dated:
        if play.item_id not in theirs:
            continue
        start, end = _span(play)
        for other in theirs[play.item_id]:
            their_start, their_end = _span(other)
            if start < their_end and end > their_start:
                first = play if start < their_start else other
                together.append((max(start, their_start), first.ended_at is None))
    if not together:
        return Progress()
    moment, in_doubt = min(together)
    return once([None if in_doubt else moment])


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

    return once(
        play.completed_at for play in with_start(player.finished)
        if (title := player.title_of(play)) and title.date_created is not None and not play.bears_its_series
        # Older than its title, the play is of the one the server has recreated since.
        and title.date_created <= play.started_at and play.completed_at - title.date_created <= PILOT_FRESHNESS
        and came_first(play)
    )


def _reign(player: Player, mine: Sequence[Play], theirs: Sequence[OtherPlay]) -> Month | None:
    single_holder = player.others.single_holder
    leaders = king_month_leaders(king_monthly_totals(
        ((play.user_id, play.player_name, play.started_at, play.ended_at) for plays in (mine, theirs) for play in plays),
        player.zone, single_holder,
    ))
    return king_month(leaders, {player_key(play.user_id, play.player_name, single_holder) for play in mine})


def _at_the_least[P: (Play, OtherPlay)](plays: Sequence[P]) -> list[P]:
    """Those that never closed stopped at once, in place of the hours they are lent."""
    return [play if play.ended_at else play._replace(ended_at=play.started_at) for play in plays]


def king(player: Player) -> Progress:
    """Twelve months in a row ahead of everybody, by the clock, excluded titles included.

    Dated when it is the same month however long the plays that never closed really lasted."""
    mine, theirs = player.every_play, player.others.plays
    if not theirs:
        return Progress()
    month = _reign(player, mine, theirs)
    if month is None:
        return Progress()
    finished = month_end(month, player.zone)
    surely = month == _reign(player, _at_the_least(mine), theirs) == _reign(player, mine, _at_the_least(theirs))
    return once([finished if surely and finished <= player.now else None], steps=KING_REQUIRED_CONSECUTIVE_MONTHS)


_WITH_OTHERS = frozenset({Need.PLAYS, Need.OTHERS})
RULES = {
    "secret_ghost": Rule(ghost, by_the_clock=True),
    "secret_lonely": Rule(lonely, _WITH_OTHERS, by_the_clock=True),
    "secret_sync": Rule(synchronized, _WITH_OTHERS, every_play=True),
    "secret_king": Rule(king, _WITH_OTHERS, every_play=True, by_the_clock=True),
    "secret_pilot": Rule(pilot, _WITH_OTHERS | {Need.TITLES}, title_field="date_created"),
}
