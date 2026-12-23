"""Trophies of what a player does beside watching, and of their ranking."""
from collections.abc import Callable
from datetime import timedelta

from ._counters import COUNTERS
from ._player import Need, Player, Rule, month_end
from ._progress import Progress, once

_YEAR = timedelta(days=365)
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
        month_end(month, player.zone) for month, rank in player.podiums if rank <= limit
    ])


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
    "avatar_changed": Rule(picture, frozenset({Need.PROFILE})),
    "title_equipped": Rule(title, frozenset({Need.PROFILE})),
    "member_years": Rule(member_years, frozenset({Need.PROFILE})),
}
