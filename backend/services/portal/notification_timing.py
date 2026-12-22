"""When a member's phone may be told: their quiet hours, and the one summary a day they
may have picked in place of the rest.

Kept with their choices (:mod:`services.portal.notification_prefs`), and read on the
clock of the instance, as every hour of the portal is. The bell heeds none of it.
"""
from collections.abc import Collection
from dataclasses import dataclass, fields
from datetime import UTC, datetime, time, timedelta, tzinfo

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.notification_timing import (
    QUIET_FROM,
    QUIET_UNTIL,
    SUMMARY_AT,
    SUMMARY_LOOKS_BACK,
)
from core.datetimes import assume_utc
from models.portal.notification_settings import UserNotificationSettings
from services.instance_time import get_instance_zone, to_local
from services.portal.notification_prefs import hold_row


@dataclass(frozen=True, slots=True)
class Timing:
    """The hours one member keeps, each at its default until they move it."""

    quiet_enabled: bool = False
    quiet_from: time = QUIET_FROM
    quiet_until: time = QUIET_UNTIL
    summary_enabled: bool = False
    summary_at: time = SUMMARY_AT

    def is_quiet(self, at: time) -> bool:
        """Whether ``at``, on the clock of the instance, falls in the quiet hours: the
        first minute does, the last one no longer."""
        if not self.quiet_enabled:
            return False
        if self.quiet_from < self.quiet_until:
            return self.quiet_from <= at < self.quiet_until
        return at >= self.quiet_from or at < self.quiet_until

    @property
    def summary_hour(self) -> time:
        """When the summary really leaves: one picked in the quiet hours waits for their
        end, nothing leaving during them."""
        return self.quiet_until if self.is_quiet(self.summary_at) else self.summary_at


def read_timing(row: UserNotificationSettings | None) -> Timing:
    """What an account's row says, or the defaults for one that never had any."""
    if row is None:
        return Timing()
    return Timing(**{field.name: getattr(row, field.name) for field in fields(Timing)})


async def timing_of(db: AsyncSession, user_id: int) -> Timing:
    return read_timing(await db.scalar(
        select(UserNotificationSettings).where(UserNotificationSettings.user_id == user_id)
    ))


async def save_timing(db: AsyncSession, user_id: int, wanted: dict[str, bool | time]) -> Timing | None:
    """Write the fields ``wanted`` names, the others keeping what they hold.

    ``None``, and nothing written, when the quiet hours would end as they start: that
    reads as none at all as much as the whole day.
    """
    row = await hold_row(db, user_id)
    before = read_timing(row)
    for name, value in wanted.items():
        setattr(row, name, value)
    timing = read_timing(row)
    if timing.quiet_from == timing.quiet_until:
        await db.rollback()
        return None
    # The hour it really leaves at, which the quiet hours move as much as the member does.
    if timing.summary_enabled and (
        not before.summary_enabled or timing.summary_hour != before.summary_hour
    ):
        here = to_local(datetime.now(UTC), await get_instance_zone(db))
        # That hour gone by today, the first one is tomorrow's: no change sends one at once.
        gone_by = here.time() >= timing.summary_hour
        row.summary_from = here.date() + timedelta(days=gone_by)
    await db.commit()
    return timing


def _unsettled(here: datetime) -> tuple:
    """Whose summary of the day is neither sent nor known to be empty."""
    midnight = datetime.combine(here.date(), time.min, tzinfo=here.tzinfo).astimezone(UTC)
    settled_at = UserNotificationSettings.summary_settled_at
    return (
        UserNotificationSettings.summary_enabled.is_(True),
        UserNotificationSettings.summary_from <= here.date(),
        or_(settled_at.is_(None), settled_at < midnight),
    )


async def due_for_summary(db: AsyncSession, now: datetime, zone: tzinfo) -> dict[int, datetime]:
    """The members whose summary of the day is to be sent now, late or not, each with the
    moment it tells from."""
    here = to_local(now, zone)
    rows = await db.scalars(
        select(UserNotificationSettings).where(*_unsettled(here))
        .order_by(UserNotificationSettings.user_id)
    )
    floor = now - SUMMARY_LOOKS_BACK
    return {
        row.user_id: max(assume_utc(row.summary_settled_at) or floor, floor)
        for row, timing in ((row, read_timing(row)) for row in rows)
        if timing.summary_hour <= here.time() and not timing.is_quiet(here.time())
    }


async def settle_summaries(
    db: AsyncSession, user_ids: Collection[int], now: datetime, zone: tzinfo,
) -> set[int]:
    """Take the summary of the day of these members, and say whose was still to be taken.

    Once they are written and right before they leave: a server that stops in between
    loses them, where the other way round it would send them twice.
    """
    rows = await db.scalars(
        select(UserNotificationSettings)
        .where(UserNotificationSettings.user_id.in_(user_ids), *_unsettled(to_local(now, zone)))
        .order_by(UserNotificationSettings.user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    taken = set()
    for row in rows:
        row.summary_settled_at = now
        taken.add(row.user_id)
    await db.commit()
    return taken
