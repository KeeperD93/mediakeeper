"""Mark open media requests ``available`` once Emby holds what they asked for.

Runs as its own scheduled task so it works whether or not Discord
notifications are configured. A movie is served as soon as the Emby <-> TMDB
index holds it; a series once every requested episode that has already aired
is in Emby, with the airing rules of the portal availability pill.
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timezone

from sqlalchemy import Row, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from constants.notifications import (
    NOTIF_REQUEST_AVAILABLE,
    NOTIF_REQUEST_SEASON_AVAILABLE,
)
from constants.requests import OPEN_REQUEST_STATUSES, REQUEST_AVAILABLE
from constants.tmdb_media import TMDB_MEDIA_TV
from constants.tmdb_status import TMDB_TERMINAL_STATUSES
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.request import MediaRequest
from services.portal import notifications as notif_svc
from services.portal.achievements import BESIDE_WATCHING, safe_check_all_achievements
from services.watchlist_scanner._emby import EmbyUnavailable, _get_emby_episodes
from services.watchlist_scanner._tmdb import (
    TmdbSilent,
    Turns,
    _tmdb_season,
    _tmdb_series,
)
from services.watchlist_tracking import get_ignored

logger = logging.getLogger("mediakeeper.portal.requests")

# The requests whose series TMDB said nothing of at the last pass.
_unanswered: dict = {}


async def fulfill_open_requests(db: AsyncSession) -> int:
    """Flip every open request whose content is in Emby, notify each requester
    and re-check their trophies. Returns the number of requests flipped."""
    # Plain rows, not ORM objects: the rollback after a failed request would expire them.
    rows = (await db.execute(
        select(
            MediaRequest.id, MediaRequest.user_id, MediaRequest.tmdb_id,
            MediaRequest.media_type, MediaRequest.title, MediaRequest.poster_url,
            MediaRequest.requested_seasons, MediaRequest.notified_seasons,
        )
        .where(MediaRequest.status.in_(OPEN_REQUEST_STATUSES))
        .order_by(MediaRequest.created_at, MediaRequest.id)
    )).all()
    if not rows:
        return 0

    # A title can have several index rows (re-import leaves an orphan behind).
    emby_ids: dict[tuple[int, str], list[str]] = {}
    for tmdb_id, media_type, emby_item_id in await db.execute(
        select(EmbyTmdbIndex.tmdb_id, EmbyTmdbIndex.media_type, EmbyTmdbIndex.emby_item_id)
        .where(EmbyTmdbIndex.tmdb_id.in_([r.tmdb_id for r in rows]))
    ):
        emby_ids.setdefault((tmdb_id, media_type), []).append(emby_item_id)

    ignored: set[str] | None = None
    requesters: set[int] = set()
    flipped = 0
    turns, has_stopped = Turns(_unanswered), False
    for req in turns.in_order(rows, lambda req: req.id):
        item_ids = emby_ids.get((req.tmdb_id, req.media_type))
        if not item_ids:
            continue
        try:
            if req.media_type == TMDB_MEDIA_TV:
                if has_stopped:
                    continue  # the films go on, they ask TMDB nothing
                if ignored is None:
                    ignored = set(await get_ignored(db))
                is_ready = await _series_ready(db, req, item_ids, ignored)
                turns.heard(req.id)
                if not is_ready:
                    continue
            if await _mark_available(db, req):
                flipped += 1
                if req.user_id is not None:
                    requesters.add(req.user_id)
        except TmdbSilent:
            if turns.silent(req.id):
                has_stopped = True
                logger.warning("[REQUEST] TMDB does not answer: the other series wait for the next pass")
        except Exception:
            # One failing request must not block the others; it is retried next run.
            await db.rollback()
            logger.exception("[REQUEST] fulfilment failed for request_id=%s", req.id)

    for user_id in requesters:
        await safe_check_all_achievements(
            db, user_id=user_id, source="request_status_change", only=BESIDE_WATCHING,
        )
    if flipped:
        logger.info("[REQUEST] %s request(s) marked available", flipped)
    return flipped


async def is_request_in_library(db: AsyncSession, req: MediaRequest | Row) -> bool:
    """Whether Emby holds what ``req`` asks for, by the rules of the automatic
    flip above, so a manual "available" agrees with it.

    An unanswerable check reads as "not there", as it always has: telling an
    outage apart from an absence on this path is a change of its own.
    """
    item_ids = list((await db.execute(
        select(EmbyTmdbIndex.emby_item_id).where(
            EmbyTmdbIndex.tmdb_id == req.tmdb_id, EmbyTmdbIndex.media_type == req.media_type,
        )
    )).scalars().all())
    if not item_ids:
        return False
    if req.media_type != TMDB_MEDIA_TV:
        return True
    coverage = await _season_coverage(db, req, item_ids, set(await get_ignored(db)))
    return coverage is not None and coverage[1]


async def _mark_available(db: AsyncSession, req: Row) -> bool:
    """Flip one request and add the bell notification in the same commit.

    The status guard keeps the flip idempotent and leaves alone a request an
    admin moved meanwhile."""
    result = await db.execute(
        update(MediaRequest)
        .where(MediaRequest.id == req.id, MediaRequest.status.in_(OPEN_REQUEST_STATUSES))
        .values(status=REQUEST_AVAILABLE, available_at=datetime.now(timezone.utc))
        .execution_options(synchronize_session="fetch")
    )
    if not result.rowcount:
        return False
    # A GDPR-purged requester (user_id NULL) has no bell to notify.
    if req.user_id is not None:
        await notif_svc.create(db, req.user_id, NOTIF_REQUEST_AVAILABLE, {
            "tmdb_id": req.tmdb_id,
            "media_type": req.media_type,
            "title": req.title,
            "poster_url": req.poster_url,
            "request_id": req.id,
        })
    await db.commit()
    return True


async def _series_ready(
    db: AsyncSession, req: Row, item_ids: list[str], ignored: set[str],
) -> bool:
    """Whether the whole series request is served, telling about any season
    that landed on the way.

    The episode list is already in hand here, so announcing a season costs
    nothing more than the request just made for it.
    """
    coverage = await _season_coverage(db, req, item_ids, ignored, strict=True)
    if coverage is None:
        return False
    served, whole_request = coverage
    if whole_request:
        return True
    await _announce_served_seasons(db, req, served)
    return False


async def _episodes_to_hold(
    db: AsyncSession, req: MediaRequest | Row,
    seasons: dict[int, set[int] | None], *, ended: bool, ignored: set[str], strict: bool,
) -> dict[int, set[int]] | None:
    """Which episodes each requested season must hold for it to count as served.

    Every episode of an ended series counts, otherwise only the aired ones;
    episodes ignored in the Watchlist count as present. ``None`` when TMDB
    cannot answer for one of the seasons.
    """
    today = date.today().isoformat()
    required: dict[int, set[int]] = {}
    for season_number, episodes in seasons.items():
        season = await _tmdb_season(db, req.tmdb_id, season_number, strict=strict)
        if not season:
            return None
        for ep in season.get("episodes", []):
            number = ep.get("episode_number")
            if number is None or (episodes is not None and number not in episodes):
                continue
            air_date = ep.get("air_date") or ""
            if not ended and not (air_date and air_date <= today):
                continue
            if f"{req.tmdb_id}_s{season_number}_e{number}" not in ignored:
                required.setdefault(season_number, set()).add(number)
    return required


async def _season_coverage(
    db: AsyncSession, req: MediaRequest | Row, series_ids: list[str], ignored: set[str], *, strict: bool = False,
) -> tuple[set[int], bool] | None:
    """Which requested seasons Emby holds in full, and whether that is all of them.

    A request with nothing aired yet is served by no season and stays open.

    ``None`` means the question could not be answered — TMDB silent, no API
    key, Emby unreachable — as opposed to "nothing is there": a caller that
    writes down what it saw must not take an outage for an empty library.
    ``strict`` raises ``TmdbSilent`` for the first one: who asks about many stops there.
    """
    wanted = requested_episodes(req.requested_seasons)
    series = await _tmdb_series(db, req.tmdb_id, strict=strict)
    if not series:
        return None
    # A whole-series request covers every regular season (specials excluded).
    seasons = wanted if wanted is not None else {
        s["season_number"]: None for s in series.get("seasons", []) if s.get("season_number")
    }
    required = await _episodes_to_hold(
        db, req, seasons,
        ended=(series.get("status") or "").lower() in TMDB_TERMINAL_STATUSES,
        ignored=ignored, strict=strict,
    )
    if required is None:
        return None
    if not required:
        return set(), False

    present: set[tuple[int, int]] = set()
    try:
        for series_id in series_ids:
            present |= (
                await _get_emby_episodes(db, series_id, present_only=True, strict=True)
            ).keys()
    except EmbyUnavailable as exc:
        logger.debug("[REQUEST] season coverage unknown for tmdb_id=%s: %s", req.tmdb_id, exc)
        return None

    served = {
        season_number
        for season_number, numbers in required.items()
        if all((season_number, number) in present for number in numbers)
    }
    return served, served == set(required)


async def _announce_served_seasons(db: AsyncSession, req: Row, served: set[int]) -> int:
    """Tell the requester about every served season the bell has not said yet.

    The first time a request is looked at, what is already there is written
    down without being announced: a season that landed before anyone could
    hear about it is not news, and a request open since before this shipped
    would otherwise empty its whole run of seasons into one bell. An empty
    list is a request whose state is known, ``NULL`` one never looked at.
    """
    # Read first, lock second: the usual answer is "nothing new", and that
    # one spares the row lock and the write. The rule itself is held by the
    # locked read below, which is what a concurrent pass queues on.
    known = req.notified_seasons
    if known is not None and not served - set(known):
        return 0

    stmt = select(MediaRequest.id, MediaRequest.notified_seasons).where(
        MediaRequest.id == req.id
    )
    bind = db.get_bind()
    if bind is not None and bind.dialect.name != "sqlite":
        stmt = stmt.with_for_update()
    row = (await db.execute(stmt)).first()
    if row is None:
        # The request was deleted while the sweep read Emby: let the lock go.
        await db.rollback()
        return 0
    stored = row.notified_seasons
    # A GDPR-purged requester (user_id NULL) has no bell, but the request still
    # records what it saw so a later reader is not handed the backlog.
    fresh = sorted(served - set(stored)) if stored is not None and req.user_id else []

    told = 0
    for season in fresh:
        if await notif_svc.create(db, req.user_id, NOTIF_REQUEST_SEASON_AVAILABLE, {
            "tmdb_id": req.tmdb_id,
            "media_type": req.media_type,
            "title": req.title,
            "poster_url": req.poster_url,
            "request_id": req.id,
            "season": season,
        }):
            told += 1
    await db.execute(
        update(MediaRequest)
        .where(MediaRequest.id == req.id)
        .values(notified_seasons=sorted(set(stored or ()) | served))
        .execution_options(synchronize_session="fetch")
    )
    await db.commit()
    if told:
        logger.info("[REQUEST] %s season(s) announced for request_id=%s", told, req.id)
    return told


def requested_episodes(raw: list | None) -> dict[int, set[int] | None] | None:
    """Map ``{season: episodes}`` from a request, ``None`` episodes meaning the
    whole season. ``None`` overall means the whole series.

    Reads the request modal's ``{"season": N, "episodes": "all" | [n, ...]}``
    entries and bare season numbers from older rows; an unreadable payload
    falls back to the whole series, the strictest reading."""
    seasons: dict[int, set[int] | None] = {}
    for entry in raw or []:
        if isinstance(entry, int):
            seasons[entry] = None
        elif isinstance(entry, dict) and isinstance(entry.get("season"), int):
            episodes = entry.get("episodes")
            seasons[entry["season"]] = (
                {n for n in episodes if isinstance(n, int)} if isinstance(episodes, list) else None
            )
    return seasons or None
