"""What the libraries hold, title by title, and which of these titles are one work.

A work has several of them: a copy in each library, a file replaced, the same series on a media
server installed again. When nothing says whether two are one, they stay two: whoever has seen the
first is still asked for the second.
"""
from collections import defaultdict
from collections.abc import Collection, Hashable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import NamedTuple

from sqlalchemy import Row

from constants.libraries import SETTLED_READINGS
from services.title_evidence import Clues, compare_series

from ._play import EPISODE

type Work = tuple[Hashable, ...]
type Series = tuple[str, Hashable]
# The episodes of one series, by season and number.
type _Places = dict[tuple[int | None, int | None], Row]

# How long a series has to stay as it is before a season, or the whole of it, is judged: an episode
# that has just come out, or just arrived, says that others may follow.
SETTLING = timedelta(days=14)
_BY_NUMBER, _BY_NAME = "number", "name"
_STALE_AFTER = timedelta(hours=24)
_FILMS_ONLY = "movies"
# In a row, that brought no title.
_QUIET_READINGS = 6


class Library(NamedTuple):
    """A library of films, of series or of both, and how well it is known (``LibraryCache``)."""

    lib_id: str
    collection_type: str | None
    listed_at: datetime | None
    complete_readings: int | None
    quiet_readings: int

    @property
    def may_hold_series(self) -> bool:
        return self.collection_type != _FILMS_ONLY

    @property
    def is_settled(self) -> bool:
        """Read in full often enough for nothing to be missing from it, a disk or a folder."""
        return (self.complete_readings or 0) >= SETTLED_READINGS

    def is_fresh(self, now: datetime) -> bool:
        """Either way round: read once under a clock ahead, a library the media server refuses from
        then on would look fresh until that day."""
        return self.listed_at is not None and abs(now - self.listed_at) < _STALE_AFTER

    def is_all_there(self, now: datetime) -> bool:
        """And it is not filling up: some titles come an hour or two after the others."""
        return self.is_settled and self.is_fresh(now) and self.quiet_readings >= _QUIET_READINGS


@dataclass(frozen=True)
class Inventory:
    """The part of the libraries one player can be judged on."""

    libraries: Sequence[Library] = ()
    # Every episode of the series they watched, and all that the libraries in ``whole`` hold: rows of
    # ``LibraryTitle``.
    titles: Sequence[Row] = ()
    whole: Collection[str] = frozenset()
    # Whether the oldest title was listed long enough ago: the first reading dates all it finds.
    has_aged: bool = False
    # What the title index says of the series, by id: its TMDB number and its name.
    index: Mapping[str, tuple[int, str | None]] = field(default_factory=dict)
    # ``(TMDB number, season)`` of those an episode is announced for, or just came out of. ``None``: nobody knows.
    awaited: Collection[tuple[int, int]] | None = frozenset()


def clues_of(title: Row) -> Clues:
    return Clues.of([title.name], [title.runtime_ticks])


def _are_one(one: _Places, other: _Places) -> bool | None:
    """Two series of one name, by the episodes at the same places. ``None`` when nothing tells."""
    return compare_series([(clues_of(one[place]), clues_of(title)) for place, title in other.items() if place in one]).same


class Works:
    """Tells which work a title is. Nowhere else is it decided that two of them are one."""

    def __init__(self, titles: Sequence[Row], index: Mapping[str, tuple[int, str | None]]) -> None:
        self._numbers: dict[str, set[int]] = defaultdict(set)
        names: dict[int, set[str]] = defaultdict(set)
        numbered: dict[str, _Places] = defaultdict(dict)
        alone: dict[tuple[str, str], _Places] = defaultdict(dict)
        episodes = [title for title in titles if title.item_type == EPISODE]
        for title in episodes:
            if title.tmdb_id:
                names[title.tmdb_id].add(title.series_key)
            place = title.season_number, title.episode_number
            if title.series_key and title.tmdb_id:
                self._numbers[title.series_key].add(title.tmdb_id)
                numbered[title.series_key][place] = title
            elif title.series_key:
                alone[title.series_key, title.series_id][place] = title

        # A number under two names: a series renamed, or one that was taken for another. Only the index
        # tells, once it has read that series again under the name it bears today.
        self._misnumbered = {
            title.series_id for title in episodes
            if title.tmdb_id and len(names[title.tmdb_id]) > 1 and not title.missed_readings
            and index.get(title.series_id) != (title.tmdb_id, title.series_key)
        }
        # Without a number, next to a series of the same name that has one: its episodes say if it is that one.
        same = {
            (name, series_id): series_id in {title.series_id for title in numbered[name].values()} or _are_one(numbered[name], own)
            for (name, series_id), own in alone.items() if len(self._numbers.get(name, ())) == 1
        }
        self._numbered = {series for series, answer in same.items() if answer}
        untold = {name for (name, _), answer in same.items() if answer is None}
        told_apart = {name for (name, _), answer in same.items() if answer is False} - untold
        # Two of them without a number are one under one name, unless their episodes say otherwise.
        self._rank: dict[tuple[str, str], int] = {}
        namesakes: dict[str, list[_Places]] = defaultdict(list)
        for (name, series_id), own in alone.items():
            if (name, series_id) not in self._numbered:
                known = namesakes[name]
                rank = next((rank for rank, other in enumerate(known) if _are_one(other, own) is not False), len(known))
                if rank == len(known):
                    known.append({})
                known[rank] |= own
                self._rank[name, series_id] = rank
        self._uncertain: Collection[Series] = {(_BY_NUMBER, number) for name in untold for number in self._numbers[name]} | {
            (_BY_NAME, (name, rank)) for name in self._numbers.keys() - told_apart for rank in range(len(namesakes[name]) or 1)
        }

    def series_of(self, title: Row) -> Series:
        name, series_id = title.series_key, title.series_id
        if series_id not in self._misnumbered:
            if title.tmdb_id:
                return _BY_NUMBER, title.tmdb_id
            if (name, series_id) in self._numbered:
                return _BY_NUMBER, next(iter(self._numbers[name]))
        return (_BY_NAME, (name, self._rank.get((name, series_id), 0))) if name else ("id", series_id or title.id)

    def is_certain(self, series: Series) -> bool:
        """Whether nothing listed apart from it could be some more of it."""
        return series not in self._uncertain

    def of(self, title: Row) -> Work | None:
        """``None`` for a special, that nothing asks for."""
        if title.item_type != EPISODE:
            return ("film", title.tmdb_id) if title.tmdb_id else ("title", title.id)
        if title.season_number == 0:
            return None
        if None in (title.season_number, title.episode_number):
            return "title", title.id
        return *self.series_of(title), title.season_number, title.episode_number
