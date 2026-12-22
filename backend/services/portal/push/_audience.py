"""Who a batch of messages may reach, and how each of them wants to be told: everything
the database knows of it, read in one go however many readers there are."""
from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime, tzinfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.portal.notification_settings import UserNotificationSettings
from models.portal.profile import UserProfile
from models.portal.push_subscription import PushSubscription
from services.instance_time import get_instance_zone, to_local
from services.portal.notification_timing import read_timing
from services.portal.push._rules import Reader, Rule, rule_for
from services.portal.push._store import ready_devices
from services.settings import get_portal_default_language


@dataclass(frozen=True)
class Audience:
    """Those of the readers who have a device to be told on."""

    devices: dict[int, list[PushSubscription]]
    languages: dict[int, str]
    readers: dict[int, Reader]
    zone: tzinfo

    def rule(self, user_id: int, kind: str, at: datetime) -> Rule:
        return rule_for(kind, self.readers[user_id], to_local(at, self.zone))


async def audience_of(db: AsyncSession, user_ids: Collection[int]) -> Audience:
    devices = await ready_devices(db, user_ids)
    return Audience(
        devices, await _languages_of(db, devices.keys()),
        await _readers_among(db, devices.keys()), await get_instance_zone(db),
    )


async def _languages_of(db: AsyncSession, user_ids: Collection[int]) -> dict[int, str]:
    """Each reader's own language, the instance default standing in for a blank."""
    default = await get_portal_default_language(db)
    chosen = (await db.execute(
        select(UserProfile.user_id, UserProfile.language).where(UserProfile.user_id.in_(user_ids))
    )).all()
    return dict.fromkeys(user_ids, default) | {
        user_id: language for user_id, language in chosen if language
    }


async def _readers_among(db: AsyncSession, user_ids: Collection[int]) -> dict[int, Reader]:
    rows = await db.scalars(
        select(UserNotificationSettings).where(UserNotificationSettings.user_id.in_(user_ids))
    )
    return {user_id: Reader() for user_id in user_ids} | {
        row.user_id: Reader(row.situations or {}, read_timing(row)) for row in rows
    }
