"""The series a player watched whole, and the seasons within a day, that the libraries hold no more.

Each is told by its episodes, whatever it is renamed, identified as or made again. One kept
(``models.portal.finished_series``) counts as long as every play that proved it does.
"""
from collections import Counter, defaultdict
from collections.abc import Hashable, Iterable, Sequence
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
    def episodes(self) -> set[Hashable]:
        """A season is told from its whole series, not from the number it bears: the library can number it anew."""
        return {(bool(self.season_number), *_tell(play)) for play in self.watched}


def _tell(play: FinishedPlay) -> tuple[Hashable, ...]:
    """An episode by its file, that a series made again or numbered anew keeps: its own title and its length. By the
    very play when one is missing: « Episode 1 » is anybody's, and no list says so in every language."""
    title = own_title(play.item_name)
    if title and play.length_ticks:
        return title, play.length_ticks
    return (play.session_key,)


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
            episodes = other.episodes
            for episode in episodes:
                self._owners[episode].append(len(self._sizes))
            self._sizes.append(len(episodes))
        self._to_index = []
        episodes = one.episodes
        shared = Counter(owner for episode in episodes for owner in self._owners.get(episode, ()))
        return any(2 * count >= min(self._sizes[owner], len(episodes)) for owner, count in shared.items())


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
