"""Titles marked as adult by hand: what a member reports, what an admin decides.

A report hides nothing: ``adult_filter`` only reads the titles an admin confirmed
(``adult_marks_cache``).
"""
import logging
from datetime import datetime, timezone

from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from constants.adult_marks import (
    ERR_MARK_ALREADY_REVIEWED,
    ERR_MARK_NOT_FOUND,
    ERR_TITLE_UNAVAILABLE,
    ERR_TOO_MANY_PENDING,
    MARK_CONFIRMED,
    MARK_PENDING,
    MARK_REJECTED,
    MAX_PENDING_PER_MEMBER,
    REPORT_ALREADY_REVIEWED,
    REPORT_CONFIRMED,
    REPORT_RECEIVED,
)
from models.portal.adult_mark import AdultMark
from services.portal.admin_users_audit import record_audit
from services.portal.admin_users_constants import (
    ACTION_ADULT_MARK_CONFIRMED,
    ACTION_ADULT_MARK_REJECTED,
)
from services.portal.adult_marks_cache import (
    forget_confirmed_marks,
    refresh_confirmed_marks,
)
from services.portal.image_urls import safe_image_url
from services.tmdb import get_media_detail

logger = logging.getLogger("mediakeeper.portal.adult_marks")

_REPORTER_LOCK_NS = 402

_ACTION_OF_STATUS = {
    MARK_CONFIRMED: ACTION_ADULT_MARK_CONFIRMED,
    MARK_REJECTED: ACTION_ADULT_MARK_REJECTED,
}


async def _find(
    db: AsyncSession, tmdb_id: int, media_type: str, *, lock: bool = False,
) -> AdultMark | None:
    """The title's row; ``lock`` it before changing it."""
    query = select(AdultMark).where(
        AdultMark.tmdb_id == tmdb_id, AdultMark.media_type == media_type,
    ).execution_options(populate_existing=True)
    if lock:
        query = query.with_for_update()
    return (await db.execute(query)).scalar_one_or_none()


async def _title_from_tmdb(db: AsyncSession, tmdb_id: int, media_type: str) -> dict | None:
    """What the admin will read in the queue. Asked of TMDB, never of the browser,
    or a member could dress up any title as another."""
    detail = await get_media_detail(media_type, tmdb_id, db)
    title = (detail.get("title") or "").strip()
    if not title:
        return None
    year = detail.get("year") or ""
    return {
        "title": title[:500],
        "year": int(year) if year.isdigit() else None,
        "poster_url": safe_image_url(detail.get("poster")),
    }


async def _insert_or_find(
    db: AsyncSession, tmdb_id: int, media_type: str, reporter_user_id: int, title: dict,
) -> AdultMark:
    """The new pending row, or the one a simultaneous report wrote first, locked."""
    mark = AdultMark(
        tmdb_id=tmdb_id, media_type=media_type, status=MARK_PENDING,
        reporter_user_id=reporter_user_id, **title,
    )
    try:
        async with db.begin_nested():
            db.add(mark)
            await db.flush()
        return mark
    except IntegrityError:
        existing = await _find(db, tmdb_id, media_type, lock=True)
        if existing is None:  # not a duplicate: the account is being erased
            raise
        return existing


async def _lock_reports_of(db: AsyncSession, user_id: int) -> None:
    """One report at a time per member, or two at once could both fit under the cap."""
    if db.get_bind().dialect.name != "postgresql":
        return
    await db.execute(
        text("SELECT pg_advisory_xact_lock(:classid, :objid)"),
        {"classid": _REPORTER_LOCK_NS, "objid": user_id},
    )


async def _pending_count(db: AsyncSession, user_id: int) -> int:
    return (await db.execute(
        select(func.count(AdultMark.id)).where(
            AdultMark.reporter_user_id == user_id, AdultMark.status == MARK_PENDING,
        )
    )).scalar_one()


async def has_pending_report(
    db: AsyncSession, user_id: int, tmdb_id: int, media_type: str,
) -> bool:
    """Their own report only: somebody else's is not theirs to know about."""
    return (await db.execute(
        select(AdultMark.id).where(
            AdultMark.tmdb_id == tmdb_id, AdultMark.media_type == media_type,
            AdultMark.reporter_user_id == user_id, AdultMark.status == MARK_PENDING,
        )
    )).first() is not None


