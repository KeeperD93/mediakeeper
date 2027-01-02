"""Move onto the new ids what hangs off a title without being its history.

``_repair`` next door moves the playback rows themselves; the stores here only
name a title. Left on an id the server dropped, the XP guard no longer sees a
title it has already paid for and pays it a second time the same day, the health
screen and the subtitle history point at nothing, and a duplicate set aside
comes back on the pile.

The months of the watchlist calendar only cache what the media server and TMDB
already hold, so a stale series id in them is not worth rewriting: they are
dropped and rebuilt on the next read. The daily scan of the series stays: nothing
rebuilds it before the next one, and until then the watchlist page would be empty
and the trophies would not know of the episodes to come. A stale series id in it
only costs a poster. The two rows holding the user's own choices are keyed by TMDB
id and a rename never touches them.

Every store is counted before and after the rewrite, up to the highest id it
held when the rewrite began: none of those rows may appear or vanish, while a
viewer earning XP meanwhile writes above the mark and is not mistaken for one.
The caller rolls the whole relink back at the first discrepancy — a ledger moved
halfway is worse than one left alone.
"""
import logging
from collections.abc import Iterable

from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from constants.watchlist import CALENDAR_KEY_PREFIX
from models.healthcheck import HealthCheckResult
from models.ignored_duplicate import IgnoredDoublon
from models.library_title import LibraryTitle
from models.portal.xp_ledger import XpLedger
from models.subtitle_history import SubtitleDownload
from models.watchlist_scans import WatchlistScan
from services.portal.xp import WATCH_XP_ACTIONS
from services.stats_aggregator.recreated._known import IS_THERE
from services.stats_aggregator.recreated._series import SeriesFound
from services.watchlist_scanner._state import invalidate_calendar_cache

logger = logging.getLogger("mediakeeper.stats.aggregator")

#: Counted before and after the rewrite: one of these losing or gaining a row it
#: already held means the pairing hit something it was not meant to touch.
_GUARDED = (
    ("xp_ledger", XpLedger),
    ("healthcheck_results", HealthCheckResult),
    ("ignored_doublons", IgnoredDoublon),
    ("subtitle_downloads", SubtitleDownload),
)


async def _count_up_to(db: AsyncSession, model, ceiling: int) -> int:
    """How many rows of ``model`` carry an id no higher than ``ceiling``."""
    return await db.scalar(
        select(func.count()).select_from(model).where(model.id <= ceiling)
    ) or 0


async def _row_census(db: AsyncSession) -> dict[str, tuple[int, int]]:
    """Per store, its highest id and how many rows reach up to it.

    The ceiling is what makes the guard usable on a live instance: a viewer
    earning XP while the relink runs writes above it, so the count stays
    comparable and the guard watches only the rows it is moving.
    """
    census: dict[str, tuple[int, int]] = {}
    for label, model in _GUARDED:
        ceiling = await db.scalar(select(func.max(model.id))) or 0
        census[label] = (ceiling, await _count_up_to(db, model, ceiling))
    return census


async def _recount(db: AsyncSession, census: dict[str, tuple[int, int]]) -> dict[str, int]:
    """Count every store again, up to the ceiling it had before the rewrite."""
    return {
        label: await _count_up_to(db, model, census[label][0])
        for label, model in _GUARDED
    }


async def _move_watch_xp(db: AsyncSession, pairs: dict[str, str]) -> tuple[int, int]:
    """Point the watch-XP rows at the new ids, keeping what follows the id.

    A reference reads ``<item_id>:c<completion_id>`` — the id alone, or with a
    date, under the former rule. Only the watch actions build one on an item id:
    a request's reference is its own number and a trophy's is its code, so both
    stay put however much they look like an id.

    Returns the rows moved, then those a clash on ``uq_xp_user_action_ref`` left
    where they were: the account already holds that very reference on the new
    id, and moving this one would claim the same grant twice.
    """
    moved = clashed = 0
    actions = tuple(WATCH_XP_ACTIONS.values())
    for old_id, new_id in pairs.items():
        rows = (await db.execute(
            select(XpLedger.id, XpLedger.reference).where(
                XpLedger.action.in_(actions),
                or_(
                    XpLedger.reference == old_id,
                    XpLedger.reference.startswith(f"{old_id}:", autoescape=True),
                ),
            )
        )).all()
        for row_id, reference in rows:
            try:
                async with db.begin_nested():
                    await db.execute(
                        update(XpLedger)
                        .where(XpLedger.id == row_id)
                        .values(reference=f"{new_id}{reference[len(old_id):]}")
                        .execution_options(synchronize_session="fetch")
                    )
            except IntegrityError:
                clashed += 1
                logger.warning(
                    "[RECREATED] xp row %s left on the old id: %s is already taken",
                    row_id, new_id,
                )
            else:
                moved += 1
    return moved, clashed


