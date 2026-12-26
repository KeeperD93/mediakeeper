"""Trophies earned by holding others, or by the level: Collector, Veteran, the Masters, the Ultimate Collector.

They come last, on what is left of all the others and on the XP made again. The player starts with none of
them, but for those nothing takes back, and gets every one their rule gives until it gives none: as the
checks would, so that the next one finds nothing to add.
"""
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from operator import itemgetter
from typing import NamedTuple

from constants.full_recalc import KeptBecause
from services.portal.achievements_required import (
    ULTIMATE,
    asked_by,
    master_thresholds,
    threshold_of,
)
from services.portal.trophy_rules import RULES, Need, Progress
from services.portal.trophy_rules._held import MASTERIES, VETERAN
from services.portal.xp import level_from_xp

from ._judge import (
    Holder,
    Outcome,
    Past,
    Trophy,
    below_what_stays,
    given,
    left_alone,
    plays_gone,
    redated,
    taken,
)
from ._outcome import Kept

type Gains = Sequence[tuple[datetime, int]]
# Made of the others by name, and not by their number: how many depends on who plays here, on what there is to watch
# and on the trophies there were.
_MADE_OF_OTHERS = frozenset({ULTIMATE, *MASTERIES})


@dataclass(frozen=True)
class Before:
    """What the other trophies leave, once judged."""

    # Trophy -> its date, without any of the standing ones.
    held: Mapping[str, datetime | None]
    # The XP and every gain that makes it, without any of theirs either.
    xp: int
    gains: Gains
    # Trophies held -> what this player is asked for (``achievements_required.required_of``).
    asks: Callable[[Collection[str]], frozenset[str]]
    # The XP that goes for being of titles the admin left out of the statistics.
    left_out: int = 0


class _Owned(NamedTuple):
    at: datetime | None
    # What it brings to the total.
    xp: int
    # What is to be written of it, if anything.
    move: Outcome | None = None


