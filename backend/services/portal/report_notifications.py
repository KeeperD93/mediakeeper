"""Telling a member that what they reported was looked at.

Three kinds of report go to the administration, and none leaves its author a page to
follow it on: a bug or a suggestion, a message of the chat, a title marked as adult.
Each is told on the transaction that handles the report, so a report is handled once
and told once. Nothing says who else reported the same thing, nor that anybody did.
"""
from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.notifications import NOTIF_REPORT_HANDLED
from models.portal.adult_mark import AdultMark, AdultMarkReport
from services.portal import notifications as notifs
from services.portal.notification_audience import still_open


async def _tell(
    db: AsyncSession, reporter_ids: Iterable[int | None], *,
    title: str | None = None, handled_by: int | None = None,
) -> None:
    """An author may be gone since; the one who handles a report knows already."""
    reporters = {user_id for user_id in reporter_ids if user_id not in (None, handled_by)}
    if reporters:
        await notifs.create_many(
            db, await still_open(db, reporters), NOTIF_REPORT_HANDLED,
            {"title": title} if title else None,
        )


async def tell_feedback_handled(db: AsyncSession, reporter_id: int | None, title: str) -> None:
    """Approved or turned down, their report was read."""
    async with notifs.best_effort(db, "a handled report"):
        await _tell(db, [reporter_id], title=title)


async def tell_chat_reports_handled(
    db: AsyncSession, reporter_ids: Iterable[int | None], *, handled_by: int,
) -> None:
    """The message they pointed at was dealt with, whatever was decided about it."""
    async with notifs.best_effort(db, "a handled report"):
        await _tell(db, reporter_ids, handled_by=handled_by)


async def tell_adult_report_handled(
    db: AsyncSession, mark: AdultMark, *, handled_by: int,
) -> None:
    """The title they reported as adult was reviewed, whatever was decided about it."""
    async with notifs.best_effort(db, "a handled report"):
        reporter_ids = await db.scalars(
            select(AdultMarkReport.user_id).where(AdultMarkReport.mark_id == mark.id)
        )
        await _tell(db, reporter_ids, title=mark.title, handled_by=handled_by)
