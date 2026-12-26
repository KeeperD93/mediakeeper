"""The trophy of the polls, for whoever only comes and votes. Nothing shows as a poll that hides the names
is answered, nor as it ends: it comes with the first visit of a day, which asks for that one alone."""
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from models.portal.achievement import UserAchievement
from models.portal.xp_ledger import XpLedger
from services.portal import achievements
from services.portal.achievements_seed import seed_achievements
from tests._polls_helpers import add_poll, answered, ended, signed_in
from tests._portal_profile_helpers import make_portal_user

ME = "/api/portal/auth/me"
pytestmark = pytest.mark.asyncio


@pytest.fixture(autouse=True)
async def alice(client, db_session, monkeypatch) -> int:
    # What follows a visit has a session of its own.
    monkeypatch.setattr("core.database.AsyncSessionLocal", lambda: AsyncSession(db_session.bind, expire_on_commit=False))
    await seed_achievements(db_session)
    user, _ = await make_portal_user(db_session, username="alice")
    signed_in(client, "alice")
    return user.id


async def _trophies(db_session) -> list[str]:
    return list(await db_session.scalars(select(UserAchievement.achievement_id).where(UserAchievement.unlocked.is_(True))))


async def test_whoever_only_votes_gets_it_at_the_first_visit_of_the_next_day(client, db_session):
    poll_id = await add_poll(db_session)
    await client.get(ME)
    await answered(client, "alice", poll_id, [0])
    assert await ended(db_session, poll_id) == 1
    await client.get(ME)
    assert await _trophies(db_session) == []

    yesterday = {"created_at": datetime.now(UTC) - timedelta(days=1), "reference": "the day before"}
    await db_session.execute(update(XpLedger).where(XpLedger.action == "daily_login").values(yesterday))
    await db_session.commit()
    await client.get(ME)
    assert await _trophies(db_session) == ["voter_1"]


async def test_a_visit_looks_for_no_other_trophy(client, monkeypatch, alice):
    looked, load = [], achievements.load_player

    async def listening(db, user_id, keys):
        looked.append((user_id, list(keys)))
        return await load(db, user_id, keys)

    monkeypatch.setattr(achievements, "load_player", listening)
    for _ in range(2):  # the second one of the day looks for nothing
        assert (await client.get(ME)).status_code == 200
    assert looked == [(alice, ["polls_answered"])]
