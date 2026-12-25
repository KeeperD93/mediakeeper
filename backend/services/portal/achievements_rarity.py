"""How rare a trophy is: how many players hold it, and the name of its tier. One answer for the wall of a
member and for the pages of the administration.

Both sides of the share follow the earning rule, so it never tops 100 %: deactivated, local and
unlinked accounts keep their trophies but count on neither side.
"""
from collections.abc import Mapping
from typing import NamedTuple

from sqlalchemy import distinct, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.portal.achievement import UserAchievement
from models.portal.profile import UserProfile
from models.user import User
from services.portal.xp import EARNING_ACCOUNT

# By tier, not by how many hold it: on a small instance, that share would leave every trophy common.
_NAMES = {1: "common", 2: "uncommon", 3: "rare", 4: "epic", 5: "legendary", 6: "mythic"}


def rarity_name(tier: int) -> str:
    return _NAMES.get(tier, "common")


class Rarity(NamedTuple):
    players: int
    holders: Mapping[str, int]

    def percent(self, achievement_id: str) -> int:
        return round(100 * (self.holders.get(achievement_id, 0) / (self.players or 1)))


async def load_rarity(db: AsyncSession) -> Rarity:
    players = await db.scalar(
        select(func.count(User.id))
        .select_from(User)
        .join(UserProfile, UserProfile.user_id == User.id)
        .where(EARNING_ACCOUNT)
    )
    holders = await db.execute(
        select(UserAchievement.achievement_id, func.count(distinct(UserAchievement.user_id)))
        .select_from(UserAchievement)
        .join(User, User.id == UserAchievement.user_id)
        .join(UserProfile, UserProfile.user_id == User.id)
        .where(UserAchievement.unlocked.is_(True), EARNING_ACCOUNT)
        .group_by(UserAchievement.achievement_id)
    )
    return Rarity(players or 0, {achievement_id: count for achievement_id, count in holders})
