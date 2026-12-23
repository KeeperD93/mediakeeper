"""What a trophy rule answers: how far a player is, and when each step was taken."""
from collections import Counter
from collections.abc import Hashable, Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime

type Moments = Sequence[datetime | None]


@dataclass(frozen=True, slots=True)
class Progress:
    """One moment per step, so a value and the date of a threshold can never disagree.

    ``None`` stands for a step whose date is not known for certain: a date close to the true one
    would stay for good once written. ``record`` serves a value that can
    fall back, like a run of days: the moment each length was first reached, for a tier to
    stay earned once the run is over. Left empty, only today's value counts.
    """

    steps: Moments = ()
    record: Moments = ()

    @property
    def value(self) -> int:
        return len(self.steps)

    def known_until(self, doubt: datetime) -> "Progress":
        """Without the dates after ``doubt``, when something unknown may have counted."""
        return Progress(known_until(self.steps, doubt), known_until(self.record, doubt))

    def toward(self, threshold: int) -> int:
        """The progress to store for a tier: the best run when it reached it, else today's value."""
        return len(self._moments(threshold))

    def met(self, threshold: int) -> bool:
        return self.toward(threshold) >= threshold

    def reached(self, threshold: int) -> datetime | None:
        """When the tier was earned; ``None`` when it is not, or when its date is unknown."""
        moments = self._moments(threshold)
        return moments[threshold - 1] if len(moments) >= threshold else None

    def _moments(self, threshold: int) -> Moments:
        return self.record if len(self.record) >= threshold else self.steps


def known_until(moments: Moments, doubt: datetime | None) -> Moments:
    """The same steps, those after ``doubt`` left without a date."""
    return moments if doubt is None else [moment if moment and moment <= doubt else None for moment in moments]


def in_order(moments: Iterable[datetime | None]) -> Moments:
    """Oldest first. One unknown date could come anywhere, and then none has a certain place."""
    moments = list(moments)
    known = [moment for moment in moments if moment is not None]
    return sorted(known) if len(known) == len(moments) else [None] * len(moments)


def once(moments: Iterable[datetime | None], steps: int = 1) -> Progress:
    """A yes-or-no rule, met at the first of ``moments``: it takes all its ``steps`` at once."""
    for moment in moments:
        return Progress((moment,) * steps)
    return Progress()


def first_times(dated: Iterable[tuple[Hashable, datetime | None]]) -> list[datetime | None]:
    """One moment per different thing: the first time it comes."""
    seen: dict[Hashable, datetime | None] = {}
    for thing, moment in dated:
        seen.setdefault(thing, moment)
    return list(seen.values())


def nth_times(dated: Iterable[tuple[Hashable, datetime | None]], count: int) -> list[datetime | None]:
    """One moment per thing that comes ``count`` times: the last of these."""
    times: Counter[Hashable] = Counter()
    reached = []
    for thing, moment in dated:
        times[thing] += 1
        if times[thing] == count:
            reached.append(moment)
    return reached


def nth_different(dated: Iterable[tuple[Hashable, datetime | None]], count: int) -> list[datetime | None]:
    """The first time the ``count``-th different thing comes, alone in its list; empty when it never does."""
    return first_times(dated)[count - 1:count]


def adds_up_to(dated: Iterable[tuple[int, datetime | None]], target: int) -> list[datetime | None]:
    """The moment the amounts add up to ``target``, alone in its list; an empty one when they never do."""
    total = 0
    for amount, moment in dated:
        total += amount
        if total >= target:
            return [moment]
    return []
