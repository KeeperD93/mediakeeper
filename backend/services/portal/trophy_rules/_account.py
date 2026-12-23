"""Trophies of what a player does beside watching, and of their ranking."""
from collections.abc import Callable
from datetime import timedelta

from ._counters import COUNTERS
from ._player import Need, Player, Rule, month_end
from ._progress import Progress, once

_YEAR = timedelta(days=365)
_KING_MONTHS = 12
COMPETITOR_POSITIONS = {
    "leaderboard_top10": 10,
    "leaderboard_top5": 5,
    "leaderboard_top3": 3,
    "leaderboard_first": 1,
}


def _counted(key: str) -> Callable[[Player], Progress]:
    return lambda player: Progress(player.counters[key])


def _ranked(limit: int) -> Callable[[Player], Progress]:
    """Finished months ended at rank ``limit`` or better."""
    return lambda player: Progress([
        month_end(month, player.zone) for month, rank in player.podiums if rank is not None and rank <= limit
    ])


def king(player: Player) -> Progress:
    """First of the monthly ranking twelve months in a row. A month without a contest is in no
    podium: it neither counts nor breaks the run."""
    run = 0
    for month, rank in player.podiums:
        run = run + 1 if rank == 1 else 0
        if run == _KING_MONTHS:
            return once([month_end(month, player.zone)], steps=_KING_MONTHS)
    return Progress()


def picture(player: Player) -> Progress:
    return once([None] if player.has_picture else [])


def title(player: Player) -> Progress:
    return once([None] if player.wears_title else [])


def member_years(player: Player) -> Progress:
    if player.joined_at is None:
        return Progress()
    years = (player.now - player.joined_at) // _YEAR
    return Progress([player.joined_at + _YEAR * year for year in range(1, years + 1)])


RULES = {
    **{key: Rule(_counted(key), frozenset({Need.COUNTERS})) for key in COUNTERS},
    **{
        key: Rule(_ranked(limit), frozenset({Need.PODIUMS}), by_the_clock=True)
        for key, limit in COMPETITOR_POSITIONS.items()
    },
    "secret_king": Rule(king, frozenset({Need.PODIUMS}), by_the_clock=True),
    "avatar_changed": Rule(picture, frozenset({Need.PROFILE})),
    "title_equipped": Rule(title, frozenset({Need.PROFILE})),
    "member_years": Rule(member_years, frozenset({Need.PROFILE})),
}
