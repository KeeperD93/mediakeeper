"""Relink the history of titles the media server recreated.

Renaming a folder makes the server drop the title and add it again under a new
internal id, and the fresh identification sometimes corrects the official name
too. The history keeps the old id and the old name, so its rows fall out of
reach: the same series shows up twice in the charts and the watched counters
start over for it.

The pairing leans on what a rename never changes, ``_pairing`` says how: the title
once stripped to its letters and digits, then what proves it is the same work. A
title whose pairing is not certain is reported and never rewritten.

What merely names a title, the XP already paid for it above all, moves in the
same transaction: ``_stores`` holds those and guards them, and a store that
comes out of shape rolls the whole relink back. ``_journal`` keeps what was moved.

Shared by the manual ``/api/stats/migrate/recreated-items`` endpoint and the
periodic library-cache refresh, like ``repair_library_names`` next door.
"""
import logging
from collections import defaultdict
from collections.abc import Iterable
from itertools import batched

from sqlalchemy import case, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from constants.full_recalc import RECALCULATION_RUNNING
from constants.playback import AUDIO_ITEM_TYPES
from constants.stats_repair import LOOKUP_FAILED
from core.http_client import get_internal_client
from models.playback_stats import (
    PlaybackCompletion,
    PlaybackPauseEvent,
    PlaybackSession,
)
from models.portal.removed_title import RemovedTitle
from services.portal.named_ids import is_named
from services.portal.recalc_lock import outside_recalculation
from services.settings import get_active_media_source
from services.stats_aggregator.recreated._journal import CHUNK, journal_relink
from services.stats_aggregator.recreated._lookup import _known_ids
from services.stats_aggregator.recreated._pairing import Pairing, pair_orphans
from services.stats_aggregator.recreated._stores import (
    forget_calendar,
    rewrite_stores,
)
from services.title_evidence import plain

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
        )
        .where(PlaybackSession.item_type.not_in(AUDIO_ITEM_TYPES))
        .distinct()
    )).all()


async def _series_moves(db: AsyncSession, pairing: Pairing) -> list[dict]:
    """The plays taking the new id of a recreated series, by the id they had: those about to be
    relinked, and every other that bears the same once most of its episodes are, under the name of
    the series or one it is proved to have had. One episode proves little of the others, since two
    series of one name can share a title. The name proves nothing: a namesake keeps its own id, and
    a play without one stays without."""
    pairs = pairing.pairs
    spellings: dict[str, list[str]] = defaultdict(list)
    for name, new_id in pairing.series.items():
        spellings[new_id].append(name)
    moves: dict[tuple[str | None, str], list[int]] = defaultdict(list)
    for new_id, names in spellings.items():
        so_named = PlaybackSession.series_name.in_(names)
        plays = (await db.execute(
            select(
                PlaybackSession.id, PlaybackSession.item_id, PlaybackSession.series_name, PlaybackSession.series_id,
                so_named.label("so_named"),
            )
            .where(or_(so_named, PlaybackSession.series_id.in_(select(PlaybackSession.series_id).where(so_named))))
            .order_by(PlaybackSession.id)
        )).all()
        known_as = pairing.known_as.get(new_id, ())
        plays = [play for play in plays if play.so_named or (play.series_id, plain(play.series_name)) in known_as]
        episodes: dict[str, set[str]] = defaultdict(set)
        for play in plays:
            if play.series_id:
                episodes[play.series_id].add(play.item_id)
        back = {play.item_id for play in plays if play.so_named and play.item_id in pairs}
        replaced = {old for old, items in episodes.items() if 2 * len(items & back) > len(items)}
        for play in plays:
            # Paired under another name, it goes with the series found under that name.
            if play.series_id != new_id and (play.so_named if play.item_id in pairs else play.series_id in replaced):
                moves[play.series_id, new_id].append(play.id)
    return [{"from": old, "to": new, "plays": plays} for (old, new), plays in moves.items()]


async def _move_series(db: AsyncSession, moves: list[dict]) -> None:
    for move in moves:
        for start in range(0, len(move["plays"]), CHUNK):
            plays = move["plays"][start:start + CHUNK]
            for model, play_id in ((PlaybackSession, PlaybackSession.id), (PlaybackCompletion, PlaybackCompletion.session_id)):
                await db.execute(update(model).where(play_id.in_(plays)).values(series_id=move["to"]))


async def _forget_given_lengths(db: AsyncSession, item_ids: Iterable[str]) -> None:
    """The length that came with an id of ours goes once its episode is back, and only then: the server says how
    long its file lasts, and nothing would say it again of one that is gone. The play may bear another id by then:
    the name of its series tells that we gave it."""
    named = await db.scalars(select(RemovedTitle.title).where(is_named(RemovedTitle.emby_item_id)))
    ours = {plain(name) for name in named}
    if not ours:
        return
    for items in batched(item_ids, CHUNK, strict=False):
        plays = await db.execute(
            select(PlaybackSession.id, PlaybackSession.series_name)
            .where(PlaybackSession.item_id.in_(items), PlaybackSession.runtime_ticks.is_not(None))
        )
        given = [play.id for play in plays if plain(play.series_name) in ours]
        for some in batched(given, CHUNK, strict=False):
            await db.execute(update(PlaybackSession).where(PlaybackSession.id.in_(some)).values(runtime_ticks=None))


async def _rewrite(db: AsyncSession, pairs: dict[str, str], names: dict[str, str]) -> dict:
    """Move the history rows onto the new ids, then onto the new titles."""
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
    try:
        alive = await _known_ids(client, url, api_key, sorted({r.item_id for r in rows}))
    except Exception as exc:  # noqa: BLE001 -- nothing was written, say so plainly
        logger.warning("[RECREATED] could not list the live ids: %s", exc)
        return {"error": "lookup_failed"}

    orphans = [r for r in rows if r.item_id not in alive]
    pairing = await pair_orphans(client, url, api_key, orphans)
    pairs, skipped = pairing.pairs, pairing.skipped
    names = await _renamed_series(client, url, api_key, pairing.series)

    result = {
        "candidates": len(pairs) + len(skipped),
        "paired": len(pairs),
        "skipped": len(skipped),
        "skipped_titles": skipped[:50],
        "unanswered": [title["item_id"] for title in skipped if title["reason"] == LOOKUP_FAILED],
        "renamed_series": names,
        "applied": False,
    }
    if collect_details:
        result["details"] = pairing.details

    if apply and pairs:
        async with outside_recalculation(db) as is_free:
            if not is_free:
                logger.info("[RECREATED] left for the next pass: a recalculation is running")
                return {**result, "error": RECALCULATION_RUNNING}
            moves = await _series_moves(db, pairing)
            await journal_relink(db, pairs, names, moves, admin_user_id=admin_user_id)
            await _move_series(db, moves)
            await _forget_given_lengths(db, pairs)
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
            forget_calendar()
            result["applied"] = True
            logger.info(
                "[RECREATED] relinked %s item(s) over %s row(s), %s left aside",
                len(pairs), sum(rewritten.values()), len(skipped),
            )
    return result
