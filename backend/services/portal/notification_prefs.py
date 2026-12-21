"""Who a notification may reach — the one gate between a producer and the bell.

A member's choices are kept as deviations from the catalogue's defaults
(:mod:`constants.notifications`), so this module answers a single question: of
these readers, which ones asked to be told about this situation?

A situation turned off writes no bell row and sends nothing to the devices
(decision of 2026-12-21): each of them stays readable on its own page, so
nothing is lost by going quiet.
"""
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.notifications import SITUATIONS
from models.portal.notification_settings import UserNotificationSettings


def allows(kind: str, choices: dict | None) -> bool:
    """Whether a reader holding ``choices`` asked to be told about ``kind``.

    Reads the choice against the catalogue's default. Whether the situation can
    be turned off at all is ``readers_of``'s business, which answers for a
    mandatory one without reading anybody's choices.
    """
    situation = SITUATIONS.get(kind)
    # A type the catalogue does not list yet goes through: a situation wired
    # before its line exists must reach the bell, not vanish on the way.
    if situation is None:
        return True
    chosen = (choices or {}).get(kind)
    # Anything but a boolean is not a choice the settings screen can write.
    return chosen if isinstance(chosen, bool) else situation.default_on


async def _choices_of(db: AsyncSession, user_ids: list[int]) -> dict[int, dict]:
    """The stored deviations of these accounts, keyed by account.

    An account that never moved a box has no row at all, hence no key here.
    """
    rows = await db.execute(
        select(
            UserNotificationSettings.user_id,
            UserNotificationSettings.situations,
        ).where(UserNotificationSettings.user_id.in_(user_ids))
    )
    return {user_id: (situations or {}) for user_id, situations in rows.all()}


async def readers_of(db: AsyncSession, user_ids: list[int], kind: str) -> list[int]:
    """Of ``user_ids``, those who asked to be told about ``kind``, in order.

    A mandatory situation, and one the catalogue does not know, reach everyone
    without a query: nobody can have turned them off.
    """
    situation = SITUATIONS.get(kind)
    if situation is None or situation.mandatory:
        return list(user_ids)
    stored = await _choices_of(db, user_ids)
    return [user_id for user_id in user_ids if allows(kind, stored.get(user_id))]
