"""When the titles played left their libraries, and what it says of those that hold the same files today: one that was there
beside them is a copy, one that came since can be them, made again or put away."""
from collections import defaultdict
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum, auto
from itertools import batched
from typing import cast

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.datetimes import assume_utc
from models.library_title import LibraryTitle
from models.playback_stats import LibraryCache, PlaybackSession
from services.stats_aggregator.recreated._journal import CHUNK
from services.stats_aggregator.recreated._played import Group, Past

# The media server can show a title under its new id a little before it drops the former.
_ALONG = timedelta(hours=2)
# What is put away shows in its other library soon after it left the first one.
_IN_ITS_STEAD = timedelta(hours=6)
# The libraries a title is in, and when each saw it first.
type Shelves = Mapping[str, datetime]


class Told(Enum):
    """What the days say of a series that holds the files played."""

    # It was there beside the one played, that can still come back.
    COPY = auto()
    # It may have been: the libraries forgot when what it holds left. Or it is the one played, put away little by little.
    DOUBT = auto()
    # Nothing says that it was.
    NO_COPY = auto()


def _days_that_tell(left: Shelves, shelves: Shelves) -> Collection[datetime]:
    """When what holds the file played came to the libraries the title did not leave. In those it left, the day proves
    nothing: made again, a film keeps that of the one before. Unless it lacks one of them: made again, it would be in each."""
    elsewhere = [day for library_id, day in shelves.items() if library_id not in left]
    return elsewhere or ([] if left.keys() <= shelves.keys() else shelves.values())


def was_beside(left: Shelves, shelves: Shelves) -> bool:
    """Whether what holds the file played was there with it: the title played can still come back, or be on its way
    under another id."""
    days = _days_that_tell(left, shelves)
    return bool(left and days) and min(days) < max(left.values())


def _came_in_its_stead(left: Shelves, shelves: Shelves) -> bool:
    """Whether the file came after the last time it was seen where it left, and soon after. Any sooner or later, it can be
    a copy that somebody has just completed."""
    days, gone = _days_that_tell(left, shelves), max(left.values())
    return bool(days) and gone + _ALONG < min(days) <= gone + _IN_ITS_STEAD


@dataclass(frozen=True)
class Departures:
    """From which libraries the titles played left, and when, as long as these remember them: a week."""

    left: Mapping[str, Shelves] = field(default_factory=dict)
    # The last series of each name played, watched or not: made again since, it has another id.
    of_name: Mapping[str | None, Shelves] = field(default_factory=dict)

    def last_of(self, group: Group) -> Shelves:
        """When the last of its series left each library: what they no longer remember left by then."""
        last = dict(self.of_name.get(group.key, {}))
        for item_id in group.items:
            _keep_last(last, self.left.get(item_id, {}))
        return last

    def told_of(self, group: Group, held: Collection[tuple[str, Shelves]]) -> Told:
        """``held``: each id played, next to where the series looked at holds its file. Told by each: an episode deleted
        long before, or left in the library of the copy, says nothing of the others."""
        known = [(self.left[item_id], shelves) for item_id, shelves in held if item_id in self.left]
        forgotten = [shelves for item_id, shelves in held if item_id not in self.left]
        if any(was_beside(left, shelves) for left, shelves in known):
            return Told.COPY
        last = self.last_of(group)
        # What left last came there in its stead: the rest had been put away before.
        if any(max(left.values()) >= max(last.values()) - _ALONG and _came_in_its_stead(left, shelves) for left, shelves in known):
            return Told.NO_COPY
        return Told.DOUBT if any(was_beside(last, shelves) for shelves in forgotten) else Told.NO_COPY


def _keep_last(last: dict[str, datetime], days: Shelves) -> None:
    for library_id, day in days.items():
        last[library_id] = max(day, last.get(library_id, day))


def _still_read(days: Shelves, read: Collection[str]) -> Shelves:
    """Nothing is made again in a library that is no more: it only tells of what was nowhere else."""
    return {library_id: day for library_id, day in days.items() if library_id in read} or days


async def read_departures(db: AsyncSession, pasts: Collection[Past]) -> Departures:
    """``pasts``: those the server no longer knows. A library that could not be read whole since goes on holding them."""
    read = {lib_id: assume_utc(at) for lib_id, at in await db.execute(select(LibraryCache.lib_id, LibraryCache.listed_at))}
    last = max(at for at in read.values() if at)
    left: dict[str, dict[str, datetime]] = defaultdict(dict)
    watched: dict[str, datetime] = {}
    title, play = LibraryTitle, PlaybackSession

    def left_since(library_id: str, missed: int) -> datetime:
        """One reading an hour, of a library that is no more as well. Never read whole, it tells no day: the title can
        have just left."""
        return (read.get(library_id) or last) - timedelta(hours=missed) - _ALONG

    # Of a series, once nothing of it is there.
    of_name: dict[str | None, dict[str, datetime]] = defaultdict(dict)
    for some in batched({past.key for past in pasts} - {None}, CHUNK, strict=False):
        for key, library_id, missed in await db.execute(
            select(title.series_key, title.library_id, func.min(title.missed_readings))
            .where(title.series_key.in_(some)).group_by(title.series_key, title.series_id, title.library_id).having(func.min(title.missed_readings) > 0)
        ):
            _keep_last(of_name[key], {library_id: left_since(library_id, missed)})
    played = {past.item_id: past for past in pasts}
    for some in batched(played, CHUNK, strict=False):
        for row in await db.execute(
            select(title.item_id, title.library_id, title.missed_readings, title.season_number, title.episode_number, title.runtime_ticks)
            .where(title.item_id.in_(some))
        ):
            past = played[row.item_id]
            # Installed again, the server can have dealt its id to another title since, in any library.
            if (row.season_number, row.episode_number) in past.numbers or row.runtime_ticks in past.clues.runtimes:
                left[row.item_id][row.library_id] = left_since(row.library_id, row.missed_readings)
        for item_id, library_id, at in await db.execute(
            select(play.item_id, play.library_id, func.max(play.started_at)).where(play.item_id.in_(some)).group_by(play.item_id, play.library_id)
        ):
            if library_id in read and not read[library_id]:
                left[item_id].setdefault(library_id, last - _ALONG)
            if at:
                day = cast(datetime, assume_utc(at)) - _ALONG
                watched[item_id] = max(day, watched.get(item_id, day))
    # Whatever its library says, it was there when it was last watched.
    return Departures({
        item_id: {library_id: max(day, watched.get(item_id, day)) for library_id, day in _still_read(days, read).items()} for item_id, days in left.items()
    }, {key: _still_read(days, read) for key, days in of_name.items()})
