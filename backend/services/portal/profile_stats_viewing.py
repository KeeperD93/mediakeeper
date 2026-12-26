"""Viewing-pattern stats: genre breakdown, marathon chains, movie/series ratio."""
import logging
from collections import Counter
from datetime import timedelta

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from constants.playback import WATCH_ITEM_TYPES
from models.playback_stats import PlaybackSession
from services.portal._watch_threshold import session_meets_threshold
from services.portal.personal import _infer_genres_from_history_full
from services.portal.personal_utils import FILM_GENRE_OF, GENRE_OF_LOWER_NAME
from services.portal.trophy_rules import load_titles, title_among

logger = logging.getLogger("mediakeeper.portal.profile_stats")

MARATHON_GAP_SECONDS = 30 * 60  # two sessions within 30 min count as the same chain


async def compute_genre_stats(
    db: AsyncSession, user, profile, user_filter=None, excl_filters=None,
) -> list[dict]:
    """Top 8 genres with percentage.

    First tries an instant aggregation across the user's full history: the
    genres TMDB numbers for each title, and the names Emby gave the play, read in
    French and in English (GENRE_OF_LOWER_NAME).
    When neither tells anything, falls back to the sampled + TMDB-fetched
    inference so newer users and legacy users both get stats."""
    try:
        from services.portal.personal import _playback_user_filter
        uf = user_filter if user_filter is not None else _playback_user_filter(user, profile)
        excl = excl_filters or []
        # Walk individual rows so we can dedupe by media before
        # crediting genres. Counting raw sessions would let a series
        # with 100 episodes outweigh a film 100×; the rule is +1 per
        # unique (user × media) once the watch threshold is crossed.
        rows = await db.execute(
            select(
                PlaybackSession.session_key,
                PlaybackSession.item_id,
                PlaybackSession.item_name,
                PlaybackSession.item_type,
                PlaybackSession.series_id,
                PlaybackSession.series_name,
                PlaybackSession.genres,
                PlaybackSession.position_ticks,
                PlaybackSession.duration_ticks,
                func.coalesce(func.nullif(PlaybackSession.duration_ticks, 0), PlaybackSession.runtime_ticks).label("length_ticks"),
            )
            .where(uf, *excl)
        )
        titles = await load_titles(db, uf)
        seen_keys: set[tuple[str, str]] = set()
        counter: Counter[int] = Counter()
        for row in rows.all():
            if not session_meets_threshold(row.position_ticks, row.duration_ticks):
                continue
            if row.item_type == "Episode" and row.series_name:
                key = ("series", row.series_name)
            else:
                key = ("item", row.item_id or "")
            if not key[1] or key in seen_keys:
                continue
            title = title_among(titles, row)
            names = (raw.strip().lower() for raw in (row.genres or "").split(","))
            # Both, as the trophies: TMDB has no horror, thriller nor romance among the genres of the series.
            numbers = {*(title and title.genre_ids or ()), *(GENRE_OF_LOWER_NAME[name] for name in names if name in GENRE_OF_LOWER_NAME)}
            genres = {FILM_GENRE_OF.get(number, number) for number in numbers}
            if genres:
                seen_keys.add(key)
                counter.update(genres)
        if counter:
            total = sum(counter.values()) or 1
            return [
                {"id": gid, "percentage": round(100 * cnt / total), "count": cnt}
                for gid, cnt in counter.most_common(8)
            ]
    except Exception as e:
        logger.debug("[PROFILE] genre stats (DB column) error: %s", e)

    # Fallback — legacy path using TMDB genres weighted by recency
    try:
        _, all_genres = await _infer_genres_from_history_full(db, user, profile)
        total_weight = sum(all_genres.values()) or 1
        return [
            {"id": gid, "percentage": round(100 * w / total_weight), "count": w}
            for gid, w in all_genres.most_common(8)
        ]
    except Exception as e:
        logger.debug("[PROFILE] genre stats (TMDB fallback) error: %s", e)
        return []


async def compute_longest_session(
    db: AsyncSession, user_filter, excl_filters: list,
) -> int:
    """Longest binge-watch chain in minutes. A 'marathon' is a sequence of
    back-to-back playback sessions where each starts within 30 min of the
    others ending. Each session's contribution is capped by its media's
    runtime so a paused/abandoned session doesn't inflate the chain. Films
    and episodes alone, and what two screens play at once counts once.
    Returns the total watched time (in minutes) of the longest chain."""
    try:
        result = await db.execute(
            select(
                PlaybackSession.started_at,
                PlaybackSession.ended_at,
                PlaybackSession.last_seen_at,
                PlaybackSession.duration_ticks,
            )
            .where(user_filter, PlaybackSession.item_type.in_(WATCH_ITEM_TYPES), *excl_filters)
            .order_by(PlaybackSession.started_at)
        )
        chain_secs = 0
        longest_secs = 0
        chain_end = None
        for row in result.all():
            if not row.started_at:
                continue

            media_secs = int(row.duration_ticks / 10_000_000) if row.duration_ticks else 0
            ended = row.ended_at or row.last_seen_at
            elapsed = int((ended - row.started_at).total_seconds()) if ended and ended >= row.started_at else 0
            # Cap elapsed by media runtime — a paused 139h session must not count
            watched = min(elapsed, media_secs) if media_secs > 0 else elapsed
            if watched <= 0:
                watched = media_secs
            if watched <= 0:
                continue

            end = row.started_at + timedelta(seconds=watched)
            if chain_end and (row.started_at - chain_end).total_seconds() <= MARATHON_GAP_SECONDS:
                chain_secs += max(0, int((end - max(chain_end, row.started_at)).total_seconds()))
                chain_end = max(chain_end, end)
            else:
                chain_secs, chain_end = watched, end

            if chain_secs > longest_secs:
                longest_secs = chain_secs
        return longest_secs // 60
    except Exception as e:
        logger.debug("[PROFILE] longest session error: %s", e)
        return 0


async def compute_media_type_ratio(
    db: AsyncSession, user_filter, excl_filters: list,
) -> dict:
    """Total playback time split between movies and series (Episodes).
    Returns counts + minutes for each bucket so the UI can show a ratio
    donut and a 'X movies vs Y episodes' subtitle. Minutes are the measured
    watch time, like the profile total, so pauses don't skew the split."""
    result = {"movie_plays": 0, "movie_minutes": 0, "series_plays": 0, "series_minutes": 0}
    try:
        rows = await db.execute(
            select(
                PlaybackSession.item_type,
                func.count(PlaybackSession.id),
                func.coalesce(func.sum(PlaybackSession.exclusive_seconds), 0),
            )
            .where(user_filter, *excl_filters)
            .group_by(PlaybackSession.item_type)
        )
        for item_type, plays, seconds in rows.all():
            kind = (item_type or "").lower()
            if kind == "movie":
                result["movie_plays"] += plays
                result["movie_minutes"] += seconds // 60
            elif kind == "episode":
                result["series_plays"] += plays
                result["series_minutes"] += seconds // 60
    except Exception as e:
        logger.debug("[PROFILE] media type ratio error: %s", e)
    return result
