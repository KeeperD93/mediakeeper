"""What a recalculation finds for one player: nothing of it is written here."""
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime

from constants.full_recalc import KeptBecause, TakenBecause
from services.portal.watch_xp_recalc import LedgerRow
from services.portal.watch_xp_recalc import PlayerPlan as WatchPlan
from services.portal.xp import level_from_xp


@dataclass(frozen=True)
class Given:
    achievement_id: str
    # Empty when nothing says for certain which day it was earned.
    at: datetime | None
    # Nothing when a row of the ledger pays it already.
    xp: int
    # How far they are, as a check would write it.
    progress: int


@dataclass(frozen=True)
class Redated:
    """Kept, on the day it was really earned, with the XP it is worth without a bonus."""

    achievement_id: str
    was: datetime
    at: datetime | None
    xp_moves: int


@dataclass(frozen=True)
class Taken:
    achievement_id: str
    # What was found, out of what it asks for: what the sentence of the screen says.
    found: int
    asked: int
    reason: TakenBecause
    xp: int
    # How far they are today, when it is something else: a run that is over, a series that goes on.
    today: int | None = None

    @property
    def progress(self) -> int:
        """What to show of it from now on."""
        return self.found if self.today is None else self.today


@dataclass(frozen=True)
class Kept:
    """No longer proved, and left as it is."""

    achievement_id: str
    reason: KeptBecause


@dataclass(frozen=True)
class PlayerPlan:
    user_id: int
    xp: int
    level: int
    given: tuple[Given, ...] = ()
    redated: tuple[Redated, ...] = ()
    taken: tuple[Taken, ...] = ()
    kept: tuple[Kept, ...] = ()
    # Held, and nothing can be said of them today: the libraries, or TMDB, have not told everything.
    not_reviewed: tuple[str, ...] = ()
    # The watch XP that goes and comes; none for whoever never had any.
    watch: WatchPlan | None = None
    # Of the rows that go, those that alone tell of a play that is gone.
    last_traces: tuple[LedgerRow, ...] = ()
    # Equipped, and no longer theirs: column -> what is left.
    decorations: Mapping[str, object] = field(default_factory=dict)
    # Trophy to earn -> the progress shown so far, the progress found, when it goes down.
    lower: Mapping[str, tuple[int, int]] = field(default_factory=dict)
    # Of the series they watched, those nobody has found the number of, that no library holds.
    series_to_find: frozenset[str] = frozenset()

    @property
    def total_xp(self) -> int:
        """Less what goes, plus what comes: it can fall below nothing, that a player cannot."""
        moved = sum(row.xp for row in self.watch.inserted) - sum(row.xp for row in self.watch.deleted) if self.watch else 0
        return (
            self.xp + moved + sum(one.xp for one in self.given) + sum(one.xp_moves for one in self.redated)
            - sum(one.xp for one in self.taken)
        )

    @property
    def xp_after(self) -> int:
        return max(0, self.total_xp)

    @property
    def level_after(self) -> int:
        return level_from_xp(self.xp_after)

    @property
    def is_empty(self) -> bool:
        """Whether there is nothing to write."""
        return not (self.given or self.redated or self.taken or self.decorations or self.watch and self.watch.changed)
