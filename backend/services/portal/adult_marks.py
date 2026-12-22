"""Titles marked as adult by hand: what a member reports, what an admin decides.

A report hides nothing: ``adult_filter`` only reads the titles an admin confirmed
(``adult_marks_cache``).
"""
import logging
from datetime import datetime, timezone

from sqlalchemy import Select, func, select, text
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
from core.database import release_connection
from models.portal.adult_mark import AdultMark, AdultMarkReport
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
from services.portal.report_notifications import tell_adult_report_handled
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
    or a member could dress up any title as another. Nothing may be locked yet."""
    await release_connection(db)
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
    db: AsyncSession, tmdb_id: int, media_type: str, title: dict,
) -> AdultMark:
    """The title's new pending row, or the one already there, locked."""
    mark = AdultMark(tmdb_id=tmdb_id, media_type=media_type, status=MARK_PENDING, **title)
    try:
        async with db.begin_nested():
            db.add(mark)
            await db.flush()
        return mark
    except IntegrityError:
        return await _find(db, tmdb_id, media_type, lock=True)


async def _sign(db: AsyncSession, mark: AdultMark, user_id: int) -> None:
    """Add this member to those who reported the title, once. ``mark`` is locked, or not
    visible to anybody else yet: nobody signs it meanwhile."""
    signed = select(AdultMarkReport.id).where(
        AdultMarkReport.mark_id == mark.id, AdultMarkReport.user_id == user_id,
    )
    if (await db.execute(signed)).first() is None:
        db.add(AdultMarkReport(mark_id=mark.id, user_id=user_id))
        await db.flush()


async def _lock_reports_of(db: AsyncSession, user_id: int) -> None:
    """One report at a time per member, or two at once could both fit under the cap."""
    if db.get_bind().dialect.name != "postgresql":
        return
    await db.execute(
        text("SELECT pg_advisory_xact_lock(:classid, :objid)"),
        {"classid": _REPORTER_LOCK_NS, "objid": user_id},
    )


def _waiting_reports_of(user_id: int) -> Select:
    """Their own reports only: somebody else's is not theirs to know about."""
    return (
        select(AdultMarkReport.id)
        .join(AdultMark, AdultMark.id == AdultMarkReport.mark_id)
        .where(AdultMarkReport.user_id == user_id, AdultMark.status == MARK_PENDING)
    )


async def has_pending_report(
    db: AsyncSession, user_id: int, tmdb_id: int, media_type: str,
) -> bool:
    return (await db.execute(
        _waiting_reports_of(user_id)
        .where(AdultMark.tmdb_id == tmdb_id, AdultMark.media_type == media_type)
    )).first() is not None


async def _pending_count(db: AsyncSession, user_id: int) -> int:
    waiting = _waiting_reports_of(user_id).subquery()
    return (await db.execute(select(func.count()).select_from(waiting))).scalar_one()


async def _record_report(
    db: AsyncSession, user_id: int, tmdb_id: int, media_type: str, title: dict,
) -> dict:
    if await has_pending_report(db, user_id, tmdb_id, media_type):
        return {"status": REPORT_RECEIVED}  # a double click, its twin came first
    if await _pending_count(db, user_id) >= MAX_PENDING_PER_MEMBER:
        return {"error": ERR_TOO_MANY_PENDING}
    mark = await _insert_or_find(db, tmdb_id, media_type, title)
    if mark.status != MARK_PENDING:
        return {"status": REPORT_ALREADY_REVIEWED}
    await _sign(db, mark, user_id)
    return {"status": REPORT_RECEIVED}


async def report_title(
    db: AsyncSession, *, user_id: int, tmdb_id: int, media_type: str,
) -> dict:
    """A member's report: the title joins the admin's queue, once.

    A title nobody reported and one waiting since somebody else's report go through the
    same steps, the call to TMDB included: neither the answer, nor the time it takes,
    nor a failure tells them apart.
    """
    mark = await _find(db, tmdb_id, media_type)
    if mark and mark.status != MARK_PENDING:
        return {"status": REPORT_ALREADY_REVIEWED}
    if await has_pending_report(db, user_id, tmdb_id, media_type):
        return {"status": REPORT_RECEIVED}
    title = await _title_from_tmdb(db, tmdb_id, media_type)
    if title is None:
        return {"error": ERR_TITLE_UNAVAILABLE}
    await _lock_reports_of(db, user_id)
    result = await _record_report(db, user_id, tmdb_id, media_type, title)
    await db.commit()
    return result


async def confirm_title(
    db: AsyncSession, *, admin_user_id: int, tmdb_id: int, media_type: str,
    may_overrule: bool, ip: str | None = None, user_agent: str | None = None,
) -> dict:
    """An admin's own report is a decision: the title is hidden at once, waiting or never
    reported. One already rejected takes ``may_overrule``, for an admin who reaches the
    review screen: the others could not see that decision, nor undo theirs."""
    mark = await _find(db, tmdb_id, media_type, lock=True)
    if mark is None:
        title = await _title_from_tmdb(db, tmdb_id, media_type)
        if title is None:
            return {"error": ERR_TITLE_UNAVAILABLE}
        mark = await _insert_or_find(db, tmdb_id, media_type, title)
    # Nothing to save in these two cases: the rollback only releases the row.
    if mark.status == MARK_REJECTED and not may_overrule:
        await db.rollback()
        return {"status": REPORT_ALREADY_REVIEWED}
    if mark.status == MARK_CONFIRMED:
        await db.rollback()
    else:
        await _sign(db, mark, admin_user_id)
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
    # Once per report: a decision changed later is not a second answer to it.
    if previous == MARK_PENDING:
        await tell_adult_report_handled(db, mark, handled_by=admin_user_id)
    try:
        await db.commit()
    finally:
        # Saved, or cut short and maybe saved all the same: the memory is out of date.
        forget_confirmed_marks()
    try:
        await refresh_confirmed_marks(db)
    except Exception:
        logger.exception("[ADULT_MARKS] Decision saved, titles left for the next reader")
    logger.info(
        "[ADULT_MARKS] %s:%s %s -> %s by user_id=%s",
        mark.media_type, mark.tmdb_id, previous, status, admin_user_id,
    )
