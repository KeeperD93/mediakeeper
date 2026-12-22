"""Who hears about something that is not about one person in particular.

``but`` leaves out whoever did the thing: their own action is no news to them.
"""
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.portal.profile import UserProfile
from models.user import User
from services.portal.account_state import ACTIVE_ACCOUNT


async def portal_members(db: AsyncSession, *, but: int | None = None) -> list[int]:
    """Every account that can open the portal, staff included.

    ``account_active`` on top of a live account: one the collector provisioned
    and nobody let in yet has no bell to read.
    """
    rows = await db.scalars(
        select(UserProfile.user_id)
        .join(User, User.id == UserProfile.user_id)
        .where(ACTIVE_ACCOUNT, UserProfile.account_active.is_(True))
        .order_by(UserProfile.user_id)
    )
    return [user_id for user_id in rows if user_id != but]