async def _record_report(
    db: AsyncSession, user_id: int, tmdb_id: int, media_type: str, title: dict | None,
) -> dict:
    mark = await _find(db, tmdb_id, media_type)
    if mark and mark.status != MARK_PENDING:
        return {"status": REPORT_ALREADY_REVIEWED}
    if mark and mark.reporter_user_id == user_id:
        return {"status": REPORT_RECEIVED}
    # Checked before saying "received" for a title somebody else reported: at the
    # cap, a different answer would give that report away.
    if await _pending_count(db, user_id) >= MAX_PENDING_PER_MEMBER:
        return {"error": ERR_TOO_MANY_PENDING}
    mark = mark or await _insert_or_find(db, tmdb_id, media_type, user_id, title)
    received = mark.status == MARK_PENDING
    return {"status": REPORT_RECEIVED if received else REPORT_ALREADY_REVIEWED}


async def report_title(
    db: AsyncSession, *, user_id: int, tmdb_id: int, media_type: str,
) -> dict:
    """A member's report: the title joins the admin's queue, once."""
    title = None
    if await _find(db, tmdb_id, media_type) is None:
        # Before the lock: no row and no queue waits on a network call.
        title = await _title_from_tmdb(db, tmdb_id, media_type)
        if title is None:
            return {"error": ERR_TITLE_UNAVAILABLE}
    await _lock_reports_of(db, user_id)
    result = await _record_report(db, user_id, tmdb_id, media_type, title)
    await db.commit()
    return result


async def confirm_title(
    db: AsyncSession, *, admin_user_id: int, tmdb_id: int, media_type: str,
    ip: str | None = None, user_agent: str | None = None,
) -> dict:
    """An admin's own report is a decision: the title is hidden at once, whether it was
    waiting, rejected earlier or never reported."""
    mark = await _find(db, tmdb_id, media_type, lock=True)
    if mark is None:
        title = await _title_from_tmdb(db, tmdb_id, media_type)
        if title is None:
            return {"error": ERR_TITLE_UNAVAILABLE}
        mark = await _insert_or_find(db, tmdb_id, media_type, admin_user_id, title)
    if mark.status == MARK_CONFIRMED:
        await db.rollback()  # nothing to save: only releases the row
    else:
        await _decide(
            db, mark, MARK_CONFIRMED,
            admin_user_id=admin_user_id, ip=ip, user_agent=user_agent,
        )
    return {"status": REPORT_CONFIRMED}


async def decide_mark(
    db: AsyncSession, mark_id: int, *, status: str, expected: str,
    admin_user_id: int, ip: str | None = None, user_agent: str | None = None,
) -> str | None:
    """Change what was decided on a title, if it still is what the admin saw. Returns
    the error code: of two admins deciding at once, the second is told, not obeyed."""
    mark = (await db.execute(
        select(AdultMark).where(AdultMark.id == mark_id)
        .with_for_update().execution_options(populate_existing=True)
    )).scalar_one_or_none()
    error = None
    if mark is None:
        error = ERR_MARK_NOT_FOUND
    elif mark.status != expected or mark.status == status:
        error = ERR_MARK_ALREADY_REVIEWED
    if error:
        await db.rollback()
        return error
    await _decide(
        db, mark, status, admin_user_id=admin_user_id, ip=ip, user_agent=user_agent,
    )
    return None


async def _decide(
    db: AsyncSession, mark: AdultMark, status: str,
    *, admin_user_id: int, ip: str | None, user_agent: str | None,
) -> None:
    """Save the decision with its trace. ``mark`` must be locked by the caller."""
    previous = mark.status
    mark.status = status
    mark.reviewer_user_id = admin_user_id
    mark.reviewed_at = datetime.now(timezone.utc)
    await record_audit(
        db, admin_user_id=admin_user_id, target_user_id=None,
        action=_ACTION_OF_STATUS[status],
        payload={
            "tmdb_id": mark.tmdb_id, "media_type": mark.media_type,
            "title": mark.title, "from": previous,
        },
        ip=ip, user_agent=user_agent, commit=False,
    )
    try:
        await db.commit()
        await refresh_confirmed_marks(db)
    except BaseException:
        # Cut short, the decision may be saved all the same: the database will say.
        forget_confirmed_marks()
        raise
    logger.info(
        "[ADULT_MARKS] %s:%s %s -> %s by user_id=%s",
        mark.media_type, mark.tmdb_id, previous, status, admin_user_id,
    )
