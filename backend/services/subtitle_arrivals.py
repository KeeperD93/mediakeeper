"""Which titles the automatic download of subtitles looks at: those that arrived in the libraries.

A title arrives when a reading of its library brings it (``LibraryTitle.arrived_at``). What the
first readings of a library bring was there before: it counts from the first that brings nothing,
and so does one made again under a new line. The day of a release often has no subtitle yet: a
title is looked at when it arrives, then once a day for a week. The looks are done in the order
of their moments: the last one done, kept for each library, says where to go on."""
import heapq
import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import NamedTuple, cast

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.datetimes import assume_utc
from models.library_title import LibraryTitle
from models.playback_stats import LibraryCache
from services.settings import get_setting, set_setting

logger = logging.getLogger("mediakeeper.subtitle_auto")

AT_ONCE = 50
LOOKED_AT_AGAIN_DAYS = 7
_SETTING = "subtitle_auto.last_check"


class Look(NamedTuple):
    """In the order they are done."""

    at: datetime
    title_id: int
    item_id: str
    library: str
    arrived_at: datetime


class _Stop(NamedTuple):
    """Where a library is at: what it brings after ``since`` is new, the last look done was at ``at``."""

    since: datetime
    at: datetime
    title_id: int


@dataclass
class Progress:
    # By id of the line of ``library_cache``, which a library made again does not keep.
    libraries: dict[str, _Stop] = field(default_factory=dict)
    waits_until: datetime | None = None

    def done(self, look: Look) -> None:
        self.libraries[look.library] = self.libraries[look.library]._replace(at=look.at, title_id=look.title_id)


async def load_progress(db: AsyncSession) -> Progress:
    raw = await get_setting(db, _SETTING)
    try:
        kept = json.loads(raw)
        return Progress(
            {key: _Stop(datetime.fromisoformat(since), datetime.fromisoformat(at), title_id)
             for key, (since, at, title_id) in kept["libraries"].items()},
            datetime.fromisoformat(kept["waits_until"]) if kept["waits_until"] else None,
        )
    except (ValueError, TypeError, KeyError):
        if raw:  # The date alone, before the libraries told what arrives.
            logger.info("[subtitle_auto] Starts again from what the libraries hold now")
        return Progress()


async def save_progress(db: AsyncSession, progress: Progress) -> None:
    await set_setting(db, _SETTING, json.dumps({
        "libraries": {
            key: [stop.since.isoformat(), stop.at.isoformat(), stop.title_id] for key, stop in progress.libraries.items()
        },
        "waits_until": progress.waits_until and progress.waits_until.isoformat(),
    }))


async def next_looks(db: AsyncSession, progress: Progress) -> list[Look]:
    """The looks to do now, ``AT_ONCE`` at most. The libraries of ``progress`` are brought up to date."""
    # An empty one starts again: a disk that comes back brings nothing new.
    held = set(await db.scalars(select(LibraryTitle.library_id).distinct()))
    known, progress.libraries = progress.libraries, {}
    looks: list[Look] = []
    for library in await db.scalars(select(LibraryCache).order_by(LibraryCache.id)):
        read_at = assume_utc(library.listed_at)
        if read_at is None or library.lib_id not in held:
            continue
        key = str(library.id)
        if key not in known:
            if library.quiet_readings:
                progress.libraries[key] = _Stop(read_at, read_at, 0)
            continue
        stop = progress.libraries[key] = known[key]
        looks += await _looks_of(db, library.lib_id, key, stop, read_at)
    return heapq.nsmallest(AT_ONCE, looks)


async def _looks_of(db: AsyncSession, lib_id: str, key: str, stop: _Stop, until: datetime) -> list[Look]:
    """Of each title, the last look whose time has come. ``until``: the last reading that counted,
    a title brought by another one waits for it."""
    rows = await db.execute(
        select(LibraryTitle.id, LibraryTitle.item_id, LibraryTitle.arrived_at).where(
            LibraryTitle.library_id == lib_id, LibraryTitle.item_id.is_not(None), LibraryTitle.missed_readings == 0,
            LibraryTitle.arrived_at > stop.since,
            LibraryTitle.arrived_at >= stop.at - timedelta(days=LOOKED_AT_AGAIN_DAYS),
        )
    )
    looks = []
    for title_id, item_id, arrived_at in rows:
        arrived = cast(datetime, assume_utc(arrived_at))
        days = min((until - arrived).days, LOOKED_AT_AGAIN_DAYS)
        at = arrived + timedelta(days=days)
        if days >= 0 and (at, title_id) > (stop.at, stop.title_id):
            looks.append(Look(at, title_id, item_id, key, arrived))
    return looks
