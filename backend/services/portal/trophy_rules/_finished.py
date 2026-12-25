"""The series a player watched whole, and the seasons within a day, that the libraries hold no more.

Each is told by its episodes, whatever it is renamed, identified as or made again. One kept
(``models.portal.finished_series``) counts as long as every play that proved it does.
"""
import re
from collections import Counter, defaultdict
from collections.abc import Hashable, Iterable, Sequence
from itertools import chain
from typing import NamedTuple

from services.title_evidence import own_title

from ._play import FinishedPlay, plain_name

_NUMBERED = "tmdb:"


def key_of_number(tmdb_id: Hashable) -> str:
    """No name reads so: ``plain`` leaves letters and digits alone."""
    return f"{_NUMBERED}{tmdb_id}"


class Kept(NamedTuple):
    """One of them as the database holds it, under the names of ``FinishedSeries``."""

    series_key: str
    season_number: int
    plays: frozenset[str]


class Finished(NamedTuple):
    """One of them, by a play of each episode."""

    series_key: str
    season_number: int
    watched: Sequence[FinishedPlay]
    # Every name it goes by, as ``plain`` reads them.
    names: frozenset[str]

    @classmethod
    def of(cls, series_key: str, season_number: int, plays: Iterable[FinishedPlay], names: Iterable[str | None] = ()) -> "Finished":
        plays = list(plays)
        known = {*names, *(plain_name(play.series_name) for play in plays)}
        if not series_key.startswith(_NUMBERED):
            known.add(series_key)
        return cls(series_key, season_number, plays, frozenset(name for name in known if name))

    @property
    def is_numbered(self) -> bool:
        return self.series_key.startswith(_NUMBERED)

    @property
    def series_name(self) -> str:
        return next((play.series_name for play in reversed(self.watched) if play.series_name), "")

    @property
    def plays(self) -> frozenset[str]:
        return frozenset(play.session_key for play in self.watched)

    @property
    def told_by(self) -> tuple[set[Hashable], ...]:
        """Its episodes by their plays, that a season numbered anew keeps, then by their files, that a series made again
        does: own title and length, at their place, or at any other unless these titles are one but for a number, « Episode 1 »
        in a language no list knows: every season has them. A season is told from its whole series."""
        whole = not self.season_number
        filed = [(play, title) for play in self.watched if play.length_ticks and (title := own_title(play.item_name))]
        words = Counter(_unnumbered(title) for _, title in filed)
        return (
            {(whole, play.session_key) for play in self.watched},
            {(whole, title, play.length_ticks, play.season_number, play.episode_number) for play, title in filed},
            {(whole, title, play.length_ticks) for play, title in filed if words[_unnumbered(title)] == 1},
        )


def _unnumbered(title: str) -> str:
    return re.sub(r"\d+", "", title)


def still_finished(kept: Iterable[Kept], finished: Iterable[FinishedPlay]) -> list[Finished]:
    """Those kept whose every play still counts: none was erased, left out, or given to somebody else."""
    plays = {play.session_key: play for play in finished}
    return [
        Finished.of(one.series_key, one.season_number, (plays[key] for key in sorted(one.plays)))
        for one in kept if one.plays <= plays.keys()
    ]


class Known:
    """Tells whether a series, or a season, is one of those it was given."""

    def __init__(self, found: Iterable[Finished]) -> None:
        self._keys: set[Hashable] = set()
        self._names: set[Hashable] = set()
        self._to_index: list[Finished] = []
        self._sizes: list[int] = []
        # Which of them hold each episode.
        self._owners: dict[Hashable, list[int]] = defaultdict(list)
        for one in found:
            self.add(one)

    def add(self, one: Finished) -> None:
        self._keys.add((one.season_number, one.series_key))
        self._names.update((one.season_number, name) for name in one.names)
        self._to_index.append(one)

    def holds(self, one: Finished) -> bool:
        """One number, or one name when either has no number, since two series can share a name; or the same episodes."""
        named = self._keys if one.is_numbered else self._names
        return (
            (one.season_number, one.series_key) in self._keys
            or any((one.season_number, name) in named for name in one.names)
            or self.holds_the_episodes_of(one)
        )

    def holds_the_episodes_of(self, one: Finished) -> bool:
        """Half of the shorter of the two: some files get replaced, and a season can have come or gone since."""
        for other in self._to_index:  # Rarely asked: comparing titles is what takes time here.
            for episode in chain(*other.told_by):
                self._owners[episode].append(len(self._sizes))
            self._sizes.append(len(other.watched))
        self._to_index = []
        return any(
            2 * count >= min(self._sizes[owner], len(one.watched)) for episodes in one.told_by
            for owner, count in Counter(owner for episode in episodes for owner in self._owners.get(episode, ())).items()
        )


def with_others(found: Iterable[Finished], others: Iterable[Finished]) -> list[Finished]:
    """``found``, then each of the ``others`` that is none of those before it."""
    every = list(found)
    known = Known(every)
    # Those with a number first: next to them, one without says less.
    for one in sorted(others, key=lambda one: not one.is_numbered):
        if not known.holds(one):
            every.append(one)
            known.add(one)
    return every
