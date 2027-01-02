"""Who hears about something that is not about one person in particular.

``but`` leaves out whoever did the thing: their own action is no news to them.
"""
import asyncio
from collections import Counter
from collections.abc import Collection, Iterable
from typing import cast

from sqlalchemy import Row, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.security import has_backoffice_access
from models.portal.profile import UserProfile
from models.user import User
from services.portal.account_state import ACTIVE_ACCOUNT, has_a_way_in
from services.portal.admin_users_constants import ROLE_ADMIN


async def portal_members(db: AsyncSession, *, but: int | None = None) -> list[int]:
    """Every account that can open the portal, staff included.

    ``account_active`` on top of a live account: one the collector provisioned
    and nobody let in yet has no bell to read.
    """
    return [row.user_id for row in await _open_accounts(db) if row.user_id != but]


async def members_among(db: AsyncSession, roles: Collection[str], *, but: int | None = None) -> list[int]:
    """The accounts that can open the portal and hold one of these roles."""
    return [row.user_id for row in await _open_accounts(db) if row.role in roles and row.user_id != but]


async def still_open(db: AsyncSession, user_ids: Iterable[int]) -> list[int]:
    """Of these accounts, the ones that can open the portal: nothing is written, nor
    sent to a phone, for one closed since."""
    wanted = set(user_ids)
    return [row.user_id for row in await _open_accounts(db) if row.user_id in wanted]


async def portal_admins(db: AsyncSession) -> list[int]:
    """The administrators of the portal: a request is theirs alone to settle, a
    moderator having no say in it."""
    return [row.user_id for row in await _open_accounts(db) if row.role == ROLE_ADMIN]


async def backoffice_admins(db: AsyncSession, *, but: int | None = None) -> list[int]:
    """The administrators let into the backoffice, where the accounts, the
    duplicates and the health of the library are looked after: listed for it, and
    with a password of their own to get in."""
    admins = [
        row for row in await _open_accounts(db)
        if row.role == ROLE_ADMIN and row.user_id != but
    ]
    # Off the loop: the first look at each password costs a full bcrypt.
    return await asyncio.to_thread(lambda: [
        row.user_id for row in admins
        if has_backoffice_access(row.username, row.hashed_password, is_active=True)
    ])


async def open_accounts_by_role(db: AsyncSession) -> Counter[str]:
    """How many accounts can open the portal, for each role."""
    return Counter(row.role for row in await _open_accounts(db))


async def _open_accounts(db: AsyncSession) -> list[Row]:
    rows = await db.execute(
        select(
            UserProfile.user_id, UserProfile.role, UserProfile.source, UserProfile.emby_user_id,
            User.username, User.hashed_password,
        )
        .join(User, User.id == UserProfile.user_id)
        .where(ACTIVE_ACCOUNT, UserProfile.account_active.is_(True))
        .order_by(UserProfile.user_id)
    )
    # Not the whole profile: its role, its source and its link are all that is read there.
    return [row for row in rows if has_a_way_in(cast(UserProfile, row), row.username)]
