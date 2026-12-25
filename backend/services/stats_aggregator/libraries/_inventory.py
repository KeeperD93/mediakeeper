"""Keeps ``library_titles``: each title of each library, as the hourly pass reads them.

Writing a title that is there is safe whatever the reading missed: it only asks more of whoever
wants the whole library. Taking one away is not: a disk that comes unplugged empties a library, and
the media server goes on answering for it. A title leaves once enough complete readings missed it.
"""
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from itertools import batched
from typing import cast

from sqlalchemy import Delete, Row, Table, Update, delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from constants.libraries import LISTED_COLLECTION_TYPES, SETTLED_READINGS
from core.database import insert_into, release_connection
from core.datetimes import assume_utc, to_utc
from models.library_title import LibraryTitle
from models.playback_stats import LibraryCache
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from services.title_evidence import Clues, plain, same_episode, same_runtime

from ._listing import EPISODE, Listed, Listing, MediaServer, series_key

_TITLES = cast(Table, LibraryTitle.__table__)
_KEY = ("library_id", "item_id")
_AT_ONCE = 2000
# Titles enough to tell a library.
_TELL_IT = 100
_MISS = update(_TITLES).values(missed_readings=_TITLES.c.missed_readings + 1)
# Closer than this, two readings count as one: a server that keeps restarting reads every minute.
# The hourly pass never comes that soon.
_ONE_READING = timedelta(minutes=50)
# A clock that says earlier is wrong for certain: a machine can start in 2000, and stay there for hours.
_CLOCK_IS_SET = datetime(2026, 1, 1, tzinfo=UTC)
# How long the media server can take to open a file it has just found.
_TO_OPEN = timedelta(days=1)


@dataclass(frozen=True)
class Reading:
    """One pass over the libraries."""

    now: datetime
    # The last reading of any library that counted, before this one.
    last: datetime | None
    # What the title index says of a film or of a series, by its id: its TMDB id and its name. As it
    # is: comparing tens of thousands of names in one go would hold everybody else back.
    index: Mapping[str, tuple[int, str]]

    def tmdb_id(self, item_id: str, title: Listed) -> int | None:
        """Under the same name only: once its id is given to another title, the index goes on
        answering for the first until its next pass."""
        if title.item_type == EPISODE:
            tmdb_id, name = self.index.get(title.series_id or "", (None, None))
            return tmdb_id if series_key(name) == title.series_key else None
        tmdb_id, name = self.index.get(item_id, (None, None))
        return tmdb_id if _same_name(name, title.name) else None

    def counts_after(self, last: datetime | None) -> bool:
        """Whether a title it does not show is missed once more. Either way round: a clock can go back.
        Not that far: the next reading would take the day it says for that of the last one."""
        last = assume_utc(last)
        return self.now >= _CLOCK_IS_SET and (last is None or abs(self.now - last) >= _ONE_READING)

    @property
    def arrival(self) -> datetime:
        """When what it shows for the first time came, the first of all included: the day the media
        server says can be that of the file. Not before the last reading: a server can start with
        its clock years behind."""
        return max(self.now, self.last or self.now)


async def start_reading(db: AsyncSession, now: datetime) -> Reading:
    last = assume_utc(await db.scalar(select(func.max(LibraryCache.listed_at))))
    known = await db.execute(select(EmbyTmdbIndex.emby_item_id, EmbyTmdbIndex.tmdb_id, EmbyTmdbIndex.title))
    return Reading(now, last, {item_id: (tmdb_id, name) for item_id, tmdb_id, name in known})


