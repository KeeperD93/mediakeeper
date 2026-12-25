"""The XP of the day follows the clock of the instance: one gain a day for a visit, one cap a
day for requests, from one end of the world to the other and across a change of clock or zone."""
from collections import Counter
from collections.abc import Iterable
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.portal.xp_ledger import XpLedger
from services.instance_time import INSTANCE_TIMEZONE_KEY
from services.portal.xp import (
    DAILY_REQUEST_XP_CAP,
    _grants,
    grant_daily_login_xp,
    grant_xp,
)
from services.settings import set_setting
from tests._portal_profile_helpers import make_portal_user

pytestmark = pytest.mark.asyncio

VISIT = "daily_login"
# UTC+14 and UTC-11, the two ends of the world, and what lies between.
FAR_EAST, FAR_WEST, PARIS, NEW_YORK = (
    "Pacific/Kiritimati", "Pacific/Pago_Pago", "Europe/Paris", "America/New_York",
)
HALF_AN_HOUR = timedelta(minutes=30)


def _utc(year: int, month: int, day: int, *clock: int) -> datetime:
    return datetime(year, month, day, *clock, tzinfo=UTC)


NOON = _utc(2026, 7, 14, 12)


@pytest.fixture
async def alice(db_session) -> int:
    return (await make_portal_user(db_session, username="alice"))[0].id


@pytest.fixture
def clock(monkeypatch):
    """Sets the time the server reads."""
    def at(moment: datetime) -> None:
        class _Frozen(datetime):
            @classmethod
            def now(cls, tz=None):
                return moment

        monkeypatch.setattr(_grants, "datetime", _Frozen)
    return at


async def _live_in(db, zone: str) -> None:
    await set_setting(db, INSTANCE_TIMEZONE_KEY, zone)


async def _paid_before_the_update(db, user_id: int, at: datetime) -> None:
    """The row of a visit as the former version wrote it: named after the day in UTC."""
    db.add(XpLedger(user_id=user_id, action=VISIT, reference=f"{at:%Y-%m-%d}", xp=2, created_at=at))
    await db.commit()


async def _visits(db, clock, user_id: int, moments: Iterable[datetime]) -> list[datetime]:
    """Which of these visits were paid."""
    paid = []
    for moment in moments:
        clock(moment)
        if await grant_daily_login_xp(db, user_id):
            paid.append(moment)
    return paid


def _every_half_hour(start: datetime, days: int) -> list[datetime]:
    return [start + HALF_AN_HOUR * count for count in range(days * 48)]


def _first_of_each_day(moments: Iterable[datetime], zone: str) -> list[datetime]:
    firsts: dict[date, datetime] = {}
    for moment in moments:
        firsts.setdefault(moment.astimezone(ZoneInfo(zone)).date(), moment)
    return list(firsts.values())


@pytest.mark.parametrize(("zone", "start"), [
    (FAR_EAST, _utc(2026, 7, 13)),
    (FAR_WEST, _utc(2026, 7, 13)),
    (PARIS, _utc(2026, 7, 13)),
    ("Asia/Kolkata", _utc(2026, 7, 13)),
    # A day of 23 hours, then one of 25.
    (PARIS, _utc(2026, 3, 28)),
    (PARIS, _utc(2026, 10, 24)),
    # The clocks move at midnight: a day that starts at 01:00, a midnight that comes twice.
    # Past dates, which new time zone data cannot change.
    ("America/Havana", _utc(2025, 3, 8)),
    ("America/Havana", _utc(2025, 11, 1)),
    ("America/Santiago", _utc(2025, 9, 6)),
    ("America/Santiago", _utc(2025, 4, 5)),
])
async def test_the_first_visit_of_each_day_of_the_instance_is_paid(db_session, alice, clock, zone, start):
    await _live_in(db_session, zone)
    visits = _every_half_hour(start, days=3)

    assert await _visits(db_session, clock, alice, visits) == _first_of_each_day(visits, zone)


@pytest.mark.parametrize("paid_at", [NOON + timedelta(hours=3) * step for step in range(8)])
@pytest.mark.parametrize("zone", [FAR_EAST, FAR_WEST, PARIS, NEW_YORK, "UTC"])
async def test_the_update_neither_pays_a_day_twice_nor_loses_one(db_session, alice, clock, zone, paid_at):
    """The former version counted its days in UTC: its last row is placed by its instant."""
    await _live_in(db_session, zone)
    await _paid_before_the_update(db_session, alice, paid_at)
    visits = _every_half_hour(paid_at + HALF_AN_HOUR, days=2)

    paid = await _visits(db_session, clock, alice, visits)

    # Without the first of them, the day the former version paid.
    assert paid == _first_of_each_day([paid_at, *visits], zone)[1:]


