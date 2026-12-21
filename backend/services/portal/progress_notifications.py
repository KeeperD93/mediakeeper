"""The bell notifications of a member's own progression.

One home for the family, so the systems that know the event — the trophy
runner, the XP ledger — hand it over in a line and hold no knowledge of what a
notification looks like.
"""
from sqlalchemy.ext.asyncio import AsyncSession

from constants.notifications import NOTIF_ACHIEVEMENT_UNLOCKED, NOTIF_LEVEL_UP
from models.portal.achievement import UserAchievement
from services.portal import notifications as notifs


async def notify_unlocks(
    db: AsyncSession,
    user_id: int,
    ua_map: dict[str, UserAchievement],
    names: dict[str, str],
) -> int:
    """Tell this member about every trophy of theirs the bell has not seen yet.

    Read from the rows, not from what the run just granted: a run that breaks
    after an unlock would otherwise leave that trophy announced to nobody, the
    next run no longer seeing it as new. ``notified`` is what the bell has
    already said, so the catch-up happens on its own and nothing is said twice.

    ``names`` holds the i18n key of every trophy in the catalogue: a row cannot
    point at one that left it, the database deleting those rows along with it.
    """
    told = 0
    for achievement_id, row in ua_map.items():
        if not row.unlocked or row.notified:
            continue
        await notifs.create(
            db,
            user_id,
            NOTIF_ACHIEVEMENT_UNLOCKED,
            {"name_key": names[achievement_id]},
        )
        row.notified = True
        told += 1
    return told


async def notify_level_up(db: AsyncSession, user_id: int, level: int) -> None:
    """Tell this member they reached a new level."""
    await notifs.create(db, user_id, NOTIF_LEVEL_UP, {"level": level})