async def is_still_the_same(db: AsyncSession, server: MediaServer, lib_id: str) -> bool:
    """Whether a library whose name changed is the one known by that id: installed again, the media server
    deals its ids anew. The same holds mostly titles known of it. Without any, nothing says it is."""
    await release_connection(db)
    answer = await server.items(
        15.0, ParentId=lib_id, IncludeItemTypes="Movie,Episode", Fields="RunTimeTicks,LocationType", Limit=_TELL_IT,
    )
    if answer is None:
        raise RuntimeError("the media server does not say which library bears a new name")
    held = {str(item.get("Id")): Listed.of(item) for item in answer.get("Items") or [] if item.get("LocationType") != "Virtual"}
    known = await db.execute(select(_TITLES).where(_TITLES.c.library_id == lib_id, _TITLES.c.item_id.in_(list(held))))
    return 2 * sum(_is_still(row, held[row.item_id]) for row in known) > len(held)


async def list_titles(db: AsyncSession, library: LibraryCache, listing: Listing, reading: Reading) -> None:
    """Bring the titles of a library up to date with what was read of it, writing only what changed:
    nothing, on most passes. The caller holds its row of ``library_cache``, for two passes not to
    cross, and commits."""
    new, changed = dict(listing.titles), []
    missed, unread, renumbered = [], [], []
    # When the films it no longer shows as they were came, by how long they last, to the tick.
    films_before: dict[int, datetime] = {}
    # Streamed: comparing tens of thousands of rows in one go would hold everybody else back.
    held = await db.stream(
        select(_TITLES).where(_TITLES.c.library_id == library.lib_id).execution_options(yield_per=_AT_ONCE)
    )
    async for rows in held.partitions():
        for row in rows:
            title = listing.titles.get(row.item_id)
            if title is None:
                missed.append(row.id)
                _keep_day(films_before, row)
            elif _is_still(row, title):
                del new[row.item_id]
                values = _values(row.item_id, title, reading, tmdb_id=row.tmdb_id, arrived_at=row.arrived_at)
                if not values.items() <= (row._asdict() | {"released_at": to_utc(row.released_at)}).items():
                    changed.append((row.runtime_ticks, values))
            elif row.runtime_ticks is None and _just_came(row, reading):
                unread.append(row.id)
            else:
                renumbered.append(row.id)
                _keep_day(films_before, row)

    # A file the media server had not opened yet only had the name of its folder: nobody's title.
    await _on_rows(db, unread, delete(_TITLES))
    # Installed again, it deals its ids anew: the titles before are asked for as any that is gone.
    await _on_rows(db, renumbered, update(_TITLES).values(item_id=None))
    # Little by little too: all of a library made again is new.
    for some in batched(new.items(), _AT_ONCE, strict=False):
        await _write(db, library, await _first_seen(db, dict(some), reading, films_before))
    for some in batched(changed, _AT_ONCE, strict=False):
        await _write(db, library, [_with_its_day(length, values, films_before) for length, values in some])

    counts = listing.complete and reading.counts_after(library.listed_at)
    library.quiet_readings = 0 if new else library.quiet_readings + int(counts)
    if counts:
        await _on_rows(db, missed, _MISS)
        library.complete_readings += 1
        library.listed_at = reading.now


def _keep_day(films: dict[int, datetime], row: Row) -> None:
    if row.item_type != EPISODE and row.runtime_ticks:
        came = cast(datetime, assume_utc(row.arrived_at))
        films[row.runtime_ticks] = min(came, films.get(row.runtime_ticks, came))


def _with_its_day(length: int | None, values: dict, films_before: Mapping[int, datetime]) -> dict:
    """A film that had no length was not opened yet: only now does it say that it was there, under another id."""
    if length or values["item_type"] == EPISODE:
        return values
    came = cast(datetime, assume_utc(values["arrived_at"]))
    return values | {"arrived_at": min(came, films_before.get(values["runtime_ticks"] or 0, came))}


async def _first_seen(
    db: AsyncSession, new: Mapping[str, Listed], reading: Reading, films_before: Mapping[int, datetime],
) -> list[dict]:
    known_since = await _known_since(db, new)
    # A film under another name, or another id once the media server is installed again, is the same file.
    known_since |= {
        item_id: came for item_id, title in new.items()
        if title.item_type != EPISODE and (came := films_before.get(title.runtime_ticks or 0))
    }
    return [
        _values(item_id, title, reading, arrived_at=known_since.get(item_id, reading.arrival))
        for item_id, title in new.items()
    ]


