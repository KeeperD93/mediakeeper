"""Relink the history of titles the media server recreated.

Renaming a folder makes the server drop the title and add it again under a new
internal id, and the fresh identification sometimes corrects the official name
too. The history keeps the old id and the old name, so its rows fall out of
reach: the same series shows up twice in the charts and the watched counters
start over for it.

The pairing leans on what a rename never changes, ``_pairing`` says how: the title
once stripped to its letters and digits, then the name of the played file, or the
runtime. A title whose pairing is not certain is reported and never rewritten.

What merely names a title, the XP already paid for it above all, moves in the
same transaction: ``_stores`` holds those and guards them, and a store that
comes out of shape rolls the whole relink back.

Shared by the manual ``/api/stats/migrate/recreated-items`` endpoint and the
periodic library-cache refresh, like ``repair_library_names`` next door.
"""
import logging

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from core.http_client import get_internal_client
from models.playback_stats import (
    PlaybackCompletion,
    PlaybackPauseEvent,
    PlaybackSession,
)
from services.settings import get_active_media_source
from services.stats_aggregator.recreated._lookup import _known_ids
from services.stats_aggregator.recreated._pairing import pair_orphans
from services.stats_aggregator.recreated._stores import (
    forget_watchlist_caches,
    rewrite_stores,
)

logger = logging.getLogger("mediakeeper.stats.aggregator")


async def _history_rows(db: AsyncSession) -> list:
    """One representative row per item id in the playback history."""
    return (await db.execute(
        select(
            PlaybackSession.item_id,
            PlaybackSession.item_type,
            PlaybackSession.item_name,
            PlaybackSession.series_name,
            PlaybackSession.season_number,
            PlaybackSession.episode_number,
            # Aggregated, not grouped on: the plays of one title recorded before
            # the file name was kept have none, and must not split the group.
            func.max(PlaybackSession.file_name).label("file_name"),
            # Same for the runtime, which imported plays come without.
            func.max(PlaybackSession.duration_ticks).label("runtime_ticks"),
        ).group_by(
            PlaybackSession.item_id,
            PlaybackSession.item_type,
            PlaybackSession.item_name,
            PlaybackSession.series_name,
            PlaybackSession.season_number,
            PlaybackSession.episode_number,
        )
    )).all()


async def _rewrite(db: AsyncSession, pairs: dict[str, str], names: dict[str, str]) -> dict:
    """Move the history rows onto the new ids, then onto the new titles."""
    counts: dict[str, int] = {}
    for model, label in (
        (PlaybackSession, "playback_sessions"),
        (PlaybackCompletion, "playback_completions"),
        (PlaybackPauseEvent, "playback_pause_events"),
    ):
        touched = 0
        for old_id, new_id in pairs.items():
            res = await db.execute(
                update(model).where(model.item_id == old_id).values(item_id=new_id)
            )
            touched += res.rowcount or 0
        counts[label] = touched

    # The rename covers every row of that series, paired or not: a row left on
    # a dead id still belongs under the title the charts now group on.
    renamed = 0
    for old_name, new_name in names.items():
        for model in (PlaybackSession, PlaybackCompletion):
            res = await db.execute(
                update(model)
                .where(model.series_name == old_name)
                .values(series_name=new_name)
            )
            renamed += res.rowcount or 0
    counts["series_name"] = renamed
    return counts


async def _renamed_series(client, url: str, api_key: str, series: dict[str, str]) -> dict[str, str]:
    """The server's own spelling of each recreated series, when it differs.

    Without this the charts keep splitting one series over two titles.
    """
    names: dict[str, str] = {}
    for old_name, series_id in series.items():
        try:
            res = await client.get(
                f"{url}/Items",
                params={"Ids": series_id, "Fields": "Id"},
                headers={"X-Emby-Token": api_key},
            )
            if res.status_code != 200:
                continue
            items = (res.json() or {}).get("Items", [])
        except Exception as exc:  # noqa: BLE001 -- a missing name only skips the rename
            logger.warning("[RECREATED] current name unavailable for %s: %s", series_id, exc)
            continue
        current = items[0].get("Name") if items else None
        if current and current != old_name:
            names[old_name] = current
    return names


async def repair_recreated_items(
    db: AsyncSession, *, apply: bool = False, collect_details: bool = False,
) -> dict:
    """Find the titles the server recreated and, with ``apply``, relink them.

    Idempotent: once the history points at live ids there is nothing left to
    pair, so a steady state costs one lookup per batch of ids and writes
    nothing. Without ``apply`` the database is untouched and the answer only
    says what would move.
    """
    source = await get_active_media_source(db)
    if not source or source.get("source") not in ("emby", "jellyfin"):
        return {"error": "no_active_media_source"}
    url = source.get("url", "").rstrip("/")
    api_key = source.get("api_key", "")
    if not url or not api_key:
        return {"error": "missing_url_or_api_key"}

    rows = await _history_rows(db)
    if not rows:
        return {"candidates": 0, "paired": 0, "skipped": 0, "applied": False}

    client = get_internal_client()
    try:
        alive = await _known_ids(client, url, api_key, [r.item_id for r in rows])
    except Exception as exc:  # noqa: BLE001 -- nothing was written, say so plainly
        logger.warning("[RECREATED] could not list the live ids: %s", exc)
        return {"error": "lookup_failed"}

    orphans = [r for r in rows if r.item_id not in alive]
    pairing = await pair_orphans(client, url, api_key, orphans)
    pairs, skipped = pairing.pairs, pairing.skipped
    names = await _renamed_series(client, url, api_key, pairing.series)

    result = {
        "candidates": len(orphans),
        "paired": len(pairs),
        "skipped": len(skipped),
        "skipped_titles": skipped[:50],
        "renamed_series": names,
        "applied": False,
    }
    if collect_details:
        result["details"] = pairing.details

    if apply and pairs:
        rewritten = await _rewrite(db, pairs, names)
        stores, problem = await rewrite_stores(db, pairs, pairing.series)
        if problem:
            # The history and the stores move in one transaction: a store that
            # came out of shape takes the whole relink down with it.
            await db.rollback()
            logger.error("[RECREATED] relink rolled back, nothing written: %s", problem)
            return {**result, "error": problem}
        rewritten.update(stores)
        result["rewritten"] = rewritten
        await db.commit()
        forget_watchlist_caches()
        result["applied"] = True
        logger.info(
            "[RECREATED] relinked %s item(s) over %s row(s), %s left aside",
            len(pairs), sum(rewritten.values()), len(skipped),
        )
    return result
