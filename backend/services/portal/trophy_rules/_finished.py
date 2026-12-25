"""The series a player watched whole, and the seasons within a day, that the libraries hold no more.

Each is told by the plays that prove it: whatever a series is renamed, identified as or made again,
these plays are of it. One kept (``models.portal.finished_series``) counts as long as they all do.
"""
from collections.abc import Hashable, Iterable
from typing import NamedTuple

from ._play import FinishedPlay, plain_name

_NUMBERED = "tmdb:"


def key_of_number(tmdb_id: Hashable) -> str:
    """No name reads so: ``plain`` leaves letters and digits alone."""
    return f"{_NUMBERED}{tmdb_id}"


class Finished(NamedTuple):
    """One of them, under the names of ``FinishedSeries``."""

    series_key: str
    season_number: int
    series_name: str
    plays: frozenset[str]
    # Every name it goes by, as ``plain`` reads them.
    names: frozenset[str]

    @classmethod
    def of(cls, series_key: str, season_number: int, plays: Iterable[FinishedPlay], names: Iterable[str | None] = ()) -> "Finished":
        """``plays``: one for each episode."""
        plays = list(plays)
        named = [play.series_name for play in plays if play.series_name]
        return cls(
            series_key, season_number, named[-1] if named else "", frozenset(play.session_key for play in plays),
            frozenset(map(plain_name, named)).union(name for name in names if name),
        )

    @property
    def is_numbered(self) -> bool:
        return self.series_key.startswith(_NUMBERED)


def with_others(found: Iterable[Finished], others: Iterable[Finished]) -> list[Finished]:
    """``found``, then each of the ``others`` that is none of those before it. Two are one when a play proves
    both, when they bear one number, or one name and either has no number: two series can share a name."""
    every: list[Finished] = []
    keys: set[Hashable] = set()
    names: set[Hashable] = set()
    plays: set[Hashable] = set()

    def add(one: Finished) -> None:
        every.append(one)
        plays.update((one.season_number, play) for play in one.plays)
        keys.add((one.season_number, one.series_key))
        names.update((one.season_number, name) for name in one.names)

    for one in found:
        add(one)
    # Those with a number first: next to them, one without says less.
    for one in sorted(others, key=lambda one: not one.is_numbered):
        season = one.season_number
        if (
            plays.isdisjoint((season, play) for play in one.plays)
            and (season, one.series_key) not in keys
            and (keys if one.is_numbered else names).isdisjoint((season, name) for name in one.names)
        ):
            add(one)
    return every
