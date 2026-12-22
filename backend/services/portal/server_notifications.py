"""What every member is told about the server: a news item that comes out, a new
version of the portal. Both are looked for on a timer, so both keep a mark of
what was said."""
import logging
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from constants.notifications import (
    ANNOUNCED_VERSION_SETTING,
    NOTIF_NEWS_PUBLISHED,
    NOTIF_PORTAL_VERSION,
)
from models.portal.news import News
from models.settings import Setting
from services.portal import notifications as notifs
from services.portal.news import live_at
from services.portal.notification_audience import portal_members
from services.settings import set_setting
from services.update_check import is_newer_version

logger = logging.getLogger("mediakeeper.portal.server_notifications")


async def announce_live_news(db: AsyncSession) -> int:
    """Tell the members about every news item that came out since the last pass.

    An item planned for later is out when its start comes, and one whose end
    passed before anyone looked is left alone. Returns how many came out.
    """
    now = datetime.now(UTC)
    # Locked: a second process waits, then finds them marked.
    out = (await db.scalars(
        select(News)
        .where(News.announced_at.is_(None), live_at(now))
        .order_by(News.id)
        .with_for_update()
    )).all()
    if not out:
        return 0
    for article in out:
        await notifs.create_many(
            db,
            await portal_members(db, but=article.author_id),
            NOTIF_NEWS_PUBLISHED,
            {"news_id": article.id, "title": article.title},
        )
    # ``updated_at`` is named to stay as it is: being announced edits nothing.
    await db.execute(
        update(News)
        .where(News.id.in_([article.id for article in out]))
        .values(announced_at=now, updated_at=News.updated_at)
        .execution_options(synchronize_session=False)
    )
    await db.commit()
    logger.info("[NEWS] %d item(s) announced", len(out))
    return len(out)


async def announce_new_version(db: AsyncSession, version: str) -> bool:
    """Tell the members the portal moved to ``version``, the first time it runs.

    An instance with no version on record is a new one: it takes ``version`` as
    known and says nothing. Going back to an older version says nothing either,
    nor does coming forward again to the one already announced.
    """
    known = await db.scalar(
        select(Setting).where(Setting.key == ANNOUNCED_VERSION_SETTING).with_for_update()
    )
    if known is None:
        await set_setting(db, ANNOUNCED_VERSION_SETTING, version)
        return False
    if not is_newer_version(version, known.value):
        return False
    known.value = version
    await notifs.create_many(
        db, await portal_members(db), NOTIF_PORTAL_VERSION, {"version": version},
    )
    await db.commit()
    logger.info("[PORTAL] version %s announced", version)
    return True
