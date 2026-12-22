"""Trophies that look at the other players: alone, together, first, or ahead of them all."""
from datetime import datetime, timedelta

from services.portal.playback_algorithms import effective_end
from services.portal.playback_king import (
    KING_REQUIRED_CONSECUTIVE_MONTHS,
    king_month,
    king_month_leaders,
    king_monthly_totals,
)
from services.portal.playback_owner import player_key

from ._player import Need, OtherPlay, Play, Player, Rule, month_end
from ._progress import Progress, in_order, once

_NEW_YEAR_DAYS = ((12, 31), (1, 1))
# How recent a title must be, counted from the day it joined the library, for the
# first-viewer claim to count: the window of the "recently added" shelf of the portal.
PILOT_FRESHNESS = timedelta(days=30)


def ghost(player: Player) -> Progress:
    """A play in the small hours. It does not look at the others yet."""
    return once(play.started_at for play in player.dated if 1 <= play.local_start.hour < 4)


def _span(play: Play | OtherPlay) -> tuple[datetime, datetime]:
    return play.started_at, effective_end(play.started_at, play.ended_at)


def lonely(player: Player) -> Progress:
    """A play of December 31 or January 1 while nobody else was watching.

    An instance with a single player gives nothing here, nor in the next three rules:
    being alone, together, first or ahead takes somebody else.
    """
    if not player.others.plays:
        return Progress()
    others = [_span(play) for play in player.others.plays if play.started_at is not None]

    def alone(play: Play) -> bool:
        start, end = _span(play)
        return not any(other < end and until > start for other, until in others)

    return once(
        play.started_at for play in player.dated
        if (play.local_start.month, play.local_start.day) in _NEW_YEAR_DAYS and alone(play)
    )


def synchronized(player: Player) -> Progress:
    """The same title as somebody else at the same time, excluded titles included."""
    theirs: dict[str, list[tuple[datetime, datetime]]] = {}
    for play in player.others.plays:
        if play.item_id and play.started_at is not None:
            theirs.setdefault(play.item_id, []).append(_span(play))
    together = []
    for play in player.every_play:
        if play.started_at is None or play.item_id not in theirs:
            continue
        start, end = _span(play)
        together += [max(start, other) for other, until in theirs[play.item_id] if start < until and end > other]
    return once(in_order(together))


def pilot(player: Player) -> Progress:
    """The first of all players on a title freshly added, excluded titles included."""
    if not player.others.plays:
        return Progress()
    theirs: dict[str, datetime] = {}
    for play in player.others.plays:
        if play.started_at is not None:
            theirs[play.item_id] = min(play.started_at, theirs.get(play.item_id, play.started_at))
    return once(
        play.started_at for play in player.every_play
        if play.started_at is not None
        and (title := player.title_of(play)) and title.date_created is not None
        and timedelta(0) <= play.started_at - title.date_created <= PILOT_FRESHNESS
        and not (play.item_id in theirs and theirs[play.item_id] < play.started_at)
    )


def king(player: Player) -> Progress:
    """Twelve months in a row ahead of everybody, by the clock, excluded titles included."""
    if not player.others.plays:
        return Progress()
    single_holder = player.others.single_holder
    leaders = king_month_leaders(king_monthly_totals(
        ((play.user_id, play.player_name, play.started_at, play.ended_at)
         for plays in (player.every_play, player.others.plays) for play in plays),
        player.zone, single_holder,
    ))
    own_keys = {player_key(play.user_id, play.player_name, single_holder) for play in player.every_play}
    month = king_month(leaders, own_keys)
    if month is None:
        return Progress()
    finished = month_end(month, player.zone)
    return once([finished if finished <= player.now else None], steps=KING_REQUIRED_CONSECUTIVE_MONTHS)


_WITH_OTHERS = frozenset({Need.PLAYS, Need.OTHERS})
RULES = {
    "secret_ghost": Rule(ghost),
    "secret_lonely": Rule(lonely, _WITH_OTHERS),
    "secret_sync": Rule(synchronized, _WITH_OTHERS),
    "secret_king": Rule(king, _WITH_OTHERS),
    "secret_pilot": Rule(pilot, _WITH_OTHERS | {Need.TITLES}, title_field="date_created"),
}
