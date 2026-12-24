"""Trophies earned by holding others: Collector, Veteran, the Masters, the Ultimate collector.

A held tier goes when the pass would grant it, from the bottom, with the trophies of the
hour, and no longer once they are gone. "Grant" is judged without the tier itself:
Collector does not count itself, and Veteran reads the level without its own XP. Tiers
that only hold each other up were not granted by the hour: they stay, and count for the
others. Each set is rebuilt adding every tier the pass would grant on it until none is
added; the order does not change the outcome, as holding more never makes a tier harder
to reach.
"""
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from functools import cached_property

from services.portal.achievement_defs import META_TARGET_CATEGORY
from services.portal.achievement_defs_constants import PLACEHOLDER_IDS
from services.portal.achievements_required import (
    ULTIMATE,
    master_thresholds,
    threshold_of,
    trophies_of,
)
from services.portal.xp import level_from_xp

from ._context import AchievementInfo

_COLLECTOR = "achievements_unlocked"
_VETERAN = "profile_level"
_META = "meta"
_CASCADE_CONDITIONS = frozenset({_COLLECTOR, _VETERAN, _META, ULTIMATE})


@dataclass(frozen=True)
class Holdings:
    held: frozenset[str]
    xp: int
    ledger: Mapping[str, int]
    achievements: Mapping[str, AchievementInfo]
    # From ``achievements_required``: what the Masters and the Ultimate Collector ask for.
    required: frozenset[str]

    @cached_property
    def thresholds(self) -> dict[str, int]:
        return master_thresholds(self.required)


@dataclass(frozen=True)
class CascadeOutcome:
    removed: dict[str, int]
    kept_nowhere: list[str]
    kept_gifts: list[str]


def _value(tier: AchievementInfo, owned: set[str], holdings: Holdings) -> int:
    """What the pass would store for ``tier`` if the player owned ``owned``, ``tier`` aside."""
    others = owned - {tier.id}
    if tier.condition_type == _COLLECTOR:
        return len(others)
    if tier.condition_type == _VETERAN:
        lost = sum(holdings.ledger.get(a, 0) for a in holdings.held - others)
        return level_from_xp(max(0, holdings.xp - lost))
    if tier.condition_type == _META:
        target = META_TARGET_CATEGORY.get(tier.id)
        return len(holdings.required.intersection(trophies_of(target), others)) if target else 0
    return int(holdings.required - {ULTIMATE} <= others)


def _met(tier: AchievementInfo, owned: set[str], holdings: Holdings) -> bool:
    return _value(tier, owned, holdings) >= threshold_of(tier, holdings.thresholds)


def _granted(owned: set[str], tiers: Collection[str], holdings: Holdings) -> set[str]:
    """The ``tiers`` the pass would grant, one after the other, on top of ``owned``."""
    granted: set[str] = set()
    while added := {
        a for a in tiers
        if a not in granted and _met(holdings.achievements[a], owned | granted, holdings)
    }:
        granted |= added
    return granted


def cascade(holdings: Holdings, removed: set[str], gifts: set[str]) -> CascadeOutcome:
    """The tiers to take back once ``removed`` go, each with the value the pass would store."""
    tiers = sorted(
        a for a in holdings.held - removed
        if a not in PLACEHOLDER_IDS and holdings.achievements[a].condition_type in _CASCADE_CONDITIONS
    )
    judged = [
        a for a in tiers
        if a not in gifts and _met(holdings.achievements[a], set(holdings.held), holdings)
    ]
    base = set(holdings.held) - set(judged)
    reachable = _granted(base, judged, holdings)
    stays = (base - removed) | (set(judged) - reachable)
    owned = stays | _granted(stays, reachable, holdings)
    lost = reachable - owned
    return CascadeOutcome(
        removed={a: _value(holdings.achievements[a], owned, holdings) for a in judged if a in lost},
        kept_nowhere=[a for a in tiers if a not in gifts and a not in reachable],
        kept_gifts=[a for a in tiers if a in gifts],
    )