class _Standing:
    def __init__(self, trophies: Sequence[Trophy], holder: Holder, past: Past, before: Before, as_of: datetime) -> None:
        self._trophies, self._holder, self._past, self._before, self._as_of = trophies, holder, past, before, as_of
        self._kept: dict[str, KeptBecause] = {
            trophy.id: reason for trophy in trophies
            if trophy.id in holder.held and (reason := left_alone(trophy, holder, past) or self._level_in_doubt(trophy))
        }
        # Before anything is counted: they count for the others, and so does what they brought.
        for trophy_id in below_what_stays(trophies, self._kept.keys()) & holder.held.keys():
            self._kept.setdefault(trophy_id, KeptBecause.A_HIGHER_TIER_STAYS)

    def _level_in_doubt(self, trophy: Trophy) -> KeptBecause | None:
        """The plays made the level: the XP of those that are gone goes as well."""
        won_at = self._holder.held[trophy.id]
        return plays_gone({Need.PLAYS}, self._holder, self._past, won_at) if trophy.rule == VETERAN and won_at else None

    def outcomes(self) -> list[Outcome]:
        # What the hundred percent asks for: one of these they are given besides is held, and asks for no more.
        required = self._before.asks({*self._before.held, *self._kept})
        owned = self._owned(required)
        return [one.move for one in owned.values() if one.move] + [
            left for trophy in self._trophies if trophy.id in self._holder.held and (left := self._left(trophy, owned, required))
        ]

    def _owned(self, required: frozenset[str]) -> dict[str, _Owned]:
        """Those the rules give, then those nothing takes back and all that they give in turn."""
        sure: dict[str, _Owned] = {}
        while True:
            owned = self._all_given(sure, required)
            self._keep_what_asked_for_less(owned, required)
            self._keep_the_levels(owned)
            if not (unproved := self._kept.keys() - owned.keys()):
                return owned
            sure |= {trophy_id: _Owned(self._holder.held[trophy_id], self._holder.paid.get(trophy_id, 0)) for trophy_id in unproved}

    def _keep_what_asked_for_less(self, owned: Mapping[str, _Owned], required: frozenset[str]) -> None:
        """Those that miss nothing they had the day they were won: what they miss was not asked for then."""
        there = self._before.held.keys() | owned.keys()
        for trophy in self._trophies:
            if trophy.rule in _MADE_OF_OTHERS and trophy.id in self._holder.held.keys() - there and not any(
                self._was_held_with(trophy, one) for one in asked_by(trophy.id, required) - there
            ):
                self._kept.setdefault(trophy.id, KeptBecause.MORE_IS_ASKED)

    def _was_held_with(self, trophy: Trophy, other: str) -> bool:
        held = self._holder.held
        won_at, at = held[trophy.id], held.get(other)
        return other in held and (at is None or won_at is None or at <= won_at)

    def _keep_the_levels(self, owned: Mapping[str, _Owned]) -> None:
        """Those that the XP of the titles left out of the statistics would still make, on top of what stays."""
        level = level_from_xp(max(0, self._before.xp + sum(one.xp for one in owned.values()) + self._before.left_out))
        for trophy in self._trophies:
            if trophy.rule == VETERAN and trophy.id in self._holder.held.keys() - owned.keys() and level >= trophy.threshold:
                self._kept.setdefault(trophy.id, KeptBecause.MAY_HAVE_COUNTED)

    def _left(self, trophy: Trophy, owned: Mapping[str, _Owned], required: frozenset[str]) -> Outcome | None:
        """What to say of one that the others do not prove."""
        if trophy.id in owned and trophy.id not in self._kept:
            return None
        # It proves nothing of its own.
        progress = self._answer(trophy, {one: what for one, what in owned.items() if one != trophy.id}, required)
        asks_for = replace(trophy, threshold=_threshold(trophy, required))
        if trophy.id not in self._kept:
            return taken(asks_for, self._holder, progress)
        return None if progress.met(asks_for.threshold) else Kept(trophy.id, self._kept[trophy.id])

    def _all_given(self, sure: Mapping[str, _Owned], required: frozenset[str]) -> dict[str, _Owned]:
        """Those the rules give one after the other, on top of the ``sure`` ones."""
        owned = dict(sure)
        while new := {
            trophy.id: self._move(replace(trophy, threshold=threshold), progress) for trophy in self._trophies if trophy.id not in owned
            and (progress := self._answer(trophy, owned, required)).met(threshold := _threshold(trophy, required))
        }:
            owned |= new
        return owned

    def _move(self, trophy: Trophy, progress: Progress) -> _Owned:
        """``trophy`` with what it asks this player for."""
        if trophy.id not in self._holder.held:
            move = given(trophy, self._holder, progress)
            return _Owned(move.at, move.xp, move)
        xp = self._holder.paid.get(trophy.id, 0)
        moved = redated(trophy, self._holder, self._past, progress.reached(trophy.threshold))
        return _Owned(moved.at, xp + moved.xp_moves, moved) if moved else _Owned(self._holder.held[trophy.id], xp)

    def _answer(self, trophy: Trophy, owned: Mapping[str, _Owned], required: frozenset[str]) -> Progress:
        """What the rule finds with these, and with their XP on top of the rest."""
        xp = max(0, self._before.xp + sum(one.xp for one in owned.values()))
        gains = sorted([*self._before.gains, *((one.at or self._as_of, one.xp) for one in owned.values())], key=itemgetter(0))
        held = dict(self._before.held) | {trophy_id: one.at for trophy_id, one in owned.items()}
        player = replace(self._holder.player, held=held, required=required, xp=xp, level=level_from_xp(xp), xp_gains=gains)
        return RULES[trophy.rule].read(player) or Progress()


def _threshold(trophy: Trophy, required: frozenset[str]) -> int:
    return threshold_of(trophy, master_thresholds(required))


def standing(trophies: Sequence[Trophy], holder: Holder, past: Past, before: Before, as_of: datetime) -> list[Outcome]:
    """What becomes of each of them."""
    return _Standing(trophies, holder, past, before, as_of).outcomes()
