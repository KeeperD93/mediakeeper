"""Which accounts count as live, wherever the question is asked.

Deactivating, expiring or deleting an account clears ``users.is_active``
(``admin_users_actions.set_account_active``, ``admin_users_expiration``,
``admin_users_lifecycle``), so a single flag answers for all three. An account the
collector provisioned and nobody activated yet does count: it earns XP and trophies
before its first sign-in (``stats_collector._closure``), so its plays are its own.
Select ``User``, or join it, before using the clause.

Which ones still show what they share, that leaves with them. And which of them the
media server may open.
"""
from datetime import UTC, datetime

from sqlalchemy import ColumnElement, and_, exists
from sqlalchemy.orm import InstrumentedAttribute

from core.datetimes import assume_utc
from core.security import is_backoffice_admin
from models.portal.profile import UserProfile
from models.user import User
from services.portal.admin_users_constants import ROLE_ADMIN, SOURCE_LOCAL

# ``user_profiles.account_active`` is deliberately not read here: a profile still
# waiting for its first activation earns from its plays, and dropping it would hand
# those plays to a profile sharing its media-server id, counting them twice.
ACTIVE_ACCOUNT = User.is_active.is_(True)

# Neither deactivated nor deleted. Join ``User`` and ``UserProfile`` before using this one and the next.
_OPEN = and_(ACTIVE_ACCOUNT, UserProfile.account_active.is_(True), UserProfile.deleted_at.is_(None))

# Whose profile the other members can open: public, and not an administrator's, which answers that it
# does not exist.
SEEN_BY_MEMBERS = and_(_OPEN, UserProfile.is_public.is_(True), UserProfile.role != ROLE_ADMIN)


def is_open(user_id: InstrumentedAttribute | int | None) -> ColumnElement[bool]:
    """Whether what this account shares with everybody is still shown."""
    return exists().where(User.id == user_id, UserProfile.user_id == User.id, _OPEN)


def in_service(profile: UserProfile, user: User) -> bool:
    """Whether somebody can enter this account today."""
    return bool(user.is_active and profile.account_active)


def is_expired(profile: UserProfile, *, ref: datetime | None = None) -> bool:
    """Whether the access has ended, closed since by the task or not yet."""
    end = assume_utc(profile.access_end_date)
    return end is not None and end <= (ref or datetime.now(UTC))


def never_let_in(profile: UserProfile, user: User) -> bool:
    """Seen watching or imported, but never activated. Switching an account off stamps this
    date."""
    return profile.tokens_invalidated_at is None and not in_service(profile, user)


def administers(profile: UserProfile, username: str) -> bool:
    """Listed in ``MK_ADMIN_USERS`` or given the role: rights that a name alone never opens."""
    return profile.role == ROLE_ADMIN or is_backoffice_admin(username)


def has_its_own_password(profile: UserProfile, username: str) -> bool:
    """A local account of the backoffice: its own password opens it, the media server never
    does. On any other local account that password opens nothing."""
    return profile.source == SOURCE_LOCAL and is_backoffice_admin(username)


def opens_by_link(profile: UserProfile, username: str) -> bool:
    """Whether the media-server id on this account lets its user in. Older versions wrote it
    from the name alone, on local accounts too: on one that administers, it proves nothing
    until an administrator makes the link."""
    return bool(profile.emby_user_id) and not (
        profile.source == SOURCE_LOCAL and administers(profile, username)
    )


def has_a_way_in(profile: UserProfile, username: str) -> bool:
    """Whether something still signs in to this account as it stands: the media server, or its own
    password. A local account has neither once its name has left ``MK_ADMIN_USERS``, whatever its
    role: what it has open goes too."""
    return (
        profile.source != SOURCE_LOCAL
        or has_its_own_password(profile, username)
        or opens_by_link(profile, username)
    )
