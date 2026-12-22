"""Move onto the new ids what hangs off a title without being its history.

``_repair`` next door moves the playback rows themselves; the stores here only
name a title. Left on an id the server dropped, the XP guard no longer sees a
title it has already paid for and pays it a second time the same day, the health
screen and the subtitle history point at nothing, and a duplicate set aside
comes back on the pile.

Two watchlist rows only cache what the media server and TMDB already hold, so a
stale series id in them is not worth rewriting: they are dropped and rebuilt on
the next read. The two rows holding the user's own choices are keyed by TMDB id
and a rename never touches them.

Every store is counted before and after the rewrite, up to the highest id it
held when the rewrite began: none of those rows may appear or vanish, while a
viewer earning XP meanwhile writes above the mark and is not mistaken for one.
The caller rolls the whole relink back at the first discrepancy — a ledger moved
halfway is worse than one left alone.
"""
import logging

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from constants.watchlist import CALENDAR_KEY_PREFIX, SCAN_RESULTS_KEY
from models.healthcheck import HealthCheckResult
from models.ignored_duplicate import IgnoredDoublon
from models.portal.xp_ledger import XpLedger
from models.subtitle_history import SubtitleDownload
from models.watchlist_scans import WatchlistScan
from services.portal.xp import WATCH_XP_ACTIONS
from services.watchlist_scanner._state import invalidate_calendar_cache, set_cache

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
    db: AsyncSession, pairs: dict[str, str], series_ids: dict[str, str | None],
) -> tuple[int, int]:
    """Move the last health scan of each title, then the series it hangs under.

    The series id comes from the name the server now answers with, the only
    pairing available for the plays recorded before they kept one. A series absent
    from the paired rows keeps its stale id until the next health scan rebuilds it.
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
    for old_name, new_series_id in series_ids.items():
        if not new_series_id:
            continue
        res = await db.execute(
            update(HealthCheckResult)
            .where(
                HealthCheckResult.series_name == old_name,
                HealthCheckResult.series_id != new_series_id,
            )
            .values(series_id=new_series_id)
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


async def _drop_watchlist_caches(db: AsyncSession) -> int:
    """Drop the watchlist rows that only cache the server, stale series ids and
    all. The next read of a month, and the next scan, build them again."""
    res = await db.execute(
        delete(WatchlistScan)
        .where(
            or_(
                WatchlistScan.scan_key == SCAN_RESULTS_KEY,
                WatchlistScan.scan_key.startswith(CALENDAR_KEY_PREFIX, autoescape=True),
            )
        )
        .execution_options(synchronize_session="fetch")
    )
    return res.rowcount or 0


def forget_watchlist_caches() -> None:
    """Empty the in-memory mirrors of the rows just dropped.

    Called once the rewrite is committed: a rollback must not leave the process
    without the data the database kept.
    """
    invalidate_calendar_cache()
    set_cache(None)


async def rewrite_stores(
    db: AsyncSession, pairs: dict[str, str], series_ids: dict[str, str | None],
) -> tuple[dict[str, int], str | None]:
    """Move every store that names a recreated title, under its own guard.

    ``pairs`` maps an old item id to the id the server uses now; ``series_ids``
    maps a series name to the id answering to it, as the pairing found them.

    Returns the rows moved per store, then the reason the caller must roll the
    whole relink back, or ``None`` when every store came out whole.
    """
    census = await _row_census(db)

    xp_moved, xp_clashed = await _move_watch_xp(db, pairs)
    items, series = await _move_healthcheck(db, pairs, series_ids)
    duplicates, duplicates_clashed = await _move_ignored_duplicates(db, pairs)
    subtitles = await _move_subtitles(db, pairs)
    dropped_caches = await _drop_watchlist_caches(db)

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
    if dropped_caches:
        logger.info("[RECREATED] dropped %s watchlist cache row(s)", dropped_caches)
    return counts, None
