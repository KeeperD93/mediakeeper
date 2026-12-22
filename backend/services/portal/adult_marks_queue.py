"""What the admin reads of the titles marked as adult: the queue and its bell line."""
from collections import defaultdict

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.adult_marks import MARK_PENDING
from constants.requests import OPEN_REQUEST_STATUSES
from models.portal.adult_mark import AdultMark, AdultMarkReport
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


async def _reporters(db: AsyncSession, mark_ids: list[int]) -> dict[int, list[int]]:
    """Who reported each title, the first one first."""
    rows = await db.execute(
        select(AdultMarkReport.mark_id, AdultMarkReport.user_id)
        .where(AdultMarkReport.mark_id.in_(mark_ids)).order_by(AdultMarkReport.id)
    )
    reporters = defaultdict(list)
    for row in rows:
        reporters[row.mark_id].append(row.user_id)
    return reporters


async def _requested(db: AsyncSession, tmdb_ids: set[int]) -> set[tuple[int, str]]:
    rows = await db.execute(
        select(MediaRequest.tmdb_id, MediaRequest.media_type).where(
            MediaRequest.tmdb_id.in_(tmdb_ids),
            MediaRequest.status.in_(OPEN_REQUEST_STATUSES),
        )
    )
    return {(row.tmdb_id, row.media_type) for row in rows}


async def list_marks(db: AsyncSession, status: str) -> list[dict]:
    """The titles in this state, latest first. Names are read here, never stored: once
    everybody who reported a title has left, ``reporters`` is empty."""
    marks = (await db.execute(
        select(AdultMark).where(AdultMark.status == status)
        .order_by(func.coalesce(AdultMark.reviewed_at, AdultMark.created_at).desc(), AdultMark.id.desc())
    )).scalars().all()
    reporters = await _reporters(db, [m.id for m in marks])
    names = await _names(db, {
        *(uid for user_ids in reporters.values() for uid in user_ids),
        *(m.reviewer_user_id for m in marks if m.reviewer_user_id),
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
            # An account may be erased between the two reads: it has no name left.
            "reporters": [names[uid] for uid in reporters[m.id] if uid in names],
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
