"""Telling a member that what they reported was looked at.

Two kinds of report go to the administration, and neither leaves its author a
page to follow it on: a bug or a suggestion, and a message of the chat. Both are
told on the transaction that handles the report, so a report is handled once
and told once.
"""
from collections.abc import Iterable

from sqlalchemy.ext.asyncio import AsyncSession

from constants.notifications import NOTIF_REPORT_HANDLED
from services.portal import notifications as notifs
from services.portal.notification_audience import still_open


async def tell_feedback_handled(db: AsyncSession, reporter_id: int | None, title: str) -> None:
    """Approved or turned down, their report was read. The author may be gone since."""
    if reporter_id is None:
        return
    async with notifs.best_effort(db, "a handled report"):
        readers = await still_open(db, [reporter_id])
        await notifs.create_many(db, readers, NOTIF_REPORT_HANDLED, {"title": title})


async def tell_chat_reports_handled(
    db: AsyncSession, reporter_ids: Iterable[int | None], *, handled_by: int,
) -> None:
    """The message they pointed at was dealt with, whatever was decided about it."""
    reporters = {user_id for user_id in reporter_ids if user_id not in (None, handled_by)}
    async with notifs.best_effort(db, "a handled report"):
        await notifs.create_many(db, await still_open(db, reporters), NOTIF_REPORT_HANDLED)