def _values(item_id: str, title: Listed, reading: Reading, *, arrived_at: datetime, tmdb_id: int | None = None) -> dict:
    return {
        "item_id": item_id, **title._asdict(), "tmdb_id": reading.tmdb_id(item_id, title) or tmdb_id,
        "arrived_at": arrived_at, "missed_readings": 0,
    }


async def _write(db: AsyncSession, library: LibraryCache, rows: Sequence[dict]) -> None:
    upsert = insert_into(db, _TITLES)
    await db.execute(upsert.on_conflict_do_update(
        index_elements=_KEY, set_={column: upsert.excluded[column] for column in rows[0]},
    ), [{"library_id": library.lib_id, **row} for row in rows])


async def _on_rows(db: AsyncSession, row_ids: list[int], statement: Update | Delete) -> None:
    for ids in batched(row_ids, _AT_ONCE, strict=False):
        await db.execute(statement.where(_TITLES.c.id.in_(ids)))


async def forget_titles(db: AsyncSession, reading: Reading) -> None:
    """Miss the titles of the libraries that are no more, or not of a kind that is listed any more,
    when the pass counted for another, then let go of all those missed for long enough. The caller
    commits."""
    libraries = (await db.execute(select(LibraryCache.lib_id, LibraryCache.collection_type, LibraryCache.listed_at))).all()
    if any(assume_utc(library.listed_at) == reading.now for library in libraries):
        listed = [library.lib_id for library in libraries if library.collection_type in LISTED_COLLECTION_TYPES]
        await db.execute(_MISS.where(_TITLES.c.library_id.not_in(listed)))
    await db.execute(delete(_TITLES).where(_TITLES.c.missed_readings >= SETTLED_READINGS))


def _just_came(row: Row, reading: Reading) -> bool:
    """What has had no length for longer is no file about to be opened, but a link to a video: the
    media server never gives it one."""
    return reading.arrival - cast(datetime, assume_utc(row.arrived_at)) < _TO_OPEN


def _is_still(row: Row, title: Listed) -> bool:
    if row.item_type != title.item_type:
        return False
    if title.item_type != EPISODE:
        return _same_name(row.name, title.name)
    # Its own title proves nothing, « Episode 5 » is that of many. A series can be renamed: its
    # episodes then last what they did.
    return _place(row)[1:] == _place(title)[1:] and (
        row.series_key == title.series_key
        or same_runtime(Clues.of(runtimes=[row.runtime_ticks]), Clues.of(runtimes=[title.runtime_ticks]))
    )


def _same_name(one: str | None, other: str) -> bool:
    return one == other or plain(one) == plain(other)


def _place(title: Row | Listed) -> tuple:
    """The series of an episode and where it stands there, told by its name when it has no number."""
    numbers = (title.season_number, title.episode_number)
    return title.series_key, *numbers, plain(title.name) if None in numbers else None


async def _known_since(db: AsyncSession, new: Mapping[str, Listed]) -> dict[str, datetime]:
    """When the episodes that bring nothing new came: a file replaced by a better copy, a library
    made again."""
    series = {title.series_key for title in new.values() if title.series_key}
    held = defaultdict(list)
    for row in await db.execute(select(_TITLES).where(_TITLES.c.series_key.in_(series))) if series else ():
        held[_place(row)].append(row)
    since = {}
    for item_id, title in new.items():
        days = [row.arrived_at for row in held.get(_place(title), ()) if _is_of_that_series(row, title)]
        if days:
            since[item_id] = min(days)
    return since


def _is_of_that_series(row: Row, title: Listed) -> bool:
    """Two series can bear one name. A file replaced stays in its own, whose id changes when the
    library is made again: its episodes then tell."""
    return row.series_id == title.series_id or same_episode(
        Clues.of([row.name], [row.runtime_ticks]), Clues.of([title.name], [title.runtime_ticks]),
    )
