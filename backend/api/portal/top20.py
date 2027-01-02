"""Top 20 most played media this month — same logic as stats_aggregator.

The URL route, the function name and the tags are intentionally kept
as ``top20`` so the frontend and any external consumers that already
hit ``/api/portal/top20`` keep working unchanged. Only the file and
the logger scope were renamed to reflect the real rank depth (20).
"""
import asyncio
import logging
import time
from datetime import UTC, datetime
from fastapi import APIRouter, Depends
from sqlalchemy import select, func, desc, distinct
from sqlalchemy.ext.asyncio import AsyncSession

from constants.leaderboard import LeaderboardPeriod
from core.database import get_db, release_connection
from core.http_client import get_internal_client
from core.i18n import get_request_locale
from core.ttl_cache import TTLCache
from models.user import User
from models.portal.profile import UserProfile
from models.playback_stats import PlaybackSession
from api.portal.deps import get_current_profile
from services.instance_time import get_instance_zone
from services.portal._leaderboard_periods import period_bounds
from services.portal._watch_threshold import watched_session_filter
from services.portal.available_localize import localize_emby_items
from services.tmdb import get_meta_cached, release_before_tmdb
from services.settings import (
    get_active_media_source,
    get_emby_public_url,
    get_emby_server_id,
    build_emby_deep_link,
)

router = APIRouter(prefix="/top20", tags=["portal-top20"])
logger = logging.getLogger("mediakeeper.portal.top20")

_series_id_cache: dict[str, str] = {}
# Cap the name→id memo so a library with many distinct series can't grow it
# without bound over the process lifetime; drop it wholesale when full.
_SERIES_ID_CACHE_MAX = 2000

# The Top 20 ranking is identical for every viewer (global "most played this
# month"), so cache the whole base payload briefly: repeated loads skip the
# playback aggregation + Emby/TMDB round-trips. Per-viewer title/synopsis
# localisation is layered on at read time (its own TMDB cache keeps that cheap),
# so the shared base cache never leaks one viewer's language to another.
# One reading at a time: forty members arriving after a restart would otherwise ask
# TMDB forty times over, be refused, and share a row without its lengths.
_rankings = TTLCache(ttl_seconds=600)
# How long the media server, then TMDB, are asked about the titles: silent, each question
# waits for its own limit, and the row for the twenty of them.
_ASKING_SECONDS = 6.0
# The media server is asked about that many series at a time. Those it had no time to give have
# neither poster nor link: the row is read again soon, and it then only looks for these.
_AT_A_TIME, _CUT_SHORT_SECONDS = 4, 60


async def _enrich_top20_meta(items: list[dict], db: AsyncSession) -> None:
    """Stamp runtime + year + TMDB rating on Top 20 items in-place.

    The lookup is cheap thanks to the TMDB meta cache (24h TTL). Items
    without a tmdb_id stay untouched, and per-item TMDB failures are
    logged but never propagated — a single hiccup must not kill the
    whole payload. Past ``_ASKING_SECONDS``, the rest stays untouched too.
    """
    until = time.monotonic() + _ASKING_SECONDS
    for it in items:
        tid = it.get("tmdb_id")
        mtype = it.get("media_type")
        if not tid or not mtype:
            continue
        if time.monotonic() >= until:
            logger.warning("[TOP20] TMDB is too slow, some titles go without their length")
            break
        try:
            meta = await get_meta_cached(int(tid), mtype, db)
        except Exception as e:
            logger.warning("[TOP20] meta enrich failed for %s/%s: %s", mtype, tid, e)
            continue
        if meta.get("runtime"):
            it["runtime"] = meta["runtime"]
        if meta.get("year"):
            it["year"] = meta["year"]
        if meta.get("vote"):
            it["vote"] = meta["vote"]


