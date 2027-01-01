"""Which titles the automatic download of subtitles looks at: the files that arrived in the libraries.

A title arrives when a reading of its library brings it (``LibraryTitle.arrived_at``). What the
first readings of a library bring was there before: it counts from the first that brings nothing,
and so does one made again under a new line. A better copy of an episode keeps the day of the
first: it is told by its line, added since, and by how long it lasts.

The day of a release often has no subtitle yet: a title is looked at when it arrives, then once a
day for a week. The libraries take turns, the latest arrivals of each go first, and what is not
done yet stays to do, for a month at most."""
import json
import logging
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from itertools import zip_longest
from operator import attrgetter
from typing import NamedTuple, cast

from sqlalchemy import ColumnElement, Row, and_, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from core.datetimes import assume_utc
from models.library_title import LibraryTitle
from models.playback_stats import LibraryCache
from services.settings import get_setting, set_setting

logger = logging.getLogger("mediakeeper.subtitle_auto")

AT_ONCE = 50
LAST_DAY = 7
_SETTING = "subtitle_auto.last_check"
_JUST_BEFORE = timedelta(microseconds=1)
# Days a title waits for its turn: where more arrive than the quota allows, the list would grow without end.
_GIVEN_UP_AFTER = 30
_TITLES = select(
    LibraryTitle.id, LibraryTitle.library_id, LibraryTitle.item_id, LibraryTitle.arrived_at, LibraryTitle.missed_readings,
).where(LibraryTitle.item_id.is_not(None))


class Look(NamedTuple):
    """``day``: how many went by since the title arrived."""

    arrived_at: datetime
    title_id: int
    item_id: str
    library: str
    day: int


class _Followed(NamedTuple):
    """What a library brings after ``since`` is looked at. ``looked``: the day of the last look, by title."""

    since: datetime
    looked: dict[str, int]


@dataclass
class Progress:
    # By id of the line of ``library_cache``, which a library made again does not keep. The one
    # looked at last comes last.
    libraries: dict[str, _Followed] = field(default_factory=dict)
    # The last line of ``library_titles`` at some moments of the week: when a line was added.
    lines: list[tuple[datetime, int]] = field(default_factory=list)
    waits_until: datetime | None = None

    def done(self, look: Look) -> None:
        library = self.libraries.pop(look.library)
        library.looked[look.item_id] = look.day
        self.libraries[look.library] = library


async def load_progress(db: AsyncSession) -> Progress:
    raw = await get_setting(db, _SETTING)
    try:
        kept = json.loads(raw)
        return Progress(
            {key: _Followed(datetime.fromisoformat(since), dict(looked)) for key, (since, looked) in kept["libraries"].items()},
            [(datetime.fromisoformat(at), line) for at, line in kept["lines"]],
            datetime.fromisoformat(kept["waits_until"]) if kept["waits_until"] else None,
        )
    except (ValueError, TypeError, KeyError):
        if raw:  # The date alone, before the libraries told what arrives.
            logger.info("[subtitle_auto] Starts again from what the libraries hold now")
        return Progress()


async def save_progress(db: AsyncSession, progress: Progress) -> None:
    await set_setting(db, _SETTING, json.dumps({
        "libraries": {key: [library.since.isoformat(), library.looked] for key, library in progress.libraries.items()},
        "lines": [[at.isoformat(), line] for at, line in progress.lines],
        "waits_until": progress.waits_until and progress.waits_until.isoformat(),
    }))


async def next_looks(db: AsyncSession, progress: Progress) -> list[Look]:
    """The looks to do now, ``AT_ONCE`` at most. ``progress`` is brought up to date with the libraries."""
    # An empty one starts again: a disk that comes back brings nothing new.
    held = set(await db.scalars(select(LibraryTitle.library_id).distinct()))
    libraries = {
        str(library.id): library for library in await db.scalars(select(LibraryCache).order_by(LibraryCache.id))
        if library.listed_at and library.lib_id in held
    }
    known, progress.libraries = progress.libraries, {}
    if not libraries:
        return []
    await _note_lines(db, progress, max(_read_at(library) for library in libraries.values()))
    better, looks = await _better_copies(db, progress.lines), []
    for key in dict.fromkeys([*known, *libraries]):
        library = libraries.get(key)
        if library and key in known:
            followed, due = await _looks_of(db, library, key, known[key], better[library.lib_id])
            progress.libraries[key] = followed
            looks.append(due)
        elif library and library.quiet_readings:
            progress.libraries[key] = _Followed(_read_at(library), {})
    return [look for turn in zip_longest(*looks) for look in turn if look][:AT_ONCE]


