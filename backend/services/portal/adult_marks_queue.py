"""What the admin reads of the titles marked as adult: the queue and its bell line."""
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.adult_marks import MARK_PENDING
from constants.requests import OPEN_REQUEST_STATUSES
from models.portal.adult_mark import AdultMark
from models.portal.profile import UserProfile
from models.portal.request import MediaRequest
from models.user import User


async def _names(db: AsyncSession, user_ids: set[int]) -> dict[int, str]:
    rows = await db.execute(
        select(User.id, User.username, UserProfile.display_name)
        .outerjoin(UserProfile, UserProfile.user_id == User.id)
        .where(User.id.in_(user_ids))
    )
    return {row.id: row.display_name or row.username for row in rows}


async def _requested(db: AsyncSession, tmdb_ids: set[int]) -> set[tuple[int, str]]:
    rows = await db.execute(
        select(MediaRequest.tmdb_id, MediaRequest.media_type).where(
            MediaRequest.tmdb_id.in_(tmdb_ids),
            MediaRequest.status.in_(OPEN_REQUEST_STATUSES),
        )
    )
    return {(row.tmdb_id, row.media_type) for row in rows}


async def list_marks(db: AsyncSession, status: str) -> list[dict]:
    """The titles in this state, latest first. Names are read here, never stored: a
    reporter who left has none (``reporter`` is null)."""
    marks = (await db.execute(
        select(AdultMark).where(AdultMark.status == status)
        .order_by(func.coalesce(AdultMark.reviewed_at, AdultMark.created_at).desc(), AdultMark.id.desc())
    )).scalars().all()
    names = await _names(db, {
        uid for m in marks for uid in (m.reporter_user_id, m.reviewer_user_id) if uid
    })
    requested = await _requested(db, {m.tmdb_id for m in marks})
    return [
        {
            "id": m.id,
            "tmdb_id": m.tmdb_id,
            "media_type": m.media_type,
            "title": m.title,
            "year": m.year,
            "poster_url": m.poster_url,
            "status": m.status,
            "reporter": names.get(m.reporter_user_id),
            "reviewer": names.get(m.reviewer_user_id),
            "created_at": m.created_at.isoformat(),
            "reviewed_at": m.reviewed_at.isoformat() if m.reviewed_at else None,
            # A decision leaves a request already made alone: the admin should know.
            "requested": (m.tmdb_id, m.media_type) in requested,
        }
        for m in marks
    ]


async def pending_summary(db: AsyncSession) -> dict:
    """``latest_id`` tells the bell a line already read from one with a newer title."""
    count, latest_id, latest_at = (await db.execute(
        select(func.count(AdultMark.id), func.max(AdultMark.id), func.max(AdultMark.created_at))
        .where(AdultMark.status == MARK_PENDING)
    )).one()
    return {
        "count": count,
        "latest_id": latest_id,
        "latest_at": latest_at.isoformat() if latest_at else None,
    }
