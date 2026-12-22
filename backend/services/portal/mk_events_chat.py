"""Room chat — lightweight messaging persistent for 24h post-event."""
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.portal.event import (
    InvitationStatus,
    MKEvent,
    MKEventInvitation,
    MKEventMessage,
)
from models.portal.profile import UserProfile
from models.user import User
from services.portal import strip_tags_and_trim
from services.portal._display_name import public_display_name, staff_badge


def _serialize(
    m: MKEventMessage, display_name: str | None, must_set: bool | None, role: str | None,
    lang: str,
) -> dict:
    """A message as every reader sees it, its author included.

    ``user_id`` is nullable since migration 041 (``ON DELETE SET NULL``): the
    ``user_deleted`` flag lets the page write "Deleted user", mirroring
    ``chat_presenters.serialize_message``. An account that has not picked a portal
    pseudo goes by the generated one, staff included: its profile carries the flag.
    """
    author_known = m.user_id is not None
    return {
        "id": m.id,
        "user_id": m.user_id,
        "username": (
            public_display_name(display_name, must_set, m.user_id, lang) if author_known else None
        ),
        "badge": staff_badge(role),
        "user_deleted": not author_known,
        "content": m.content,
        "sent_at": m.sent_at.isoformat() if m.sent_at else None,
    }


async def list_messages(
    db: AsyncSession,
    event_id: int,
    user_id: int | None = None,
    limit: int = 200,
    *,
    lang: str = "fr",
) -> dict:
    """The last ``limit`` messages of the room, the oldest first."""
    if user_id is not None:
        event = (await db.execute(
            select(MKEvent).where(MKEvent.id == event_id)
        )).scalar_one_or_none()
        if not event:
            return {"error": "not_found"}

        inv = (await db.execute(
            select(MKEventInvitation).where(
                MKEventInvitation.event_id == event_id,
                MKEventInvitation.user_id == user_id,
                MKEventInvitation.status == InvitationStatus.ACCEPTED.value,
            )
        )).scalar_one_or_none()
        if not inv:
            return {"error": "not_member"}

    rows = (await db.execute(
        select(
            MKEventMessage,
            UserProfile.display_name,
            UserProfile.display_name_must_set,
            UserProfile.role,
        )
        .join(User, User.id == MKEventMessage.user_id, isouter=True)
        .join(UserProfile, UserProfile.user_id == User.id, isouter=True)
        .where(MKEventMessage.event_id == event_id)
        .order_by(MKEventMessage.sent_at.desc(), MKEventMessage.id.desc())
        .limit(limit)
    )).all()
    return {"items": [_serialize(*row, lang) for row in reversed(rows)]}


async def post_message(
    db: AsyncSession,
    event_id: int,
    user_id: int,
    content: str,
    *,
    lang: str = "fr",
) -> dict:
    """Post as an accepted member. Returns the message as the list serves it, so its
    author reads the same name and badge at once as at the next refresh."""
    inv = (await db.execute(
        select(MKEventInvitation).where(
            MKEventInvitation.event_id == event_id,
            MKEventInvitation.user_id == user_id,
            MKEventInvitation.status == InvitationStatus.ACCEPTED.value,
        )
    )).scalar_one_or_none()
    if not inv:
        return {"error": "not_member"}

    msg = MKEventMessage(
        event_id=event_id,
        user_id=user_id,
        content=strip_tags_and_trim(content, 2000),
    )
    db.add(msg)
    await db.commit()
    await db.refresh(msg)
    author = (await db.execute(
        select(UserProfile.display_name, UserProfile.display_name_must_set, UserProfile.role)
        .where(UserProfile.user_id == user_id)
    )).first()
    return _serialize(msg, *(author or (None, True, None)), lang)
