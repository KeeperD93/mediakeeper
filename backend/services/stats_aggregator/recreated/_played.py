"""What the history holds of the titles the server dropped, and which of them were one series.

Two series can bear one name: the plays tell them apart by the id their series had, when they know it.
"""
from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping, Set
from dataclasses import dataclass
from functools import cached_property

from sqlalchemy import Row

from constants.stats_repair import NOTHING_TO_MATCH_ON, TITLE_UNCERTAIN
from services.portal.named_ids import is_named
from services.stats_aggregator.libraries._listing import series_key
from services.stats_aggregator.recreated._lookup import MOVIE, Number
from services.title_evidence import Clues

EPISODE = "Episode"
# Where a file stands in its series, and how long it lasts, to the tick.
type File = tuple[Number, int]


def clues_of(rows: Iterable[Row]) -> Clues:
    rows = list(rows)
    return Clues.of(
        (row.item_name for row in rows), (row.runtime_ticks for row in rows), (row.file_name for row in rows),
    )


@dataclass(frozen=True)
class Past:
    """An id, with every row the history holds under it."""

    item_id: str
    rows: list[Row]

    def values(self, name: str) -> set:
        return {getattr(row, name) for row in self.rows}

    @property
    def title(self) -> str:
        return self.rows[-1].series_name or self.rows[-1].item_name

    @property
    def doubt(self) -> str:
        """Why the id cannot even be searched for, or ``""``."""
        if not self.values("item_type") <= {MOVIE, EPISODE}:
            return NOTHING_TO_MATCH_ON
        # An id given to another title since, by a server installed again.
        if len({(row.item_type, series_key(row.series_name)) for row in self.rows}) > 1 or len(self.series_ids) > 1:
            return TITLE_UNCERTAIN
        return "" if all(self.values("series_name" if self.is_episode else "item_name")) else NOTHING_TO_MATCH_ON

    @cached_property
    def key(self) -> str | None:
        """The name of its series, spelling aside."""
        return series_key(self.rows[0].series_name)

    @cached_property
    def clues(self) -> Clues:
        return clues_of(self.rows)

    @property
    def is_episode(self) -> bool:
        return self.rows[0].item_type == EPISODE

    @cached_property
    def clues_at(self) -> Mapping[Number, Clues]:
        """What is known of it under each number it was played with."""
        rows_at = defaultdict(list)
        for row in self.rows:
            rows_at[row.season_number, row.episode_number].append(row)
        return {number: clues_of(rows) for number, rows in rows_at.items()}

    @property
    def numbers(self) -> Collection[Number]:
        return self.clues_at.keys()

    @cached_property
    def series_ids(self) -> set[str]:
        """What the server called its series. Not an id of ours, that only says its name; and an import can bear
        that of the series in place of the episode."""
        known = {row.series_id for row in self.rows if row.series_id and not is_named(row.series_id)}
        return known or {self.item_id for row in self.rows if row.bears_its_series}


@dataclass(frozen=True)
class Group:
    """The episodes of one series, as far as the history tells."""

    key: str | None
    # What the server called it, when it is known.
    series_id: str | None
    pasts: list[Past]

    @property
    def name(self) -> str:
        return self.pasts[0].rows[0].series_name

    @cached_property
    def names(self) -> set[str]:
        """Every spelling of its name."""
        return {name for past in self.pasts for name in past.values("series_name")}

    @cached_property
    def items(self) -> set[str]:
        return {past.item_id for past in self.pasts}

    @cached_property
    def places(self) -> list[tuple[Number, Clues]]:
        """Where each id stood, and what is known of it: when it was that of a single episode."""
        return [(number, past.clues) for past in self.pasts if len(past.numbers) == 1 for number in past.numbers if None not in number]

    @cached_property
    def files(self) -> list[tuple[str, File]]:
        """Each id, next to the files it was played from."""
        return [(past.item_id, (number, length)) for past in self.pasts for number in past.numbers for length in past.clues.measured]

    @cached_property
    def played(self) -> int:
        """How many episodes: an import can give them all one id, and a series made again twice two ids to each."""
        return len({number for past in self.pasts for number in past.numbers})

    @cached_property
    def ids(self) -> set[str]:
        """Every id its plays bear, ours included."""
        return {self.series_id, *(series_id for past in self.pasts for series_id in past.values("series_id"))} - {None}


def by_item(rows: Iterable[Row]) -> list[Past]:
    rows_of = defaultdict(list)
    for row in rows:
        rows_of[row.item_id].append(row)
    return [Past(item_id, rows) for item_id, rows in rows_of.items()]


def ids_by_name(history: Iterable[Past]) -> Mapping[str | None, Set[str]]:
    """Every id of series the ``history`` knows of under each name."""
    ids = defaultdict(set)
    for past in history:
        if past.is_episode:
            ids[past.key] |= past.series_ids
    return ids


def group_by_series(
    episodes: Iterable[Past], ids: Mapping[str | None, Set[str]], still_there: Collection[str],
) -> list[Group]:
    """``episodes``, by the name and the id of their series. Without an id, one goes with the others when the history
    knows of a single one under that name (``ids``), else with those that have none. Not with those of a series that
    is ``still_there``: that one never moved, and they may be of another that did."""
    groups = defaultdict(list)
    for past in episodes:
        known = past.series_ids or (ids[past.key] - set(still_there) if len(ids[past.key]) == 1 else set())
        groups[past.key, next(iter(known), None)].append(past)
    return [Group(key, series_id, pasts) for (key, series_id), pasts in groups.items()]