async def _find_series_id(series_name: str, url: str, api_key: str) -> str | None:
    """Find the Emby Series item ID by name for poster lookup."""
    if series_name in _series_id_cache:
        return _series_id_cache[series_name]
    client = get_internal_client()
    try:
        res = await client.get(
            f"{url}/Items",
            params={
                "SearchTerm": series_name,
                "IncludeItemTypes": "Series",
                "Recursive": "true",
                "Limit": "1",
            },
            headers={"X-Emby-Token": api_key},
        )
        if res.status_code == 200:
            items = res.json().get("Items", [])
            if items:
                sid = items[0].get("Id", "")
                if len(_series_id_cache) >= _SERIES_ID_CACHE_MAX:
                    _series_id_cache.clear()
                _series_id_cache[series_name] = sid
                return sid
    except Exception:  # noqa: S110 -- intentional best-effort fallback, silently degrades to default behaviour
        pass
    return None


async def _find_series_ids(names: list[str], url: str, api_key: str) -> tuple[dict[str, str | None], bool]:
    """By name, then whether there was time for all."""
    turn, until, is_whole = asyncio.Semaphore(_AT_A_TIME), time.monotonic() + _ASKING_SECONDS, True

    async def find(name: str) -> str | None:
        nonlocal is_whole
        async with turn:
            if time.monotonic() < until:
                return await _find_series_id(name, url, api_key)
        is_whole = False
        return None

    return dict(zip(names, await asyncio.gather(*map(find, names)), strict=True)), is_whole


@router.get("")
async def get_top20(
    up: tuple[User, UserProfile] = Depends(get_current_profile),
    db: AsyncSession = Depends(get_db),
    locale: str = Depends(get_request_locale),
):
    """Top 20 most played items this month (movies + series mixed).

    Name kept as ``top20`` for URL backwards-compatibility with
    existing clients / links, but the row is rendered as "Top 20 du
        mois sur Emby" on the Portal home. The merge pulls 20 movies
    and 20 series, sorts by play count, and returns the top 20 of
    the combined list — so a dominant-movies month still surfaces
    up to 20 movies, and a series-heavy month up to 20 series.
    """
    here = datetime.now(UTC).astimezone(await get_instance_zone(db))
    month_start = period_bounds(LeaderboardPeriod.MONTH, here).start
    month = str(month_start)
    if not _rankings.is_fresh(month):
        await release_connection(db)  # whoever waits for the reading of another holds none
    cut_short: list[bool] = []
    items = await _rankings.get_or_set(month, lambda: _ranking(db, month_start, cut_short))
    if cut_short:
        _rankings.read_again_in(month, _CUT_SHORT_SECONDS)
    return {"items": await localize_emby_items(db, items, locale)}


