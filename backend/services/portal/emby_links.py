"""Which accounts may be linked to a media-server user.

Whoever signs in as that user opens the linked account, so every path that writes the
link asks here first.
"""
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from models.portal.profile import UserProfile
from services.portal.admin_users_constants import (
    ERR_LINK_ERASED_IDENTITY,
    ERR_LINK_LOCAL_ACCOUNT,
    SOURCE_LOCAL,
)
from services.portal.gdpr_erased import is_erased

_LINKS_LOCK_NS = 403


async def lock_emby_links(db: AsyncSession) -> None:
    """Administrators change links one at a time, until the commit: two at once would each
    find the same Emby user free, and two members would share it."""
    if db.get_bind().dialect.name != "postgresql":
        return
    await db.execute(
        text("SELECT pg_advisory_xact_lock(:classid, :objid)"), {"classid": _LINKS_LOCK_NS, "objid": 0},
    )


def link_refusal(
    profile: UserProfile, erased: frozenset[str], emby_user_id: str, emby_username: str,
) -> str | None:
    """Why ``profile`` may never be linked to this media-server user, ``None`` if it may.

    A local account serves administration only and keeps its own password. Someone erased
    at their request (``load_erased_identities``) gets no account back, another member's
    least of all.
    """
    if profile.source == SOURCE_LOCAL:
        return ERR_LINK_LOCAL_ACCOUNT
    if is_erased(erased, emby_user_id, emby_username):
        return ERR_LINK_ERASED_IDENTITY
    return None
