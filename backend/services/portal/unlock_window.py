"""The "Trophy unlocked!" window of the portal: the trophies it still owes a member.

``window_due`` is its mark, apart from the bell's ``notified``: the bell speaks as a trophy is
won, the window waits for its winner to look at the portal. The bell sets it as it speaks
(:mod:`services.portal.progress_notifications`); the page that shows the trophy takes it off.
"""
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from models.portal.achievement import Achievement, UserAchievement


def _due(user_id: int) -> tuple:
    # Unlocked still: a trophy taken back meanwhile is no longer news.
    return (
        UserAchievement.user_id == user_id,
        UserAchievement.unlocked.is_(True),
        UserAchievement.window_due.is_(True),
    )


async def count_due(db: AsyncSession, user_id: int) -> int:
    return await db.scalar(select(func.count(UserAchievement.id)).where(*_due(user_id))) or 0


async def list_due(db: AsyncSession, user_id: int) -> list[dict]:
    """What the window has to show, the rarest first: past a few, it only counts the rest."""
    trophies = await db.scalars(
        select(Achievement)
        .join(UserAchievement, UserAchievement.achievement_id == Achievement.id)
        .where(*_due(user_id))
        .order_by(Achievement.tier.desc(), UserAchievement.unlocked_at, Achievement.id)
    )
    return [
        {"id": trophy.id, "name_key": trophy.name_key, "icon": trophy.icon, "xp_reward": trophy.xp_reward}
        for trophy in trophies
    ]


async def mark_shown(db: AsyncSession, user_id: int, trophies: list[str]) -> list[str]:
    """Take these off what is due, and say which were: of two pages, one alone gets each."""
    shown = await db.scalars(
        update(UserAchievement)
        .where(*_due(user_id), UserAchievement.achievement_id.in_(trophies))
        .values(window_due=False)
        .returning(UserAchievement.achievement_id)
        .execution_options(synchronize_session=False)
    )
    taken = list(shown)
    await db.commit()
    return taken