@pytest.mark.parametrize("paid_at", [NOON + timedelta(hours=6) * step for step in range(4)])
@pytest.mark.parametrize(("before", "after"), [
    (FAR_EAST, FAR_WEST), (FAR_WEST, FAR_EAST), (PARIS, NEW_YORK), (NEW_YORK, PARIS),
])
async def test_a_new_zone_neither_pays_a_day_twice_nor_loses_one(
    db_session, alice, clock, before, after, paid_at,
):
    """On the clock the instance has now, the one its leaderboard and statistics follow too."""
    await _live_in(db_session, before)
    assert await _visits(db_session, clock, alice, [paid_at]) == [paid_at]
    await _live_in(db_session, after)
    visits = _every_half_hour(paid_at + HALF_AN_HOUR, days=2)

    paid = await _visits(db_session, clock, alice, visits)

    assert paid == _first_of_each_day([paid_at, *visits], after)[1:]


async def test_a_server_once_set_ahead_closes_no_day_until_then(db_session, alice, clock):
    await _live_in(db_session, PARIS)
    ahead = NOON + timedelta(days=400)

    assert await _visits(db_session, clock, alice, [ahead, NOON]) == [ahead, NOON]


async def test_a_day_paid_meanwhile_on_another_clock_is_seen_under_the_lock(
    db_session, alice, clock, monkeypatch,
):
    """Two names for the same day: the unique name of a row is no help, only the second read is."""
    await _live_in(db_session, PARIS)
    clock(NOON)
    earns = _grants.account_earns

    async def paid_meanwhile(db, user_id):
        async with AsyncSession(db.bind) as other:
            await _paid_before_the_update(other, user_id, NOON - HALF_AN_HOUR)
        return await earns(db, user_id)

    monkeypatch.setattr(_grants, "account_earns", paid_meanwhile)

    assert await grant_daily_login_xp(db_session, alice) is None
    assert not db_session.in_transaction()
    assert len((await db_session.scalars(select(XpLedger.id))).all()) == 1


async def test_the_gain_is_dated_from_the_visit(db_session, alice, clock):
    """What places it in « yesterday », in the month of the leaderboard and in the next check."""
    await _live_in(db_session, PARIS)
    midnight = _utc(2026, 7, 14, 22)
    await _visits(db_session, clock, alice, [midnight])

    row = (await db_session.execute(select(XpLedger.created_at, XpLedger.reference))).one()
    assert row.created_at.replace(tzinfo=UTC) == midnight
    assert row.reference == "2026-07-15@Europe/Paris"


# The cap of the requests


async def _requests_paid(db, clock, user_id: int, moments: Iterable[datetime]) -> Counter[datetime]:
    """How many of ten requests are paid at each of these moments."""
    paid: Counter[datetime] = Counter()
    for moment in moments:
        clock(moment)
        for count in range(10):
            reference = f"{moment.timestamp()}-{count}"
            if await grant_xp(db, user_id, "request_created", reference):
                paid[moment] += 1
                row = await db.scalar(select(XpLedger).where(XpLedger.reference == reference))
                row.created_at = moment
                await db.commit()
    return paid


@pytest.mark.parametrize(("zone", "midnight"), [
    (FAR_EAST, _utc(2026, 7, 14, 10)),
    (FAR_WEST, _utc(2026, 7, 14, 11)),
    (PARIS, _utc(2026, 7, 14, 22)),
    # Clocks one hour back since the night before: the day starts at 23:00 UTC again.
    (PARIS, _utc(2026, 10, 25, 23)),
])
async def test_the_request_cap_starts_over_at_midnight_in_the_zone(db_session, alice, clock, zone, midnight):
    await _live_in(db_session, zone)
    allowed = DAILY_REQUEST_XP_CAP // 5
    # All day long, on both sides of midnight in UTC.
    evening, day_after = midnight - timedelta(seconds=1), midnight + timedelta(hours=20)

    paid = await _requests_paid(db_session, clock, alice, [evening, midnight, day_after])

    assert paid == {evening: allowed, midnight: allowed}


async def test_without_a_saved_zone_the_days_stay_in_utc(db_session, alice, clock):
    visits = _every_half_hour(_utc(2026, 7, 13), days=2)

    assert await _visits(db_session, clock, alice, visits) == [_utc(2026, 7, 13), _utc(2026, 7, 14)]
    await db_session.execute(delete(XpLedger))
    midnight = _utc(2026, 7, 14)
    paid = await _requests_paid(db_session, clock, alice, [midnight - timedelta(seconds=1), midnight])
    assert set(paid.values()) == {DAILY_REQUEST_XP_CAP // 5}