async def _ranking(db: AsyncSession, month_start: datetime | None, cut_short: list[bool]) -> list[dict]:
    """The row everybody shares, its titles as the library names them. ``cut_short`` gets something
    when series were left without their poster for want of time."""
    # Get Emby config for series poster lookup. ``emby_url`` is the
    # internal URL used by the backend itself; ``public_url`` is what
    # we hand out in user-facing deep links (HTTPS when configured).
    source = await get_active_media_source(db)
    emby_url = ""
    emby_key = ""
    if source and source.get("source") in ("emby", "jellyfin"):
        emby_url = source.get("url", "").rstrip("/")
        emby_key = source.get("api_key", "")
    public_url = get_emby_public_url(source) if source else ""

    # Top movies — count = distinct viewers (1 user re-watching the
    # same film stays at 1). Sub-85% sessions are dropped so a movie
    # someone sampled for 5 minutes doesn't crowd the chart.
    watched = watched_session_filter()
    movies = (await db.execute(
        select(
            PlaybackSession.item_name,
            PlaybackSession.item_id,
            func.count(distinct(PlaybackSession.user_id)).label("play_count"),
        )
        .where(
            PlaybackSession.item_type == "Movie",
            PlaybackSession.started_at >= month_start,
            watched,
        )
        .group_by(PlaybackSession.item_name, PlaybackSession.item_id)
        .order_by(desc("play_count"))
        .limit(20)
    )).all()

    # Top series — count = distinct viewers per series. Without the
    # DISTINCT, a single user binging 100 episodes would push the show
    # past every movie in the chart (which always count 1 per user).
    # Episodes are filtered to the watch threshold first so a quick
    # peek at the first 5 minutes doesn't qualify the series.
    series = (await db.execute(
        select(
            PlaybackSession.series_name,
            func.count(distinct(PlaybackSession.user_id)).label("play_count"),
        )
        .where(
            PlaybackSession.item_type == "Episode",
            PlaybackSession.series_name.isnot(None),
            PlaybackSession.started_at >= month_start,
            watched,
        )
        .group_by(PlaybackSession.series_name)
        .order_by(desc("play_count"))
        .limit(20)
    )).all()

    # Emby and TMDB are asked from here on: they can be slow, and everything is read.
    await release_before_tmdb(db)
    server_id = await get_emby_server_id(source) if source else ""

    def _watch_link(item_id: str | None) -> str:
        return build_emby_deep_link(public_url, item_id, server_id)

    items: list[dict] = []
    for r in movies:
        items.append({
            "id": r.item_id,
            "emby_item_id": r.item_id,
            "title": r.item_name,
            "media_type": "movie",
            "play_count": r.play_count,
            "poster_url": f"/api/emby/image/{r.item_id}?type=Primary",
            # Pre-computed deep link + availability so MediaCard can render
            # the green "Regarder" button + the green dot without an extra
            # availability lookup (Top 20 items are always in Emby).
            "emby_url": _watch_link(r.item_id),
            "availability": "full",
        })

    series_ids: dict[str, str | None] = {}
    if emby_url and emby_key:
        series_ids, is_whole = await _find_series_ids([r.series_name for r in series], emby_url, emby_key)
        if not is_whole:
            logger.warning("[TOP20] the media server is too slow, some series wait for their poster")
            cut_short.append(True)
    for r in series:
        series_id = series_ids.get(r.series_name)
        poster_id = series_id or ""
        items.append({
            "id": series_id or r.series_name,
            "emby_item_id": series_id,
            "title": r.series_name,
            "media_type": "tv",
            "play_count": r.play_count,
            "poster_url": f"/api/emby/image/{poster_id}?type=Primary" if poster_id else "",
            "emby_url": _watch_link(series_id),
            "availability": "full",
        })

    items.sort(key=lambda x: x["play_count"], reverse=True)
    items = items[:20]

    # Resolve the real TMDB ids by batch-fetching ProviderIds from Emby.
    # Without this, the frontend uses the Emby item id as the route
    # param when navigating to /portal/media/:type/:id and the
    # detail page either 404s or loads the WRONG title (an unrelated
    # show whose TMDB id collides with the Emby id). The bug surfaced
    # on 9-1-1 → tv/77 (Dateline), Big Bang Theory → 68088 (Gakuen
    # Handsome), etc. The fix is to ask Emby for ProviderIds.Tmdb on
    # each top item once and stamp it onto the payload.
    if emby_url and emby_key:
        emby_ids = [it["emby_item_id"] for it in items if it.get("emby_item_id")]
        if emby_ids:
            client = get_internal_client()
            try:
                res = await client.get(
                    f"{emby_url}/Items",
                    params={
                        "Ids": ",".join(emby_ids),
                        "Fields": "ProviderIds",
                        "Recursive": "true",
                    },
                    headers={"X-Emby-Token": emby_key},
                )
                if res.status_code == 200:
                    by_id = {
                        e.get("Id"): e for e in (res.json().get("Items") or [])
                    }
                    for it in items:
                        eid = it.get("emby_item_id")
                        if not eid or eid not in by_id:
                            continue
                        provs = by_id[eid].get("ProviderIds") or {}
                        tmdb = provs.get("Tmdb") or provs.get("tmdb")
                        if tmdb:
                            try:
                                it["tmdb_id"] = int(tmdb)
                            except (TypeError, ValueError):
                                pass
            except Exception as e:
                logger.warning("[TOP20] tmdb resolve failed: %s", e)

    # Backfill runtime + year so MediaCard can render the poster meta
    # line without a second round-trip on the client. Missing values
    # stay absent and the frontend elides the separator instead of
    # showing an empty " · ".
    await _enrich_top20_meta(items, db)

    return items
