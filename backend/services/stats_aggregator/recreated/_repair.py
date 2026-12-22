"""Relink the history of titles the media server recreated.

Renaming a folder makes the server drop the title and add it again under a new
internal id, and the fresh identification sometimes corrects the official name
too. The history keeps the old id and the old name, so its rows fall out of
reach: the same series shows up twice in the charts and the watched counters
start over for it.

The pairing leans on what a rename never changes: the name of the played file
for the plays that kept one, the season and episode numbers for the others, and
the title once stripped to its letters and digits. A title whose pairing is not
certain is reported and never rewritten.

What merely names a title, the XP already paid for it above all, moves in the
same transaction: ``_stores`` holds those and guards them, and a store that
comes out of shape rolls the whole relink back.

Shared by the manual ``/api/stats/migrate/recreated-items`` endpoint and the
periodic library-cache refresh, like ``repair_library_names`` next door.
"""
import logging

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from constants.stats_repair import (
    EPISODE_NOT_FOUND,
    LOOKUP_FAILED,
    MOVIE_NOT_FOUND,
    NOTHING_TO_MATCH_ON,
    SERIES_NOT_FOUND,
)
from core.http_client import get_internal_client
from models.playback_stats import (
    PlaybackCompletion,
    PlaybackPauseEvent,
    PlaybackSession,
)
from services.settings import get_active_media_source
from services.stats_aggregator.recreated._lookup import (
    Episodes,
    _episode_ids,
    _known_ids,
    _search_one,
)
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
        ).group_by(
            PlaybackSession.item_id,
            PlaybackSession.item_type,
            PlaybackSession.item_name,
            PlaybackSession.series_name,
            PlaybackSession.season_number,
            PlaybackSession.episode_number,
        )
    )).all()


async def _move_series(db: AsyncSession, pairs: dict[str, str], series_ids: dict[str, str | None]) -> None:
    """Give a recreated series its new id: on the plays about to be relinked, and on every other
    that bears the id it had. The name proves nothing: a namesake keeps its own id, and a play
    without one stays without."""
    for name, series_id in series_ids.items():
        plays = (await db.execute(
            select(PlaybackSession.item_id, PlaybackSession.series_id)
            .where(PlaybackSession.series_name == name).distinct()
        )).all()
        relinked = [play for play in plays if play.item_id in pairs]
        if not series_id or not relinked:
            continue
        for model in (PlaybackSession, PlaybackCompletion):
            await db.execute(
                update(model)
                .where(model.series_name == name, or_(
                    model.item_id.in_({play.item_id for play in relinked}),
                    model.series_id.in_({play.series_id for play in relinked if play.series_id}),
                ))
                .values(series_id=series_id)
            )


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


class _Caches:
    """Per-run memory: a title is looked up once however many rows it has."""

    def __init__(self) -> None:
        self.series: dict[str, str | None] = {}
        self.episodes: dict[str, Episodes] = {}
        self.movies: dict[str, str | None] = {}


async def _pair_one(client, url: str, api_key: str, row, caches: _Caches) -> tuple[str | None, str]:
    """The new id for this row, or the reason it is left aside."""
    if row.item_type == "Episode" and row.series_name:
        if row.series_name not in caches.series:
            caches.series[row.series_name] = await _search_one(
                client, url, api_key, row.series_name, "Series",
            )
        series_id = caches.series[row.series_name]
        if not series_id:
            return None, SERIES_NOT_FOUND
        if series_id not in caches.episodes:
            caches.episodes[series_id] = await _episode_ids(client, url, api_key, series_id)
        episodes = caches.episodes[series_id]
        # The file name is certain; the numbers answer for the plays recorded
        # before it was kept, and for a file the series no longer lists.
        new_id = episodes.by_file.get(row.file_name) if row.file_name else None
        new_id = new_id or episodes.by_number.get((row.season_number, row.episode_number))
        return (new_id, "") if new_id else (None, EPISODE_NOT_FOUND)

    if row.item_type == "Movie" and row.item_name:
        if row.item_name not in caches.movies:
            caches.movies[row.item_name] = await _search_one(
                client, url, api_key, row.item_name, "Movie",
            )
        new_id = caches.movies[row.item_name]
        return (new_id, "") if new_id else (None, MOVIE_NOT_FOUND)

    return None, NOTHING_TO_MATCH_ON


async def _pair_orphans(client, url: str, api_key: str, orphans: list) -> tuple[dict, list, list, _Caches]:
    """Walk the rows the server no longer knows and pair what is certain."""
    pairs: dict[str, str] = {}
    skipped: list[dict] = []
    details: list[dict] = []
    caches = _Caches()

    for row in orphans:
        title = row.series_name or row.item_name
        try:
            new_id, reason = await _pair_one(client, url, api_key, row, caches)
        except Exception as exc:  # noqa: BLE001 -- best-effort per row, keep pairing the rest
            logger.warning("[RECREATED] lookup failed for %s: %s", row.item_id, exc)
            new_id, reason = None, LOOKUP_FAILED
        if not new_id:
            skipped.append({"item_id": row.item_id, "title": title, "reason": reason})
            continue
        pairs[row.item_id] = new_id
        details.append({"item_id": row.item_id, "new_item_id": new_id, "title": title})

    return pairs, skipped, details, caches


async def _renamed_series(client, url: str, api_key: str, caches: _Caches) -> dict[str, str]:
    """The server's own spelling of each recreated series, when it differs.

    Without this the charts keep splitting one series over two titles.
    """
    names: dict[str, str] = {}
    for old_name, series_id in caches.series.items():
        if not series_id:
            continue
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
    pairs, skipped, details, caches = await _pair_orphans(client, url, api_key, orphans)
    names = await _renamed_series(client, url, api_key, caches)

    result = {
        "candidates": len(orphans),
        "paired": len(pairs),
        "skipped": len(skipped),
        "skipped_titles": skipped[:50],
        "renamed_series": names,
        "applied": False,
    }
    if collect_details:
        result["details"] = details

    if apply and pairs:
        await _move_series(db, pairs, caches.series)
        rewritten = await _rewrite(db, pairs, names)
        stores, problem = await rewrite_stores(db, pairs, caches.series)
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
