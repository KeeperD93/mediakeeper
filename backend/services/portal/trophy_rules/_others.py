"""What everybody else on the instance was watching, for the rules that look at them."""
from bisect import bisect_left
from collections.abc import Collection, Iterable, Iterator, Sequence
from dataclasses import dataclass
from datetime import datetime
from functools import cached_property
from itertools import accumulate
from operator import attrgetter
from typing import Generic, NamedTuple, TypeVar

Start = TypeVar("Start", bound=datetime | None, default=datetime | None, covariant=True)


class OtherPlay(NamedTuple, Generic[Start]):
    """A play of anybody else, as far as a rule may look at it: its two moments, unless it needs their
    titles too (``Need.THEIR_TITLES``)."""

    item_id: str
    started_at: Start
    # Its end, or the last moment it was seen playing while it runs.
    until: datetime
    # When it reached the end of its title, or may have.
    completed_at: datetime | None = None
    watched_seconds: int = 0
    measured: bool = True
    # Whether ``completed_at`` is only that: nobody knows how long the title lasts.
    may_have_ended: bool = False


type DatedOtherPlay = OtherPlay[datetime]


class Timeline:
    """Plays by start, to find those running at some time without going through all of them."""

    def __init__(self, plays: Iterable[DatedOtherPlay]) -> None:
        self._plays = sorted(plays, key=attrgetter("started_at"))
        self._starts = [play.started_at for play in self._plays]
        # The latest end among the plays begun by each start.
        self._last_seen = list(accumulate((play.until for play in self._plays), max))

    def between(self, since: datetime, until: datetime) -> Iterator[DatedOtherPlay]:
        begun = bisect_left(self._starts, until)
        while begun and self._last_seen[begun - 1] > since:
            begun -= 1
            if self._plays[begun].until > since:
                yield self._plays[begun]


@dataclass(frozen=True)
class Others:
    """Everybody else on the instance: what they watch, music and the titles the admin left out aside."""

    plays: Sequence[OtherPlay] = ()

    @cached_property
    def dated(self) -> list[DatedOtherPlay]:
        dated: list = [play for play in self.plays if play.started_at is not None]
        return dated

    @cached_property
    def has_undated_plays(self) -> bool:
        return any(play.started_at is None for play in self.plays)

    @cached_property
    def since(self) -> datetime | None:
        """When anybody else first played."""
        return min((play.started_at for play in self.dated), default=None)

    @cached_property
    def timeline(self) -> Timeline:
        return Timeline(self.dated)


class Everybody(NamedTuple):
    """Every play on the instance, the oldest first, and the ``(media server id, name)`` each bears."""

    plays: Sequence[OtherPlay]
    bearers: Sequence[tuple[str, str]]

    def but(self, theirs: Collection[tuple[str, str]]) -> Others:
        """The others, for the player who bears ``theirs``."""
        return Others([play for play, bearer in zip(self.plays, self.bearers, strict=True) if bearer not in theirs])
