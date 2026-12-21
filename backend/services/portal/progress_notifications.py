"""The bell notifications of a member's own progression.

One home for the family, so the systems that know the event — the trophy
runner, the XP ledger — hand it over in a line and hold no knowledge of what a
notification looks like.
"""
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.notifications import (
    NOTIF_ACHIEVEMENT_UNLOCKED,
    NOTIF_LEVEL_UP,
    NOTIF_XP_BOOST_STARTED,
)
from models.portal.achievement import UserAchievement
from models.portal.profile import UserProfile
from models.portal.xp_boost import XpBoostEvent
from models.user import User
from services.portal import notifications as notifs
from services.portal.xp import EARNING_ACCOUNT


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


async def _earning_members(db: AsyncSession) -> list[int]:
    """Every account a boost is worth telling: the ones that may earn XP."""
    rows = await db.execute(
        select(UserProfile.user_id)
        .join(User, User.id == UserProfile.user_id)
        .where(EARNING_ACCOUNT)
        .order_by(UserProfile.user_id)
    )
    return [user_id for (user_id,) in rows.all()]


async def announce_started_boosts(db: AsyncSession) -> int:
    """Tell the members about every boost whose window has just opened.

    ``announced_at`` is what keeps the next pass quiet: the window stays open
    for days, and the boost is news only once. A boost whose window closed
    before anyone looked is left alone — announcing it would say a bonus is
    running when it is over.
    """
    now = datetime.now(timezone.utc)
    boosts = (
        await db.execute(
            select(XpBoostEvent).where(
                XpBoostEvent.enabled.is_(True),
                XpBoostEvent.announced_at.is_(None),
                XpBoostEvent.starts_at <= now,
                XpBoostEvent.ends_at >= now,
            )
        )
    ).scalars().all()
    if not boosts:
        return 0

    members = await _earning_members(db)
    told = 0
    for boost in boosts:
        if members:
            await notifs.create_many(
                db,
                members,
                NOTIF_XP_BOOST_STARTED,
                {"name": boost.name, "multiplier": boost.multiplier},
            )
        # Marked even when nobody could be told: the window is open, and the
        # boost stops being news whether or not anybody was there to hear it.
        boost.announced_at = now
        told += 1
    await db.commit()
    return told
