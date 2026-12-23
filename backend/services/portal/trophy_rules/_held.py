"""Trophies earned by holding others: Collector, Veteran, the Masters, the Ultimate Collector."""
from collections.abc import Callable
from datetime import datetime

from services.portal.achievement_defs import (
    META_TARGET_CATEGORY,
    achievements_for_category,
)
from services.portal.xp import MIN_LEVEL, level_from_xp

from ._player import Need, Player, Rule
from ._progress import Progress, in_order, once

COLLECTOR = "achievements_unlocked"
VETERAN = "profile_level"
ULTIMATE = "secret_ultimate_collector"


def collector(player: Player) -> Progress:
    return Progress(in_order(player.held.values()))


def veteran(player: Player) -> Progress:
    """The level. Its dates come from the gains, as long as they explain all of the XP: some can be
    older than the ledger, or have left it, and nothing says when it counted."""
    reached: list[datetime | None] = [None] * player.level
    gains = player.xp_gains if sum(xp for _, xp in player.xp_gains) == player.xp else ()
    total, level = 0, MIN_LEVEL
    for moment, xp in gains:
        total += xp
        while level < min(player.level, level_from_xp(total)):
            reached[level] = moment
            level += 1
    return Progress(reached)


def ultimate(player: Player) -> Progress:
    """As many other trophies held as there are to earn.

    What nothing can unlock is out of the catalogue, or it would seal this one for good.
    """
    others = [moment for trophy, moment in player.held.items() if trophy != ULTIMATE]
    wanted = len(set(player.catalogue) - {ULTIMATE})
    return once(in_order(others)[-1:] if 0 < wanted <= len(others) else [])


def _mastery(category: str) -> Callable[[Player], Progress]:
    """Trophies held among those the mastery of ``category`` asks for: its threshold is their number."""
    return lambda player: Progress(in_order(
        player.held[trophy] for trophy in achievements_for_category(category) if trophy in player.held
    ))


STANDING_RULES = {
    COLLECTOR: Rule(collector, frozenset()),
    VETERAN: Rule(veteran, frozenset({Need.PROFILE}), at_its_turn=True),
    ULTIMATE: Rule(ultimate, frozenset()),
}
MASTERIES = {
    trophy: Rule(_mastery(category), frozenset(), at_its_turn=True)
    for trophy, category in META_TARGET_CATEGORY.items()
}
