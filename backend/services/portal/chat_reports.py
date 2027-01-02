"""Messages of the chat reported to the administration, and their deletion by an administrator."""
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from constants.notifications import NOTIF_CHAT_MESSAGE_REPORTED
from models.portal.chat import ChatMessage, ChatReport
from models.portal.profile import UserProfile
from services.portal import notifications as notifs
from services.portal._reader_names import readers_by_name
from services.portal.admin_users_constants import ROLE_ADMIN, ROLE_MODERATOR
from services.portal.report_notifications import tell_chat_reports_handled


async def report_message(
    db: AsyncSession, message_id: int, reporter_id: int, reason: str | None = None
) -> dict:
    """
    Flag a chat message for moderator attention.

    - Silently idempotent: if the same user already reported this
      message, we don't create a second row (avoid spam).
    - Fires a notification to MediaKeeper admins through the shared
      notifications table (the bell on the dashboard).
    """
    msg = await db.get(ChatMessage, message_id)
    if not msg:
        return {"error": "not_found"}

    existing = (
        await db.execute(
            select(ChatReport).where(
                ChatReport.message_id == message_id,
                ChatReport.reporter_id == reporter_id,
                ChatReport.handled.is_(False),
            )
        )
    ).scalar_one_or_none()
    if existing:
        return {"success": True, "already_reported": True}

    report = ChatReport(
        message_id=message_id,
        reporter_id=reporter_id,
        reason=reason,
    )
    try:
        async with db.begin_nested():
            db.add(report)
    except IntegrityError:  # a second click, at the same moment
        return {"success": True, "already_reported": True}

    # Push a Portal-bell notification to every admin and moderator so
    # the report shows up next to event/request notifs without forcing
    # them to open the MediaKeeper admin dashboard. The MK admin bell
    # still polls ``/chat/reports`` for a global moderation queue —
    # this addition mirrors the alert into the Portal bell only.
    mod_ids_q = await db.execute(
        select(UserProfile.user_id).where(
            UserProfile.role.in_((ROLE_ADMIN, ROLE_MODERATOR)),
            UserProfile.account_active.is_(True),
        )
    )
    # Nor whoever wrote it: who reported them is not theirs to know.
    mod_ids = [uid for (uid,) in mod_ids_q.all() if uid not in (reporter_id, msg.user_id)]
    # The name in storage may still be the reporter's sign-in name: never that one.
    for reporter_name, readers in (await readers_by_name(db, reporter_id, mod_ids)).items():
        await notifs.create_many(
            db,
            readers,
            NOTIF_CHAT_MESSAGE_REPORTED,
            payload={
                "report_id": report.id,
                "message_id": message_id,
                "reporter_name": reporter_name,
                "excerpt": (msg.content or "")[:120],
            },
        )

    await db.commit()
    return {"success": True, "report_id": report.id}


async def delete_as_admin(db: AsyncSession, message: ChatMessage, admin_id: int) -> None:
    """Hide ``message`` for good, from the chat or from the queue of reports: those pointing at it are
    handled, and their authors told once."""
    message.deleted = True
    reporter_ids = (await db.scalars(
        update(ChatReport)
        .where(ChatReport.message_id == message.id, ChatReport.handled.is_(False))
        .values(handled=True)
        .returning(ChatReport.reporter_id)
        .execution_options(synchronize_session=False)
    )).all()
    await tell_chat_reports_handled(db, reporter_ids, handled_by=admin_id)
    await db.commit()
