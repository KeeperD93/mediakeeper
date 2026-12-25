"""What must not move while days and months follow the clock of the instance: who earns, what is
counted once, and the requests sent while a month begins."""
import asyncio
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from api.portal import top20
from constants.notifications import LEADERBOARD_RECAP_MONTH_SETTING
from models.portal.profile import UserProfile
from models.portal.request import RequestQuota
from models.portal.xp_ledger import XpLedger
from models.user import User
from services.instance_time import INSTANCE_TIMEZONE_KEY
from services.portal import progress_notifications, requests_quota
from services.portal.progress_notifications import announce_month_recap
from services.portal.requests import create_request, get_user_quota
from services.portal.xp import grant_daily_login_xp
from services.settings import set_setting
from tests._portal_profile_helpers import PORTAL_COOKIE, make_portal_user, portal_token
from tests._postgres_database import needs_postgres

pytestmark = pytest.mark.asyncio


@pytest.mark.parametrize("why", ["local", "never linked", "switched off"])
async def test_a_visit_pays_nothing_to_an_account_that_does_not_earn(db_session, why):
    alice = (await make_portal_user(db_session, username="alice"))[0].id
    changes = {
        "local": update(UserProfile).values(source="local"),
        "never linked": update(UserProfile).values(emby_user_id=None),
        "switched off": update(User).values(is_active=False),
    }
    await db_session.execute(changes[why])
    await db_session.commit()

    assert await grant_daily_login_xp(db_session, alice) is None
    assert (await db_session.scalars(select(XpLedger.id))).all() == []


async def test_the_top_20_is_counted_once_within_its_month(client, db_session, monkeypatch):
    """The answer kept bears its month: without it, it would never serve again."""
    await make_portal_user(db_session, username="alice")
    client.cookies.set(PORTAL_COOKIE, portal_token("alice"))
    source = AsyncMock(return_value=None)
    monkeypatch.setattr(top20, "get_active_media_source", source)
    for _ in range(3):
        assert (await client.get("/api/portal/top20")).status_code == 200
    assert source.await_count == 1


async def test_a_request_stays_counted_in_the_first_hours_of_the_first_zone(db_session, monkeypatch):
    """At UTC+14 the month begins ten hours before UTC: no clock is ahead of that one."""
    alice = (await make_portal_user(db_session, username="alice"))[0].id
    await set_setting(db_session, INSTANCE_TIMEZONE_KEY, "Pacific/Kiritimati")
    db_session.add(RequestQuota(
        user_id=alice, month="2026-12", used=5, max_allowed=5, unlimited=False, auto_approve=False,
    ))
    await db_session.commit()
    midnight = datetime(2026, 12, 31, 10, tzinfo=UTC)

    class _Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return midnight + timedelta(minutes=30)
    monkeypatch.setattr(requests_quota, "datetime", _Frozen)

    asked = await create_request(db_session, alice, {"tmdb_id": 1, "media_type": "movie", "title": "Test Movie"})
    assert asked["quota"] == {"used": 1, "max": 5}
    snapshot = await get_user_quota(db_session, alice)
    assert (snapshot["month"], snapshot["used"]) == ("2027-01", 1)


@pytest.mark.parametrize("zone", ["Pacific/Kiritimati", "Asia/Tokyo", "Pacific/Honolulu"])
async def test_a_zone_saved_later_sends_no_recap_again(db_session, monkeypatch, zone):
    class _MidMarch(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 3, 15, 12, tzinfo=UTC).astimezone(tz)
    monkeypatch.setattr(progress_notifications, "datetime", _MidMarch)
    alice = (await make_portal_user(db_session, username="alice"))[0].id
    db_session.add(XpLedger(
        user_id=alice, action="request_created", reference="1", xp=5, created_at=datetime(2026, 2, 20, tzinfo=UTC),
    ))
    await set_setting(db_session, LEADERBOARD_RECAP_MONTH_SETTING, "1999-01")
    assert await announce_month_recap(db_session) == 1

    await set_setting(db_session, INSTANCE_TIMEZONE_KEY, zone)
    await db_session.commit()

    assert await announce_month_recap(db_session) == 0


@needs_postgres
async def test_the_page_holds_the_row_it_sets_back_to_zero(db_session, monkeypatch):
    """A request sent while the page sets the count back to zero waits for its turn, or it is wiped."""
    alice = (await make_portal_user(db_session, username="alice"))[0].id
    db_session.add(RequestQuota(
        user_id=alice, month="2020-01", used=5, max_allowed=5, unlimited=False, auto_approve=False,
    ))
    await db_session.commit()
    begin, sent = requests_quota.begin_month, []

    async def ask() -> dict:
        async with AsyncSession(db_session.bind, expire_on_commit=False) as other:
            return await create_request(other, alice, {"tmdb_id": 1, "media_type": "movie", "title": "Test Movie"})

    async def begin_while_a_request_arrives(db, quota):
        sent.append(asyncio.create_task(ask()))
        await asyncio.sleep(0.5)
        await begin(db, quota)

    monkeypatch.setattr(requests_quota, "begin_month", begin_while_a_request_arrives)
    async with asyncio.timeout(15):
        await get_user_quota(db_session, alice)
        answer = await sent[0]

    used = await db_session.scalar(
        select(RequestQuota.used).where(RequestQuota.user_id == alice).execution_options(populate_existing=True)
    )
    assert (answer["quota"], used) == ({"used": 1, "max": 5}, 1)
