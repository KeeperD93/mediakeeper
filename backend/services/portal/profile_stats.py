"""
    Profile page data aggregation for Portal — orchestrator.

Builds the full profile payload in a single call by delegating each
block to a focused module:

  - profile_stats_playback.py — totals, streak, record, rewatched, genres, day stats.
  - profile_stats_history.py  — recent watches, user requests, paginated variants.
  - profile_stats_ranking.py  — monthly XP rank, percentile, movement, top-5 leaderboard.

Public API (re-exported):
  - get_profile_full(db, user, profile) → full dashboard dict
  - get_watch_history_paginated(...)
  - get_my_requests_paginated(...)
"""
from sqlalchemy.ext.asyncio import AsyncSession

from models.portal.profile import UserProfile
from models.user import User
from services.instance_time import get_instance_zone
from services.portal.exclusions import get_exclusion_filters
from services.portal.media_title_localize import localize_titles
from services.portal.personal import _playback_user_filter
from services.portal.profile_stats_history import (
    fetch_my_requests,
    fetch_recent_watches,
    get_my_requests_paginated,
    get_watch_history_paginated,
)
from services.portal.profile_stats_next import fetch_next_to_finish
from services.portal.profile_stats_playback import (
    compute_calendar_stats,
    compute_genre_stats,
    compute_longest_session,
    compute_media_type_ratio,
    compute_most_rewatched,
    compute_totals,
)
from services.portal.profile_stats_playback import (
    compute_streak as _compute_streak,
)
from services.portal.profile_stats_ranking import (
    compute_ranking,
    tier_for_level,
    title_for_level,
)
from services.portal.streak_pauses import load_paused_days
from services.portal.year_in_review import year_to_invite_to


async def get_profile_full(
    db: AsyncSession, user: User, profile: UserProfile, *, lang: str = "fr",
) -> dict:
    """
    Aggregate all data needed by the profile page in a single call:
    playback stats, genre breakdown, recent watches, requests, ranking, title, tier.
    """
    user_filter = _playback_user_filter(user, profile)
    # Load exclusion filters once — same blacklist as the Statistics module
    # (theme songs, intros, test content). Applied to all PlaybackSession queries.
    excl_filters = await get_exclusion_filters(db)
    zone = await get_instance_zone(db)
    paused = await load_paused_days(db)

    # One query at a time, on purpose: an AsyncSession is not safe for concurrent
    # tasks, and gathering these would buy nothing anyway — SQLAlchemy's asyncpg
    # adapter holds a per-connection lock around every statement, so the queries
    # queue behind each other whatever the caller does.
    totals = await compute_totals(db, user_filter, excl_filters)
    streak = await _compute_streak(db, user_filter, excl_filters, zone, paused)
    calendar_stats = await compute_calendar_stats(db, user_filter, excl_filters, zone)
    rewatched = await compute_most_rewatched(db, user_filter, excl_filters)
    genre_stats = await compute_genre_stats(db, user, profile, user_filter, excl_filters)
    longest_session = await compute_longest_session(db, user_filter, excl_filters)
    media_ratio = await compute_media_type_ratio(db, user_filter, excl_filters)
    recent_watches = await fetch_recent_watches(db, user_filter, excl_filters)
    my_requests = await fetch_my_requests(db, user)
    next_to_finish = await fetch_next_to_finish(db, user_filter, excl_filters)
    ranking = await compute_ranking(db, user, zone=zone, lang=lang)
    year_in_review = await year_to_invite_to(db, user.id, (user_filter, *excl_filters), zone)

    total_plays, total_minutes = totals
    most_rewatched, most_rewatched_movie, most_rewatched_series = rewatched

    # Re-resolve the media-carousel titles (frozen Emby / request names) to
    # the viewer's locale; those already in it are served as-is (no TMDB call).
    recent_watches = await localize_titles(db, recent_watches, lang, item_key="emby_item_id")
    next_to_finish = await localize_titles(db, next_to_finish, lang, item_key="emby_item_id")
    my_requests = await localize_titles(db, my_requests, lang)

    level = profile.level if profile else 1

    return {
        "stats": {
            "total_plays": total_plays,
            "total_minutes": total_minutes,
            "streak": streak,
            "most_rewatched": most_rewatched,
            "most_rewatched_movie": most_rewatched_movie,
            "most_rewatched_series": most_rewatched_series,
            "top_genres": genre_stats,
            "longest_session_minutes": longest_session,
            "media_ratio": media_ratio,
            **calendar_stats,
        },
        "ranking": ranking,
        "title_key": title_for_level(level),
        "rank_tier": tier_for_level(level),
        "recent_watches": recent_watches,
        "my_requests": my_requests,
        "next_to_finish": next_to_finish,
        "year_in_review": year_in_review,
    }


__all__ = [
    "get_profile_full",
    "get_watch_history_paginated",
    "get_my_requests_paginated",
]
