"""Social activity feed."""
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import not_, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.portal.achievement import UserAchievement
from models.portal.profile import UserProfile
from models.portal.request import MediaRequest
from models.portal.social import UserRating
from services.portal._display_name import resolve_display_name
from services.portal._leaderboard_helpers import LEFT_OUT_OF_RANKING

logger = logging.getLogger("mediakeeper.portal.activity")


async def get_activity_feed(
    db: AsyncSession, limit: int = 30, *, lang: str = "fr", with_requests: bool = True,
) -> list[dict]:
    """Build a mixed activity feed from recent events. Never raises.

    Any member can read it: whom the ranking never shows, a private profile first, is not in it either."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=7)
    shown = select(UserProfile.user_id).where(not_(LEFT_OUT_OF_RANKING))
    feed = []

    if with_requests:
        try:
            req_result = await db.execute(
                select(MediaRequest)
                .where(MediaRequest.created_at >= cutoff, MediaRequest.archived_at.is_(None), MediaRequest.user_id.in_(shown))
                .order_by(MediaRequest.id.desc())
                .limit(10)
            )
            for r in req_result.scalars().all():
                profile = await _get_display_name(db, r.user_id, lang)
                feed.append({
                    "type": "request",
                    "subtype": r.status,
                    "user_id": r.user_id,
                    "display_name": profile,
                    "title": r.title,
                    "media_type": r.media_type,
                    "tmdb_id": r.tmdb_id,
                    "created_at": r.created_at.isoformat() if r.created_at else "",
                })
        except Exception as e:
            logger.warning("[ACTIVITY] requests query failed: %s", e)

    try:
        ach_result = await db.execute(
            select(UserAchievement)
            .where(
                UserAchievement.unlocked == True,  # noqa: E712
                UserAchievement.unlocked_at >= cutoff,
                UserAchievement.user_id.in_(shown),
            )
            .order_by(UserAchievement.unlocked_at.desc())
            .limit(10)
        )
        for ua in ach_result.scalars().all():
            profile = await _get_display_name(db, ua.user_id, lang)
            feed.append({
                "type": "achievement",
                "user_id": ua.user_id,
                "display_name": profile,
                "achievement_id": ua.achievement_id,
                "created_at": ua.unlocked_at.isoformat() if ua.unlocked_at else "",
            })
    except Exception as e:
        logger.warning("[ACTIVITY] achievements query failed: %s", e)

    try:
        rating_result = await db.execute(
            select(UserRating)
            .where(UserRating.created_at >= cutoff, UserRating.user_id.in_(shown))
            .order_by(UserRating.id.desc())
            .limit(10)
        )
        for r in rating_result.scalars().all():
            profile = await _get_display_name(db, r.user_id, lang)
            feed.append({
                "type": "rating",
                "user_id": r.user_id,
                "display_name": profile,
                "tmdb_id": r.tmdb_id,
                "media_type": r.media_type,
                "rating": r.rating,
                "created_at": r.created_at.isoformat() if r.created_at else "",
            })
    except Exception as e:
        logger.warning("[ACTIVITY] ratings query failed: %s", e)

    feed.sort(key=lambda x: x.get("created_at") or "", reverse=True)
    return feed[:limit]


async def _get_display_name(
    db: AsyncSession, user_id: int, lang: str = "fr"
) -> str:
    # No cache: the three feed queries cap at ~10 rows each, so a
    # process-global cache would buy nothing while serving a stale name
    # after a user edits their pseudo (and leaking state across tests).
    row = (await db.execute(
        select(UserProfile.display_name, UserProfile.display_name_must_set)
        .where(UserProfile.user_id == user_id)
    )).first()
    if row is None:
        return resolve_display_name(None, user_id, lang)
    display_name, must_set = row
    effective = None if must_set else display_name
    return resolve_display_name(effective, user_id, lang)
