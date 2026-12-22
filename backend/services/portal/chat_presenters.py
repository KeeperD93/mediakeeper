"""Chat author lookup and message serialization."""
from collections.abc import Iterable
from typing import NamedTuple

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.portal.chat import ChatMessage
from models.portal.profile import UserProfile
from services.portal._display_name import (
    names_by_language,
    public_display_name,
    staff_badge,
)


class ChatAuthor(NamedTuple):
    """Who wrote a message, as ``serialize_message`` takes it."""

    user_name: str | None = None
    badge: str | None = None
    user_names: dict[str, str] | None = None


async def chat_authors(
    db: AsyncSession, user_ids: Iterable[int], lang: str = "fr"
) -> dict[int, ChatAuthor]:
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
            )
            .where(UserProfile.user_id.in_(ids))
        )
    ).all()
    # Users without a profile row (rare — migration drift) get the generated pseudo.
    profiles = {uid: (None, True, None) for uid in ids}
    profiles.update({uid: (name, must_set, role) for uid, name, must_set, role in rows})
    return {
        uid: ChatAuthor(
            public_display_name(name, must_set, uid, lang),
            staff_badge(role),
            names_by_language(name, must_set, uid),
        )
        for uid, (name, must_set, role) in profiles.items()
    }


def serialize_message(
    m: ChatMessage,
    user_name: str | None = None,
    badge: str | None = None,
    user_names: dict[str, str] | None = None,
) -> dict:
    """Serialise a chat message for the API.

    One broadcast reaches readers of several languages: ``user_names`` gives a generated
    pseudo in each, and the page picks its reader's. ``user_name`` alone is what a page
    loaded before that field existed still reads.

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
        "user_names": user_names if author_known else None,
        "badge": badge if author_known else None,
        "user_deleted": not author_known,
        "content": m.content,
        "deleted": bool(getattr(m, "deleted", False)),
        "created_at": m.created_at.isoformat() if m.created_at else None,
    }
