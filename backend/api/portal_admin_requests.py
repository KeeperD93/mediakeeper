"""MediaKeeper admin endpoints for Portal session bypass & chat moderation.

Protected by the regular MediaKeeper ``mk_token`` cookie via
``get_current_user`` — admin-side tooling, not part of the Portal
user-facing API.

Exposed routes (mounted under ``/api/portal/admin/requests``):

- ``POST   /enter``             — grant current MK admin a Portal session
- ``GET    /chat/reports``      — list open chat moderation reports
- ``POST   /chat/reports/{id}/dismiss`` — mark report handled
- ``DELETE /chat/messages/{id}``— soft-delete a chat message
"""
import logging

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.auth import ADMIN_SCOPE, COOKIE_NAME, PORTAL_SCOPE
from constants.security import LOGIN_BLOCKED
from core.database import get_db
from core.proxy import get_client_ip
from models.user import User
from api.auth import get_current_user, grant_portal_admin_session, require_csrf
from services.auth_sessions import load_portal_session, read_session
from services.portal.report_notifications import tell_chat_reports_handled

router = APIRouter(prefix="/api/portal/admin/requests", tags=["portal-admin-requests"])
logger = logging.getLogger("mediakeeper.api.portal_admin_requests")


@router.post("/enter")
async def enter_as_admin(
    request: Request,
    response: Response,
    csrf_protected: None = Depends(require_csrf),
    current: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Super-admin bypass: grants the currently logged-in MediaKeeper
    user a Portal session without going through Emby authentication.

    - Creates a ``UserProfile`` on the fly if none exists (role=admin,
      account_active=True). This makes the MK admin a first-class
      Portal admin without having to import themselves from Emby.
    - Always issues the ``rq_token`` cookie with ``scope=portal``: same sign-in
      as the ``mk_token`` presented, and same end. Refused when the portal is
      not open to them: their name or address blocked there, their access ended.
    - The ``mk_token`` cookie is untouched, so the admin keeps access
      to the MediaKeeper backoffice in parallel.
    """
    session = read_session(request.cookies.get(COOKIE_NAME), ADMIN_SCOPE)
    if not await grant_portal_admin_session(request, response, current, db, session):
        # Never a 429: the page would take it for a server that is busy, and ask again.
        raise HTTPException(status_code=401, detail=LOGIN_BLOCKED)
    # One that opens nothing for them would send the page back and forth to the sign-in.
    await load_portal_session(db, {**session, "scope": PORTAL_SCOPE}, get_client_ip(request))
    logger.info("[PORTAL_ADMIN] Admin Portal session granted for user=%s", current.username)
    return {"ok": True}


@router.get("/chat/reports")
async def list_chat_reports(
    only_open: bool = True,
    _: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Return every chat report, newest first. ``only_open=true`` (the
    default) filters out reports that have already been dismissed
    or actioned, so the bell only surfaces what needs attention.
    """
    from models.portal.chat import ChatReport, ChatMessage
    from models.portal.profile import UserProfile

    stmt = (
        select(
            ChatReport,
            ChatMessage.content,
            ChatMessage.user_id.label("author_id"),
            ChatMessage.deleted.label("message_deleted"),
            UserProfile.display_name.label("author_name"),
        )
        .join(ChatMessage, ChatMessage.id == ChatReport.message_id)
        .outerjoin(UserProfile, UserProfile.user_id == ChatMessage.user_id)
        .order_by(ChatReport.created_at.desc())
    )
    if only_open:
        stmt = stmt.where(ChatReport.handled.is_(False))

    rows = (await db.execute(stmt)).all()
    items = []
    for r, content, author_id, msg_deleted, author_name in rows:
        items.append({
            "id": r.id,
            "message_id": r.message_id,
            "reporter_id": r.reporter_id,
            "reason": r.reason,
            "handled": r.handled,
            "created_at": r.created_at.isoformat() if r.created_at else None,
            "message_content": content,
            "message_author_id": author_id,
            "message_author_name": author_name,
            "message_deleted": bool(msg_deleted),
        })
    return {"items": items, "count": len(items)}


@router.post("/chat/reports/{report_id}/dismiss")
async def dismiss_chat_report(
    report_id: int,
    csrf_protected: None = Depends(require_csrf),
    current: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Mark a report as handled without touching the underlying message."""
    from models.portal.chat import ChatReport
    # Locked: of two clicks at once, the second finds it handled and tells nobody.
    report = (
        await db.execute(select(ChatReport).where(ChatReport.id == report_id).with_for_update())
    ).scalar_one_or_none()
    if not report:
        raise HTTPException(status_code=404, detail="report_not_found")
    if not report.handled:
        report.handled = True
        await tell_chat_reports_handled(db, [report.reporter_id], handled_by=current.id)
    await db.commit()
    return {"ok": True}


@router.delete("/chat/messages/{message_id}")
async def admin_delete_chat_message(
    message_id: int,
    csrf_protected: None = Depends(require_csrf),
    current: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Soft-delete a chat message (admin override, no time limit) and
    mark every report pointing at it as handled in one pass.
    """
    from models.portal.chat import ChatMessage, ChatReport
    msg = (
        await db.execute(select(ChatMessage).where(ChatMessage.id == message_id))
    ).scalar_one_or_none()
    if not msg:
        raise HTTPException(status_code=404, detail="message_not_found")
    msg.deleted = True
    db.add(msg)
    # Auto-dismiss any pending reports on that message.
    reporter_ids = (await db.scalars(
        ChatReport.__table__.update()
        .where(ChatReport.message_id == message_id, ChatReport.handled.is_(False))
        .values(handled=True)
        .returning(ChatReport.__table__.c.reporter_id)
    )).all()
    await tell_chat_reports_handled(db, reporter_ids, handled_by=current.id)
    await db.commit()
    return {"ok": True}
