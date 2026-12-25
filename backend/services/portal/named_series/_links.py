"""Links the plays of a series found again to its number, play by play, and undoes it.

Not by the id they bear: a history imported gives one to a whole series, and a media server installed again deals them
anew. Nothing here says who watched what."""
from collections.abc import Collection
from datetime import UTC, datetime
from typing import NamedTuple

from sqlalchemy import delete, select, update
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


async def link_plays(db: AsyncSession, series: NamedSeries, plays: Collection[int]) -> None:
    """Those that have no series yet, with the watched titles that are a copy of them. The caller commits."""
    series_id = named_id(series.tmdb_id, series.title)
    # First: another pass that links the same ones waits here, and neither waits for the other further on.
    await db.execute(
        insert_into(db, RemovedTitle)
        .values(emby_item_id=series_id, media_type="tv", removed_at=datetime.now(UTC), **series._asdict())
        .on_conflict_do_nothing()
    )
    ids = sorted(plays)
    for start in range(0, len(ids), _CHUNK):
        await db.execute(
            update(PlaybackSession)
            .where(PlaybackSession.id.in_(ids[start:start + _CHUNK]), PlaybackSession.series_id.is_(None))
            .values(series_id=series_id).execution_options(synchronize_session=False)
        )
    await db.execute(
        update(PlaybackCompletion)
        .where(PlaybackCompletion.session_id.in_(select(PlaybackSession.id).where(PlaybackSession.series_id == series_id)))
        .values(series_id=series_id).execution_options(synchronize_session=False)
    )
    await _list_again(db, {series.tmdb_id})


async def unlink_all(db: AsyncSession) -> None:
    """Take back all that was ever linked, and nothing it gave: trophies and series finished have a way back of their own.
    The caller commits."""
    named = is_named(RemovedTitle.emby_item_id)
    await _list_again(db, set(await db.scalars(select(RemovedTitle.tmdb_id).where(named).distinct())))
    for model in (PlaybackSession, PlaybackCompletion):
        await db.execute(
            update(model).where(is_named(model.series_id)).values(series_id=None).execution_options(synchronize_session=False)
        )
    await db.execute(delete(RemovedTitle).where(named).execution_options(synchronize_session=False))
    # Or the search would not start again with the next recalculation.
    await db.execute(delete(Setting).where(Setting.key == NAMED_SERIES_ASKED_KEY))


async def _list_again(db: AsyncSession, numbers: Collection[int]) -> None:
    """What TMDB lists of a series was read next to the plays there were: they are no longer the same."""
    await db.execute(
        update(SeriesOutline).where(SeriesOutline.tmdb_id.in_(numbers)).values(seasons=None, asked_at=None)
        .execution_options(synchronize_session=False)
    )
