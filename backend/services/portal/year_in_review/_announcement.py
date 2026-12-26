"""Tells the members, once, that the year just ended is there to look back on."""
import logging
from datetime import datetime

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from constants.notification_timing import NOTICE_HOUR
from constants.notifications import (
    NOTIF_YEAR_IN_REVIEW,
    YEAR_IN_REVIEW_TOLD_SETTING,
)
from models.settings import Setting
from services.instance_time import get_instance_zone
from services.portal import notifications as notifs
from services.portal.notification_audience import portal_members
from services.settings import get_setting, set_setting

from ._years import LOOKING_BACK_MONTH, members_who_watched

logger = logging.getLogger("mediakeeper.portal.year_in_review")


async def announce_year_in_review(db: AsyncSession) -> int:
    """On New Year's Day, at a decent hour, tell whoever can open the portal and watched something.

    The last year told is kept, and written along with the notifications: a pass that breaks
    leaves neither, the next one tells them. A server down that day still tells them until the
    end of the month; later, the year is no news any more. An instance that never kept any takes
    the year that has ended as told: nobody hears of one from before it knew how.
    """
    zone = await get_instance_zone(db)
    now = datetime.now(zone)
    ended = now.year - 1
    told = await get_setting(db, YEAR_IN_REVIEW_TOLD_SETTING)
    if not told:
        await set_setting(db, YEAR_IN_REVIEW_TOLD_SETTING, str(ended))
        return 0
    # Later than the year ended when the zone went west on New Year's Eve: that one was told too.
    if int(told) >= ended:
        return 0
    looking_back = now.month == LOOKING_BACK_MONTH
    if looking_back and now.hour < NOTICE_HOUR:
        return 0
    # Of two processes, the second waits here, then finds the year taken.
    taken = await db.execute(
        update(Setting)
        .where(Setting.key == YEAR_IN_REVIEW_TOLD_SETTING, Setting.value == told)
        .values(value=str(ended))
        .execution_options(synchronize_session=False)
    )
    if not taken.rowcount:
        await db.rollback()
        return 0
    readers = 0
    if looking_back:
        watched = await members_who_watched(db, ended, zone)
        readers = await notifs.create_many(
            db, [member for member in await portal_members(db) if member in watched],
            NOTIF_YEAR_IN_REVIEW, {"year": ended},
        )
    await db.commit()
    logger.info("[YEAR_IN_REVIEW] %d told to %d reader(s)", ended, readers)
    return readers
