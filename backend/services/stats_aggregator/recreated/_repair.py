"""Relink the history of titles the media server recreated.

Renaming a folder makes the server drop the title and add it again under a new
internal id, and the fresh identification sometimes corrects the official name
too. The history keeps the old id and the old name, so its rows fall out of
reach: the same series shows up twice in the charts and the watched counters
start over for it.

The pairing leans on what a rename never changes, ``_pairing`` says how: the title
once stripped to its letters and digits, then what proves it is the same work, or
the files themselves under any name. A title whose pairing is not certain is
reported and never rewritten.

What merely names a title, the XP already paid for it above all, moves in the
same transaction: ``_stores`` holds those and guards them, and a store that
comes out of shape rolls the whole relink back. ``_journal`` keeps what was moved.

Shared by the manual ``/api/stats/migrate/recreated-items`` endpoint and the
periodic library-cache refresh, like ``repair_library_names`` next door.
"""
import logging

from sqlalchemy import and_, case, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from constants.full_recalc import RECALCULATION_RUNNING
from constants.playback import AUDIO_ITEM_TYPES, IMPORTED_BY_SERIES_PREFIX
from constants.stats_repair import LOOKUP_FAILED
from core.database import release_connection
from core.http_client import get_internal_client
from models.playback_stats import (
    PlaybackCompletion,
    PlaybackPauseEvent,
    PlaybackSession,
)
from services.portal.named_ids import is_named
from services.portal.recalc_lock import outside_recalculation
from services.settings import get_active_media_source
from services.stats_aggregator.recreated._follow import follow_new_names
from services.stats_aggregator.recreated._journal import journal_relink
from services.stats_aggregator.recreated._known import read_known
from services.stats_aggregator.recreated._library import read_library
from services.stats_aggregator.recreated._lookup import Server, _known_ids
from services.stats_aggregator.recreated._pairing import pair_orphans
from services.stats_aggregator.recreated._played import EPISODE, by_item
from services.stats_aggregator.recreated._report import (
    MOST_LINES,
    count_of,
    episodes_played,
    lines_of,
)
from services.stats_aggregator.recreated._series import (
    forget_given_lengths,
    plan_moves,
    write_moves,
)
from services.stats_aggregator.recreated._stores import (
    forget_calendar,
    rewrite_stores,
)

logger = logging.getLogger("mediakeeper.stats.aggregator")


async def _history_rows(db: AsyncSession) -> list:
    """Everything the playback history knows of each item id: several rows for an id whose
    file was replaced, whose title was corrected, or that some plays name better. Neither music nor
    audiobooks: no chart shows them, and nothing tells one theme song from another."""
    return (await db.execute(
        select(
            PlaybackSession.item_id,
            PlaybackSession.item_type,
            PlaybackSession.item_name,
            PlaybackSession.series_name,
            PlaybackSession.series_id,
            PlaybackSession.season_number,
            PlaybackSession.episode_number,
            PlaybackSession.file_name,
            PlaybackSession.duration_ticks.label("runtime_ticks"),
            and_(
                PlaybackSession.item_type == EPISODE,
                PlaybackSession.session_key.startswith(IMPORTED_BY_SERIES_PREFIX, autoescape=True),
            ).label("bears_its_series"),
        )
        .where(PlaybackSession.item_type.not_in(AUDIO_ITEM_TYPES))
        .distinct()
    )).all()


async def _rewrite(db: AsyncSession, pairs: dict[str, str]) -> dict[str, int]:
    """Move the history rows onto the new ids."""
    counts: dict[str, int] = {}
    # What the server did not know of the old id, it is asked again under the new one.
    asked_again = {"language_certain": case((PlaybackSession.language_certain.is_(True), True))}
    for model, label, also in (
        (PlaybackSession, "playback_sessions", asked_again),
        (PlaybackCompletion, "playback_completions", {}),
        (PlaybackPauseEvent, "playback_pause_events", {}),
    ):
        touched = 0
        for old_id, new_id in pairs.items():
            res = await db.execute(
                update(model).where(model.item_id == old_id).values(item_id=new_id, **also)
            )
            touched += res.rowcount or 0
        counts[label] = touched
    return counts


async def repair_recreated_items(
    db: AsyncSession, *, apply: bool = False, collect_details: bool = False, admin_user_id: int | None = None,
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
    # The answers can take minutes: they are awaited without a connection of the pool.
    await release_connection(db)
    try:
        played = {r.item_id for r in rows} | {r.series_id for r in rows if r.series_id and not is_named(r.series_id)}
        alive = await _known_ids(client, url, api_key, sorted(played))
    except Exception as exc:  # noqa: BLE001 -- nothing was written, say so plainly
        logger.warning("[RECREATED] could not list the live ids: %s", exc)
        return {"error": "lookup_failed"}

    history = by_item(rows)
    orphans = [past for past in history if past.item_id not in alive]
    known, library = await read_known(db, history, orphans), await read_library(db, orphans)
    await release_connection(db)
    pairing = await pair_orphans(Server(client, url, api_key), known, library, history, orphans)
    pairs = pairing.pairs
    found = lines_of(pairing.found, "to", lambda past: {pairs[past.item_id]})
    left = lines_of(pairing.left, "reason", episodes_played)

    result = {
        "candidates": count_of(found) + count_of(left),
        "paired": count_of(found),
        "skipped": count_of(left),
        "skipped_titles": left[:MOST_LINES],
        "unanswered": [past.item_id for past, reason in pairing.left if reason == LOOKUP_FAILED],
        "renamed_series": [
            {"from": old, "to": new} for series in pairing.series for old, new in sorted(series.new_names.items())
        ],
        "applied": False,
    }
    if collect_details:
        result["details"] = found[:MOST_LINES]

    if apply and pairs:
        async with outside_recalculation(db) as is_free:
            if not is_free:
                logger.info("[RECREATED] left for the next pass: a recalculation is running")
                return {**result, "error": RECALCULATION_RUNNING}
            moves = await plan_moves(db, pairing.series, known)
            told_by = [{"id": one.id, "by": one.by, "from": sorted(one.back)} for one in pairing.series]
            await journal_relink(db, pairs, moves.names, moves.series_ids, told_by, admin_user_id=admin_user_id)
            await forget_given_lengths(db, pairs)
            rewritten = await _rewrite(db, pairs)
            rewritten["series_name"] = await write_moves(db, moves)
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
            forget_calendar()
            result["applied"] = True
            logger.info(
                "[RECREATED] relinked %s item(s) over %s row(s), %s left aside",
                len(pairs), sum(rewritten.values()), len(pairing.left),
            )
    if apply:
        await follow_new_names(db, rows, alive, admin_user_id=admin_user_id)
    return result
