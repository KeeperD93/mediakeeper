"""User-requests carousel + paginated variants for the profile page.

The recent-watches logic lives in a sibling module (``profile_stats_recent``)
to keep both files under the 300-line rule.
"""
import logging

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.portal.profile import UserProfile
from models.portal.request import MediaRequest
from models.user import User
from services.portal.exclusions import get_exclusion_filters
from services.portal.personal import _playback_user_filter
from services.portal.profile_stats_recent import (
    cards_of,
    fetch_recent_watches,
    last_plays,
)

logger = logging.getLogger("mediakeeper.portal.profile_stats")

__all__ = [
    "fetch_recent_watches",
    "fetch_my_requests",
    "get_watch_history_paginated",
    "get_my_requests_paginated",
]


async def fetch_my_requests(db: AsyncSession, user: User) -> list[dict]:
    """Last 20 requests created by the user."""
    my_requests: list[dict] = []
    try:
        result = await db.execute(
            select(MediaRequest)
            .where(MediaRequest.user_id == user.id)
            .order_by(desc(MediaRequest.created_at))
            .limit(20)
        )
        for req in result.scalars().all():
            my_requests.append({
                "id": req.id,
                "tmdb_id": req.tmdb_id,
                "media_type": req.media_type,
                "title": req.title,
                "year": req.year,
                "poster_url": req.poster_url or "",
                "status": req.status,
                "retry_count": req.retry_count or 0,
                "reject_reason": req.reject_reason,
                "created_at": req.created_at.isoformat() if req.created_at else None,
            })
    except Exception as e:
        logger.debug("[PROFILE] requests error: %s", e)
    return my_requests


async def get_watch_history_paginated(
    db: AsyncSession, user: User, profile: UserProfile,
    page: int = 1, page_size: int = 40,
) -> dict:
    """Everything watched, page after page of plays, on the cards of the profile."""
    user_filter = _playback_user_filter(user, profile)
    excl_filters = await get_exclusion_filters(db)
    plays = (await db.execute(
        last_plays(user_filter, excl_filters).offset((page - 1) * page_size).limit(page_size + 1)
    )).all()
    cards = await cards_of(db, user_filter, excl_filters, plays[:page_size])
    for card in cards:
        card["id"] = card["tmdb_id"]
        del card["progress"]
    return {"items": cards, "page": page, "has_more": len(plays) > page_size}


async def get_my_requests_paginated(
    db: AsyncSession, user: User, page: int = 1, page_size: int = 40,
) -> dict:
    """Paginated requests for the current user."""
    offset = (page - 1) * page_size

    result = await db.execute(
        select(MediaRequest)
        .where(MediaRequest.user_id == user.id)
        .order_by(desc(MediaRequest.created_at))
        .offset(offset)
        .limit(page_size + 1)
    )
    rows = result.scalars().all()
    has_more = len(rows) > page_size
    rows = rows[:page_size]

    items = [{
        "id": req.tmdb_id,
        "tmdb_id": req.tmdb_id,
        "title": req.title,
        "year": req.year,
        "media_type": req.media_type,
        "poster_url": req.poster_url or "",
        "poster": req.poster_url or "",
        "_request_status": req.status,
        "_retry_count": req.retry_count or 0,
        "_reject_reason": req.reject_reason,
        "created_at": req.created_at.isoformat() if req.created_at else None,
    } for req in rows]

    return {"items": items, "page": page, "has_more": has_more}
