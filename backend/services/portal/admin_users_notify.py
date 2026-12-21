"""Targeted admin → user notification.

Goes through the portal's bell service so it follows the same road as every
other notification: the reader's choices are honoured, and the row can reach
their devices the day this type is wired for sending. The type stays
``admin_message`` so the front knows how to render the toast header
(admin-flagged, no avatar of a sender, etc.).
"""
from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from constants.notifications import NOTIF_ADMIN_MESSAGE
from services.portal import notifications as notifs

from .admin_users_audit import record_audit
from .admin_users_constants import ACTION_USER_NOTIFICATION_SENT


async def send_admin_notification(
    db: AsyncSession,
    *,
    target_user_id: int,
    title: str,
    body: str,
    admin_user_id: int | None,
    ip: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    title = (title or "").strip()[:120]
    body = (body or "").strip()[:1000]
    if not title or not body:
        return {"error": "empty"}

    # ``None`` when the member turned messages from the administration off:
    # the action still happened and is still recorded, it just reached nobody.
    written = await notifs.create(
        db,
        target_user_id,
        NOTIF_ADMIN_MESSAGE,
        {"title": title, "body": body, "from_admin": True},
    )
    await record_audit(
        db,
        admin_user_id=admin_user_id,
        target_user_id=target_user_id,
        action=ACTION_USER_NOTIFICATION_SENT,
        payload={"title": title, "len": len(body)},
        ip=ip,
        user_agent=user_agent,
        commit=False,
    )
    await db.commit()
    return {"ok": True, "delivered": written is not None}
