"""Links the plays of a series found again to its number, play by play, and undoes it.

Not by the id they bear: a history imported gives one to a whole series, and a media server installed again deals them
anew. Nothing here says who watched what."""
from collections import defaultdict
from collections.abc import Collection, Mapping
from datetime import UTC, datetime
from typing import NamedTuple

from sqlalchemy import ColumnElement, and_, delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from constants.full_recalc import NAMED_SERIES_ASKED_KEY
from core.database import insert_into
from models.playback_stats import PlaybackCompletion, PlaybackSession
from models.portal.removed_title import RemovedTitle
from models.portal.series_outline import SeriesOutline
from models.settings import Setting
from services.portal.named_ids import is_named, named_id

# How many plays one query names: PostgreSQL takes 32 767 at most.
_CHUNK = 1000


class NamedSeries(NamedTuple):
    """What ``removed_titles`` keeps of it."""

    tmdb_id: int
    # As it was played.
    title: str
    production_year: int | None
    original_language: str | None
    genre_ids: Collection[int] | None
    enriched_at: datetime | None


async def link_plays(db: AsyncSession, series: NamedSeries, plays: Collection[int], lengths: Mapping[int, int] | None = None) -> None:
    """Those that have no series yet, with the watched titles that are a copy of them. ``lengths``: in ticks, for those of
    an import. The caller commits."""
    series_id = named_id(series.tmdb_id, series.title)
    # First: another pass that links the same ones waits here, and neither waits for the other further on.
    await db.execute(
        insert_into(db, RemovedTitle)
        .values(emby_item_id=series_id, media_type="tv", removed_at=datetime.now(UTC), **series._asdict())
        .on_conflict_do_nothing()
    )
    await _write(db, plays, PlaybackSession.series_id.is_(None), series_id=series_id)
    plays_of: dict[int, list[int]] = defaultdict(list)
    for play, length in (lengths or {}).items():
        plays_of[length].append(play)
    ours = and_(PlaybackSession.series_id == series_id, PlaybackSession.runtime_ticks.is_(None))
    for length, same in plays_of.items():
        await _write(db, same, ours, runtime_ticks=length)
    await db.execute(
        update(PlaybackCompletion)
        .where(PlaybackCompletion.session_id.in_(select(PlaybackSession.id).where(PlaybackSession.series_id == series_id)))
        .values(series_id=series_id).execution_options(synchronize_session=False)
    )
    await _list_again(db, {series.tmdb_id})


async def _write(db: AsyncSession, plays: Collection[int], where: ColumnElement[bool], **values: str | int) -> None:
    ids = sorted(plays)
    for start in range(0, len(ids), _CHUNK):
        await db.execute(
            update(PlaybackSession).where(PlaybackSession.id.in_(ids[start:start + _CHUNK]), where).values(values)
            .execution_options(synchronize_session=False)
        )


async def unlink_all(db: AsyncSession) -> None:
    """Take back all that was ever linked, and nothing it gave: trophies and series finished have a way back of their own.
    The caller commits."""
    named = is_named(RemovedTitle.emby_item_id)
    numbers = set(await db.scalars(select(RemovedTitle.tmdb_id).where(named)))
    for model, given in (
        # The media server says at once the series of an import and how long it lasts: without one, none had the other.
        (PlaybackSession, {"series_id": None, "runtime_ticks": None}),
        (PlaybackCompletion, {"series_id": None}),
    ):
        await db.execute(
            update(model).where(is_named(model.series_id)).values(given).execution_options(synchronize_session=False)
        )
    await db.execute(delete(RemovedTitle).where(named).execution_options(synchronize_session=False))
    # Or the search would not start again with the next recalculation.
    await db.execute(delete(Setting).where(Setting.key == NAMED_SERIES_ASKED_KEY))
    await _list_again(db, numbers)


async def _list_again(db: AsyncSession, numbers: Collection[int]) -> None:
    """What TMDB lists of a series was read next to the plays there were: they are no longer the same. Last of all, and even
    without a list yet: a scan that is asking for it now holds this row to look at them once more."""
    if numbers:
        await db.execute(
            insert_into(db, SeriesOutline).on_conflict_do_update(index_elements=["tmdb_id"], set_={"seasons": None, "asked_at": None}),
            [{"tmdb_id": number} for number in sorted(numbers)],
        )
