"""The month of the request quota is the instance's own, and no month is given twice."""
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from models.portal.request import RequestQuota
from services.instance_time import INSTANCE_TIMEZONE_KEY
from services.portal import requests_quota
from services.portal.requests import create_request, get_user_quota
from services.settings import set_setting
from tests._portal_profile_helpers import make_portal_user

pytestmark = pytest.mark.asyncio

FAR_EAST, FAR_WEST, PARIS, NEW_YORK = (
    "Pacific/Kiritimati", "Pacific/Pago_Pago", "Europe/Paris", "America/New_York",
)
SECOND = timedelta(seconds=1)


def _utc(year: int, month: int, day: int, *clock: int) -> datetime:
    return datetime(year, month, day, *clock, tzinfo=UTC)


@pytest.fixture
async def alice(db_session) -> int:
    return (await make_portal_user(db_session, username="alice"))[0].id


@pytest.fixture
def clock(monkeypatch):
    def at(moment: datetime) -> None:
        class _Frozen(datetime):
            @classmethod
            def now(cls, tz=None):
                return moment

        monkeypatch.setattr(requests_quota, "datetime", _Frozen)
    return at


async def _quota(db, user_id: int, month: str, used: int) -> RequestQuota:
    # Written out: SQLite holds the server-side defaults of these flags as text.
    quota = RequestQuota(
        user_id=user_id, month=month, used=used, max_allowed=5, unlimited=False, auto_approve=False,
    )
    db.add(quota)
    await db.commit()
    return quota


async def _seen(db, user_id: int) -> tuple[str, int]:
    snapshot = await get_user_quota(db, user_id)
    return snapshot["month"], snapshot["used"]


@pytest.mark.parametrize(("zone", "midnight"), [
    (FAR_EAST, _utc(2026, 12, 31, 10)),
    (FAR_WEST, _utc(2027, 1, 1, 11)),
    (PARIS, _utc(2026, 12, 31, 23)),
    (NEW_YORK, _utc(2027, 1, 1, 5)),
    ("UTC", _utc(2027, 1, 1)),
])
async def test_the_quota_starts_over_at_midnight_in_the_zone(db_session, alice, clock, zone, midnight):
    await set_setting(db_session, INSTANCE_TIMEZONE_KEY, zone)
    await _quota(db_session, alice, "2026-12", used=5)

    clock(midnight - SECOND)
    assert await _seen(db_session, alice) == ("2026-12", 5)
    clock(midnight)
    assert await _seen(db_session, alice) == ("2027-01", 0)


async def _asks(db, user_id: int, tmdb_id: int) -> dict:
    return await create_request(
        db, user_id, {"tmdb_id": tmdb_id, "media_type": "movie", "title": "Test Movie"},
    )


async def test_a_request_is_counted_in_the_month_of_the_zone(db_session, alice, clock):
    await set_setting(db_session, INSTANCE_TIMEZONE_KEY, PARIS)
    await _quota(db_session, alice, "2026-12", used=5)
    midnight = _utc(2026, 12, 31, 23)

    clock(midnight - SECOND)
    assert await _asks(db_session, alice, 1) == {"error": "quota_exceeded"}
    clock(midnight)
    assert (await _asks(db_session, alice, 2))["quota"] == {"used": 1, "max": 5}


@pytest.mark.parametrize("zone", [NEW_YORK, FAR_WEST])
async def test_a_month_already_begun_is_not_given_twice(db_session, alice, clock, zone):
    """The former version began January at midnight UTC, when it was still December here; so
    does a zone the administrator moves back. What January has already spent stays spent."""
    await set_setting(db_session, INSTANCE_TIMEZONE_KEY, zone)
    await _quota(db_session, alice, "2027-01", used=4)

    clock(_utc(2027, 1, 1, 1))
    assert await _seen(db_session, alice) == ("2027-01", 4)
    assert (await _asks(db_session, alice, 1))["quota"] == {"used": 5, "max": 5}
    assert await _asks(db_session, alice, 2) == {"error": "quota_exceeded"}
    clock(_utc(2027, 1, 15))
    assert await _seen(db_session, alice) == ("2027-01", 5)
    clock(_utc(2027, 2, 15))
    assert await _seen(db_session, alice) == ("2027-02", 0)


async def test_a_month_begun_nowhere_yet_blocks_nobody(db_session, alice, clock):
    """Written while the server was set ahead: the quota would wait for it, five months long."""
    await _quota(db_session, alice, "2027-06", used=5)

    clock(_utc(2027, 1, 15))
    assert await _seen(db_session, alice) == ("2027-01", 0)


async def test_a_request_sent_while_the_quota_is_read_stays_counted(db_session, alice, clock, monkeypatch):
    """Both see the month over: the page must not set back to zero what the request just counted."""
    await _quota(db_session, alice, "2026-12", used=5)
    clock(_utc(2027, 1, 15))
    zone_of, sent = requests_quota.get_instance_zone, []

    async def sent_meanwhile(db):
        if not sent:
            sent.append(True)
            async with AsyncSession(db.bind, expire_on_commit=False) as other:
                assert (await _asks(other, alice, 1))["quota"] == {"used": 1, "max": 5}
        return await zone_of(db)

    monkeypatch.setattr(requests_quota, "get_instance_zone", sent_meanwhile)

    assert await _seen(db_session, alice) == ("2027-01", 1)