def _read_at(library: LibraryCache) -> datetime:
    """The last reading that counted: a title brought by another one waits for it."""
    return cast(datetime, assume_utc(library.listed_at))


async def _note_lines(db: AsyncSession, progress: Progress, now: datetime) -> None:
    last = await db.scalar(select(func.max(LibraryTitle.id))) or 0
    lines = progress.lines
    if not lines or last > lines[-1][1]:
        lines.append((now, last))
    while len(lines) > 1 and lines[1][0] < now - timedelta(days=LAST_DAY + 1):
        del lines[0]


async def _better_copies(db: AsyncSession, lines: list[tuple[datetime, int]]) -> dict[str, list[tuple[datetime, Row]]]:
    """Those of the week and when each came, by library. All at once: each time, the whole table is gone through."""
    copies = defaultdict(list)
    for row in await db.execute(_TITLES.where(
        LibraryTitle.id > lines[0][1], LibraryTitle.id <= lines[-1][1], _is_a_better_copy(),
    )):
        added = next(at for at, last in lines if row.id <= last)
        copies[row.library_id].append((max(added, _arrived(row)), row))
    return copies


async def _looks_of(
    db: AsyncSession, library: LibraryCache, key: str, followed: _Followed, better: list[tuple[datetime, Row]],
) -> tuple[_Followed, list[Look]]:
    """What is left to follow of a library, and the last look due of each of its titles, the latest arrivals first."""
    arrivals = await db.execute(
        _TITLES.where(LibraryTitle.library_id == library.lib_id, LibraryTitle.arrived_at > followed.since)
    )
    until, looks, looked = _read_at(library), [], {}
    oldest = max(followed.since, until - timedelta(days=_GIVEN_UP_AFTER))
    titles = {row.id: (at, row) for at, row in [*((_arrived(row), row) for row in arrivals), *better] if at > oldest}

    # A week goes by before the first of them can be done with.
    since = until - timedelta(days=LAST_DAY)
    for at, row in titles.values():
        day, last = min((until - at).days, LAST_DAY), followed.looked.get(row.item_id, -1)
        if last < LAST_DAY:
            since = min(since, at - _JUST_BEFORE)
        if last >= 0:
            looked[row.item_id] = last
        if day > last and not row.missed_readings:
            looks.append(Look(at, row.id, row.item_id, key, day))
    # Of those that arrived together, a whole season say, the first one first.
    looks.sort(key=attrgetter("title_id"))
    looks.sort(key=attrgetter("arrived_at"), reverse=True)
    return _Followed(max(since, oldest), looked), looks[:AT_ONCE]


def _arrived(row: Row) -> datetime:
    return cast(datetime, assume_utc(row.arrived_at))


def _is_a_better_copy() -> ColumnElement[bool]:
    """An episode that lasts otherwise than all the lines before it at that place. As long as one of them, to the
    tick, it is that file: the media server installed again, a folder moved. Unknown, nothing is certain."""
    before = aliased(LibraryTitle)
    there = and_(
        before.series_key == LibraryTitle.series_key, before.season_number == LibraryTitle.season_number,
        before.episode_number == LibraryTitle.episode_number, before.id < LibraryTitle.id,
    )
    same = or_(before.runtime_ticks.is_(None), before.runtime_ticks == LibraryTitle.runtime_ticks)
    # Its line at its former place has lost its id: the media server only numbers the episode otherwise.
    moved = and_(
        before.series_key == LibraryTitle.series_key, before.item_id.is_(None),
        before.runtime_ticks == LibraryTitle.runtime_ticks, before.id < LibraryTitle.id,
    )
    return and_(
        LibraryTitle.runtime_ticks.is_not(None), exists().where(there), ~exists().where(there, same), ~exists().where(moved),
    )
