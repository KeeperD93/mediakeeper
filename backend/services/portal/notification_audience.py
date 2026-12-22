"""Who hears about something that is not about one person in particular.

``but`` leaves out whoever did the thing: their own action is no news to them.
"""
from sqlalchemy import Row, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.security import is_backoffice_admin
from models.portal.profile import UserProfile
from models.user import User
from services.portal.account_state import ACTIVE_ACCOUNT
from services.portal.admin_users_constants import ROLE_ADMIN


async def portal_members(db: AsyncSession, *, but: int | None = None) -> list[int]:
    """Every account that can open the portal, staff included.

    ``account_active`` on top of a live account: one the collector provisioned
    and nobody let in yet has no bell to read.
    """
    return [row.user_id for row in await _open_accounts(db) if row.user_id != but]


async def portal_admins(db: AsyncSession) -> list[int]:
    """The administrators of the portal: a request is theirs alone to settle, a
    moderator having no say in it."""
    return [row.user_id for row in await _open_accounts(db) if row.role == ROLE_ADMIN]


async def backoffice_admins(db: AsyncSession, *, but: int | None = None) -> list[int]:
    """The administrators let into the backoffice, where the accounts, the
    duplicates and the health of the library are looked after."""
    return [
        row.user_id for row in await _open_accounts(db)
        if row.role == ROLE_ADMIN and is_backoffice_admin(row.username) and row.user_id != but
    ]


async def _open_accounts(db: AsyncSession) -> list[Row]:
    rows = await db.execute(
        select(UserProfile.user_id, UserProfile.role, User.username)
        .join(User, User.id == UserProfile.user_id)
        .where(ACTIVE_ACCOUNT, UserProfile.account_active.is_(True))
        .order_by(UserProfile.user_id)
    )
    return list(rows.all())
