"""Chat author lookup and message serialization."""
from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.portal.chat import ChatMessage
from models.portal.profile import UserProfile
from models.user import User
from services.portal._display_name import (
    public_display_name,
    resolve_display_name,
    staff_badge,
)


async def chat_authors(
    db: AsyncSession, user_ids: Iterable[int], lang: str = "fr"
) -> dict[int, tuple[str, str | None]]:
    """Resolve the portal-safe display name and staff badge of each user, in one query.

    The name is the user's chosen pseudo when one has been picked, otherwise
    the localized anonymous alias (the raw ``username`` must never reach a
    third-party portal viewer).
    """
    ids = set(user_ids)
    if not ids:
        return {}
    rows = (
        await db.execute(
            select(
                UserProfile.user_id,
                UserProfile.display_name,
                UserProfile.display_name_must_set,
                UserProfile.role,
                User.username,
            )
            .join(User, User.id == UserProfile.user_id)
            .where(UserProfile.user_id.in_(ids))
        )
    ).all()
    authors = {
        uid: (
            public_display_name(name, must_set, uid, lang, role=role, login=login),
            staff_badge(role),
        )
        for uid, name, must_set, role, login in rows
    }
    # Users without a profile row (rare — migration drift) get the generated pseudo.
    for uid in ids:
        authors.setdefault(uid, (resolve_display_name(None, uid, lang), None))
    return authors


def serialize_message(
    m: ChatMessage, user_name: str | None = None, badge: str | None = None
) -> dict:
    """Serialise a chat message for the API.

    Once a GDPR purge removes the original author, ``m.user_id`` is
    NULL (FK ``ON DELETE SET NULL``, migration 040). The frontend
    relies on the ``user_deleted`` flag to render an anonymous
    placeholder instead of the live username + avatar.
    """
    author_known = m.user_id is not None
    return {
        "id": m.id,
        "room_id": m.room_id,
        "user_id": m.user_id,
        "user_name": user_name if author_known else None,
        "badge": badge if author_known else None,
        "user_deleted": not author_known,
        "content": m.content,
        "deleted": bool(getattr(m, "deleted", False)),
        "created_at": m.created_at.isoformat() if m.created_at else None,
    }
