"""What was watched last, for the profile page and for the page of everything watched.

Internal helpers (ratio maths, per-item/per-series lookups, series
watch-state resolver) live in ``profile_stats_recent_helpers.py``.
"""
import asyncio
import logging
from collections.abc import Collection, Sequence

from sqlalchemy import Row, Select, desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import release_connection
from core.http_client import get_internal_client
from models.playback_stats import PlaybackSession
from services.portal._watch_threshold import WATCHED_THRESHOLD
from services.portal.profile_stats_emby import (
    _bulk_fetch_emby_info,
    find_series,
    resolve_emby_user_id,
)
from services.portal.profile_stats_recent_helpers import (
    _max_ratio_per_item,
    _max_ratio_per_series,
    _series_watch_status,
    _session_ratio,
)
from services.settings import (
    build_emby_deep_link,
    get_active_media_source,
    get_emby_public_url,
    get_emby_server_id,
)

logger = logging.getLogger("mediakeeper.portal.profile_stats")

WATCHED, IN_PROGRESS = "watched", "in_progress"

# Ignore items barely started — below 10 % the user was just sampling
# the title. Prevents titles previewed then reset to 0 from clogging
# "Recent watches" as "In progress" entries.
RECENT_MIN_PROGRESS = 0.10
_RECENT_SHOWN = 20
# The plays read to find them, and the titles asked about at most.
_RECENT_PLAYS, _TITLES_AT_ONCE = 120, 40


def last_plays(user_filter, excl_filters: list) -> Select:
    """What ``cards_of`` needs of each play, the latest first."""
    return (
        select(
            PlaybackSession.item_name, PlaybackSession.item_id, PlaybackSession.item_type,
            PlaybackSession.series_name, PlaybackSession.series_id, PlaybackSession.started_at,
            PlaybackSession.position_ticks, PlaybackSession.duration_ticks,
        )
        .where(user_filter, *excl_filters)
        .order_by(desc(PlaybackSession.started_at))
    )


async def fetch_recent_watches(
    db: AsyncSession, user_filter, excl_filters: list,
) -> list[dict]:
    """The last 20 titles watched, without those only sampled."""
    try:
        plays = (await db.execute(last_plays(user_filter, excl_filters).limit(_RECENT_PLAYS))).all()
        cards = await cards_of(db, user_filter, excl_filters, plays)
        shown = [
            card for card in cards
            if card.pop("progress") >= RECENT_MIN_PROGRESS or card["watch_status"] == WATCHED
        ][:_RECENT_SHOWN]
        # Every title shown is in Emby: with its address, MediaCard renders
        # the green dot + "Play" CTA.
        source = await get_active_media_source(db)
        await release_connection(db)
        public_url = get_emby_public_url(source) if source else ""
        server_id = await get_emby_server_id(source) if shown and public_url else ""
        for card in shown:
            card["emby_url"] = build_emby_deep_link(public_url, card["emby_item_id"], server_id) if public_url else ""
        return shown
    except Exception as e:
        logger.debug("[PROFILE] recent watches error: %s", e)
        return []


async def cards_of(
    db: AsyncSession, user_filter, excl_filters: list, plays: Sequence[Row],
) -> list[dict]:
    """One card for each title of ``plays``, in their order: a film, or a series whatever was watched of it.

    A title is known by its id, never by its name: a remake bears that of the film, and a series that of a
    film. One without a TMDB number, a picture or a series to belong to has no card: it would open nothing.
    ``progress`` says how much of it was played at best, for the caller to take off."""
    source = await get_active_media_source(db)
    if not source or source.get("source") not in ("emby", "jellyfin"):
        return []
    emby_url, emby_key = source.get("url", "").rstrip("/"), source.get("api_key", "")
    emby_uid = await resolve_emby_user_id(db, user_filter)
    await release_connection(db)

    known = await find_series(
        {(play.series_id, play.series_name) for play in plays if _is_story(play)}, emby_url, emby_key,
    )
    titles: dict[tuple[str, str], Row] = {}
    for play in plays:
        if _is_story(play):
            kind, emby_id = "tv", known.get((play.series_id, play.series_name))
        else:
            kind, emby_id = "movie", play.item_id if play.item_type == "Movie" else None
        if emby_id:
            titles.setdefault((kind, emby_id), play)
        if len(titles) == _TITLES_AT_ONCE:
            break
    info = await _bulk_fetch_emby_info([emby_id for _, emby_id in titles], emby_url, emby_key)
    titles = {
        key: play for key, play in titles.items()
        if (said := info.get(key[1])) and said["tmdb_id"] and said["has_image"]
    }

    films = [emby_id for kind, emby_id in titles if kind == "movie"]
    shows = {emby_id: play.series_name for (kind, emby_id), play in titles.items() if kind == "tv"}
    seen = await _films_seen(films, emby_uid, emby_url, emby_key)
    film_progress = await _max_ratio_per_item(db, user_filter, excl_filters, films)
    show_progress = await _max_ratio_per_series(db, user_filter, excl_filters, list(shows.values()))
    await release_connection(db)
    show_status = await _status_of_series(db, user_filter, excl_filters, shows, emby_uid, emby_url, emby_key)

    cards = []
    for (kind, emby_id), play in titles.items():
        best = film_progress.get(emby_id, 0.0) if kind == "movie" else show_progress.get(play.series_name, 0.0)
        progress = max(best, _session_ratio(play.position_ticks, play.duration_ticks))
        if kind == "tv":
            status = show_status[emby_id]
        else:
            status = WATCHED if seen.get(emby_id, progress >= WATCHED_THRESHOLD) else IN_PROGRESS
        cards.append({
            "title": play.series_name if kind == "tv" else play.item_name,
            "emby_item_id": emby_id,
            "tmdb_id": info[emby_id]["tmdb_id"],
            "poster_url": f"/api/emby/image/{emby_id}?type=Primary",
            "media_type": kind,
            "watched_at": play.started_at.isoformat() if play.started_at else None,
            "watch_status": status,
            "availability": "full",
            "progress": progress,
        })
    return cards


def _is_story(play: Row) -> bool:
    """An episode, whose series has the card."""
    return play.item_type == "Episode" and bool(play.series_name)


async def _films_seen(
    films: Collection[str], emby_uid: str | None, emby_url: str, emby_key: str,
) -> dict[str, bool]:
    """Whether the media server says each was watched: it covers both real plays and « Mark as played ».
    Those it says nothing of are left to their plays."""
    if not films or not emby_uid:
        return {}
    try:
        res = await get_internal_client().get(
            f"{emby_url}/Users/{emby_uid}/Items",
            params={"Ids": ",".join(films), "Fields": "UserData"},
            headers={"X-Emby-Token": emby_key}, timeout=10.0,
        )
        items = res.json().get("Items", []) if res.status_code == 200 else []
    except Exception as exc:
        logger.debug("[PROFILE] films seen error: %s", exc)
        return {}
    return {item.get("Id", ""): bool((item.get("UserData") or {}).get("Played")) for item in items}


async def _status_of_series(
    db: AsyncSession, user_filter, excl_filters: list, shows: dict[str, str],
    emby_uid: str | None, emby_url: str, emby_key: str,
) -> dict[str, str]:
    """All at once when the media server knows the member. Otherwise one by one: the plays are read, and a
    database session answers one question at a time."""
    asked = [
        _series_watch_status(db, user_filter, excl_filters, name, emby_id, emby_url, emby_key, emby_uid)
        for emby_id, name in shows.items()
    ]
    told = await asyncio.gather(*asked) if emby_uid else [await one for one in asked]
    return dict(zip(shows, told, strict=True))
