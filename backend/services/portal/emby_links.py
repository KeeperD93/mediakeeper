"""Which accounts may be linked to a media-server user, and what holds a link while it is used.

Whoever signs in as that user opens the linked account, so every path that writes the link
asks here first.
"""
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.db_locks import LOCK_EMBY_LINKS
from core.database import lock_until_commit
from models.portal.audit import AdminAuditLog
from models.portal.profile import UserProfile
from models.user import User
from services.portal.account_state import (
    administers,
    has_its_own_password,
    opens_by_link,
)
from services.portal.admin_users_audit import record_audit
from services.portal.admin_users_constants import (
    ACTION_USER_EMBY_LINK_CHANGED,
    ERR_LINK_DELETED_ACCOUNT,
    ERR_LINK_ERASED_IDENTITY,
    ERR_LINK_LOCAL_ACCOUNT,
    SOURCE_EMBY,
)
from services.portal.gdpr_erased import is_erased


async def lock_emby_links(db: AsyncSession) -> None:
    """Links change one at a time, until the commit: two at once would each find the same Emby
    user free, and two members would share it. Every sign-in waits for it: nothing slow, a
    password to hash or a call to Emby, is done while it is held."""
    await lock_until_commit(db, LOCK_EMBY_LINKS)


def link_refusal(
    profile: UserProfile, user: User, erased: frozenset[str], emby_user_id: str, emby_username: str,
) -> str | None:
    """Why this account may never be linked to this media-server user, ``None`` if it may.
    Someone erased at their request (``load_erased_identities``) gets no account back, another
    member's least of all."""
    if has_its_own_password(profile, user.username):
        return ERR_LINK_LOCAL_ACCOUNT
    if profile.deleted_at:
        return ERR_LINK_DELETED_ACCOUNT
    if is_erased(erased, emby_user_id, emby_username):
        return ERR_LINK_ERASED_IDENTITY
    return None


async def links_seen_changing(db: AsyncSession, user_id: int | None = None) -> set[int]:
    """The accounts, or this one alone, whose link the audit trail has seen change."""
    trail = select(AdminAuditLog.target_user_id).where(AdminAuditLog.action == ACTION_USER_EMBY_LINK_CHANGED)
    if user_id is not None:
        trail = trail.where(AdminAuditLog.target_user_id == user_id)
    return set(await db.scalars(trail.distinct()))


def name_is_enough(
    profile: UserProfile, user: User, seen_changing: set[int], erased: frozenset[str],
    emby_user_id: str, emby_username: str,
) -> bool:
    """Whether the media-server user who bears its name may be given this account, nobody
    asked. The first sign-in and the first play have always written the link: an account that
    never had one has never been anybody's. One that lost it (``links_seen_changing``) has."""
    return (
        not profile.emby_user_id
        and user.id not in seen_changing
        and not administers(profile, user.username)
        and not is_erased(erased, emby_user_id, emby_username)
    )


async def hold_link(
    db: AsyncSession, profile: UserProfile, user: User, emby_user_id: str, emby_username: str,
) -> bool:
    """Whether this account is still this media-server user's, which nobody can change before
    the caller commits. An empty link ``name_is_enough`` allowed is written, unless this
    account or this media-server user got another one meanwhile."""
    was_empty = not profile.emby_user_id
    await lock_emby_links(db)
    now = select(UserProfile).where(UserProfile.id == profile.id).execution_options(populate_existing=True)
    if await db.scalar(now) is None:  # erased meanwhile
        return False
    if profile.emby_user_id or not was_empty:
        return profile.emby_user_id == emby_user_id
    others = await db.execute(
        select(UserProfile, User.username)
        .join(User, User.id == UserProfile.user_id)
        .where(UserProfile.emby_user_id == emby_user_id)
        .execution_options(populate_existing=True)
    )
    if any(opens_by_link(other, name) for other, name in others):
        return False
    profile.emby_user_id, profile.source = emby_user_id, SOURCE_EMBY
    await record_audit(
        db, admin_user_id=None, target_user_id=user.id, action=ACTION_USER_EMBY_LINK_CHANGED,
        payload={"emby_user_id": emby_user_id, "emby_username": emby_username, "replaced": False},
        commit=False,
    )
    return True