async def _move_ignored_duplicates(db: AsyncSession, pairs: dict[str, str]) -> tuple[int, int]:
    """Move the duplicates the admin set aside onto the new ids.

    A key reads ``<item_id>_<n>``; one built on a normalised title holds no id
    and is left alone. Returns the keys moved, then those whose new spelling was
    already taken — the same duplicate was set aside twice, once under each id.
    """
    moved = clashed = 0
    for old_id, new_id in pairs.items():
        rows = (await db.execute(
            select(IgnoredDoublon.id, IgnoredDoublon.doublon_key).where(
                IgnoredDoublon.doublon_key.startswith(f"{old_id}_", autoescape=True),
            )
        )).all()
        for row_id, key in rows:
            try:
                async with db.begin_nested():
                    await db.execute(
                        update(IgnoredDoublon)
                        .where(IgnoredDoublon.id == row_id)
                        .values(doublon_key=f"{new_id}{key[len(old_id):]}")
                        .execution_options(synchronize_session="fetch")
                    )
            except IntegrityError:
                clashed += 1
                logger.warning(
                    "[RECREATED] duplicate key %s left on the old id", row_id,
                )
            else:
                moved += 1
    return moved, clashed


async def _move_healthcheck(
    db: AsyncSession, pairs: dict[str, str], found: Iterable[SeriesFound],
) -> tuple[int, int]:
    """Move the last health scan of each title, then the series it hangs under.

    The other scans of a series follow the id those of its episodes had, under a name it was played by: the
    server gives an id to another series once installed again. What a series of that name still holds stays its own.
    """
    items = 0
    for old_id, new_id in pairs.items():
        res = await db.execute(
            update(HealthCheckResult)
            .where(HealthCheckResult.item_id == old_id)
            .values(item_id=new_id)
            .execution_options(synchronize_session="fetch")
        )
        items += res.rowcount or 0

    series = 0
    for one in found:
        back = HealthCheckResult.item_id.in_({pairs[old_id] for old_id in one.back})
        scanned = await db.scalars(select(HealthCheckResult.series_id).where(back).distinct())
        elsewhere = select(LibraryTitle.item_id).where(
            *IS_THERE, LibraryTitle.series_key == one.group.key, LibraryTitle.series_id != one.id,
        )
        res = await db.execute(
            update(HealthCheckResult)
            .where(
                or_(back, and_(
                    HealthCheckResult.series_id.in_({*scanned, *one.former_ids} - {None}),
                    HealthCheckResult.series_name.in_(one.group.names),
                    HealthCheckResult.item_id.not_in(elsewhere),
                )),
                HealthCheckResult.series_id.is_distinct_from(one.id),
            )
            .values(series_id=one.id)
            .execution_options(synchronize_session="fetch")
        )
        series += res.rowcount or 0
    return items, series


async def _move_subtitles(db: AsyncSession, pairs: dict[str, str]) -> int:
    """Keep the subtitle history attached to the title it was downloaded for."""
    moved = 0
    for old_id, new_id in pairs.items():
        res = await db.execute(
            update(SubtitleDownload)
            .where(SubtitleDownload.emby_item_id == old_id)
            .values(emby_item_id=new_id)
            .execution_options(synchronize_session="fetch")
        )
        moved += res.rowcount or 0
    return moved


async def _drop_calendar(db: AsyncSession) -> int:
    """Drop the months of the calendar, stale series ids and all: the next read
    of one builds it again."""
    res = await db.execute(
        delete(WatchlistScan)
        .where(WatchlistScan.scan_key.startswith(CALENDAR_KEY_PREFIX, autoescape=True))
        .execution_options(synchronize_session="fetch")
    )
    return res.rowcount or 0


def forget_calendar() -> None:
    """Empty the in-memory mirror of the rows just dropped.

    Called once the rewrite is committed: a rollback must not leave the process
    without the data the database kept.
    """
    invalidate_calendar_cache()


async def rewrite_stores(
    db: AsyncSession, pairs: dict[str, str], found: Iterable[SeriesFound],
) -> tuple[dict[str, int], str | None]:
    """Move every store that names a recreated title, under its own guard.

    ``pairs`` maps an old item id to the id the server uses now; ``found`` holds
    the series the pairing proved to be the same.

    Returns the rows moved per store, then the reason the caller must roll the
    whole relink back, or ``None`` when every store came out whole.
    """
    census = await _row_census(db)

    xp_moved, xp_clashed = await _move_watch_xp(db, pairs)
    items, series = await _move_healthcheck(db, pairs, found)
    duplicates, duplicates_clashed = await _move_ignored_duplicates(db, pairs)
    subtitles = await _move_subtitles(db, pairs)
    dropped_months = await _drop_calendar(db)

    counts = {
        "xp_ledger": xp_moved,
        "healthcheck_results": items,
        "healthcheck_series": series,
        "ignored_doublons": duplicates,
        "subtitle_downloads": subtitles,
    }

    after = await _recount(db, census)
    changed = {
        label: (counted, after[label])
        for label, (_, counted) in census.items()
        if counted != after[label]
    }
    if changed:
        logger.error("[RECREATED] row totals moved while relinking: %s", changed)
        return counts, "row_total_changed"

    if xp_clashed or duplicates_clashed:
        logger.warning(
            "[RECREATED] left on their old id: %s xp row(s), %s duplicate key(s)",
            xp_clashed, duplicates_clashed,
        )
    if dropped_months:
        logger.info("[RECREATED] dropped %s month(s) of the calendar", dropped_months)
    return counts, None
