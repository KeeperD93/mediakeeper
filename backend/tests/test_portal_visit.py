"""What a visit to the portal leaves behind, and that the page opens whether or not it is saved."""
import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from constants.leaderboard import LeaderboardPeriod
from models.portal.event import MKNotification
from models.portal.profile import UserProfile
from models.portal.xp_boost import XpBoostEvent
from models.portal.xp_ledger import XpLedger
from services.portal.admin_users_feed import list_user_xp_ledger
from services.portal.daily_digest_account import xp_yesterday
from services.portal.profile_stats_ranking import compute_leaderboard_only
from services.portal.xp import XP_TABLE, _grants
from tests._portal_profile_helpers import PORTAL_COOKIE, make_portal_user, portal_token
from tests._postgres_database import needs_postgres
from tests._signin_media_server_helpers import accepted, media_server, sign_in
from tests.test_notification_locks import locks_taken

ME = "/api/portal/auth/me"
pytestmark = pytest.mark.asyncio


@pytest.fixture
async def alice(client, db_session):
    user, _ = await make_portal_user(db_session, username="alice", display_name="Alice")
    client.cookies.set(PORTAL_COOKIE, portal_token("alice"))
    return user


@pytest.fixture
def busy_once(monkeypatch):
    """The next save fails, once it was sent to the database or before."""
    def arrange(at: str) -> list[bool]:
        real, played = AsyncSession.commit, []

        async def commit(self):
            if played:
                return await real(self)
            if at == "flush":
                await self.flush()
            played.append(True)
            raise OperationalError("UPDATE user_profiles", {}, Exception("database is locked"))

        monkeypatch.setattr(AsyncSession, "commit", commit)
        return played
    return arrange


@pytest.mark.parametrize("at", ["commit", "flush"])
async def test_the_portal_opens_when_the_visit_cannot_be_saved(client, db_session, alice, busy_once, at):
    whole = (await client.get(ME)).json()
    # Long enough ago for the next visit to be written.
    await db_session.execute(update(UserProfile).values(last_seen_at=datetime.now(UTC) - timedelta(hours=1)))
    await db_session.commit()
    played = busy_once(at)

    answer = await client.get(ME)

    assert played == [True]
    assert (answer.status_code, answer.json()) == (200, whole)


# The XP of the day


async def _earned(db_session, user_id: int) -> tuple[int, list[str]]:
    """The XP of the profile, and the day of each visit that gave some."""
    xp = await db_session.scalar(select(UserProfile.xp).where(UserProfile.user_id == user_id))
    days = await db_session.scalars(select(XpLedger.reference).where(XpLedger.action == "daily_login"))
    return xp, sorted(days)


async def test_the_first_visit_of_the_day_gives_its_xp_and_shows_it(client, db_session, alice):
    """Whoever stays signed in for weeks earns it like whoever signs in every day."""
    first = (await client.get(ME)).json()["profile"]["xp"]
    with locks_taken(db_session) as locked:
        again = (await client.get(ME)).json()["profile"]["xp"]

    today = datetime.now(UTC).strftime("%Y-%m-%d")
    assert first == again == XP_TABLE["daily_login"]
    assert await _earned(db_session, alice.id) == (first, [f"{today}@UTC"])
    # The other visits only read.
    assert locked == []


async def test_the_ten_xp_of_a_visit_show_everywhere_and_ring_no_bell(client, db_session, alice):
    assert (await client.get(ME)).json()["profile"]["xp"] == 10

    # Read from the row itself, should midnight pass in between.
    visited = await db_session.scalar(select(XpLedger.created_at))
    tomorrow = visited.replace(tzinfo=UTC) + timedelta(days=1)
    assert await xp_yesterday(db_session, alice.id, now=tomorrow, zone=UTC) == 10
    board = await compute_leaderboard_only(db_session, period=LeaderboardPeriod.ALL)
    assert [(row["user_id"], row["period_xp"]) for row in board["items"]] == [(alice.id, 10)]
    history = (await list_user_xp_ledger(db_session, alice.id))["items"]
    assert [(row["action"], row["xp"]) for row in history] == [("daily_login", 10)]
    assert (await db_session.scalars(select(MKNotification.id))).all() == []


async def test_a_bonus_multiplies_the_xp_of_the_visit(client, db_session, alice):
    now = datetime.now(UTC)
    db_session.add(XpBoostEvent(
        name="Test bonus", multiplier=2.5, action_filter="daily_login", enabled=True,
        starts_at=now - timedelta(days=1), ends_at=now + timedelta(days=1),
    ))
    await db_session.commit()

    assert (await client.get(ME)).json()["profile"]["xp"] == 25


async def test_the_next_day_gives_it_again(client, db_session, alice, monkeypatch):
    await client.get(ME)

    class Tomorrow(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.now(tz) + timedelta(days=1)

    monkeypatch.setattr(_grants, "datetime", Tomorrow)
    assert (await client.get(ME)).json()["profile"]["xp"] == 2 * XP_TABLE["daily_login"]
    assert len((await _earned(db_session, alice.id))[1]) == 2


async def test_signing_in_then_visiting_gives_it_once(client, db_session, alice):
    with media_server(accepted("alice", "emby-alice")):
        assert (await sign_in(client, "alice", "any")).status_code == 200
    await client.get(ME)
    assert (await _earned(db_session, alice.id))[0] == XP_TABLE["daily_login"]


async def test_the_xp_a_visit_could_not_save_comes_with_the_next(client, db_session, alice, monkeypatch):
    async def fails(*_args, **_kwargs):
        raise OperationalError("INSERT INTO xp_ledger", {}, Exception("database is locked"))

    with monkeypatch.context() as broken:
        broken.setattr(_grants, "_credit_locked", fails)
        answer = await client.get(ME)
        assert (answer.status_code, answer.json()["profile"]["xp"]) == (200, 0)

    assert (await client.get(ME)).json()["profile"]["xp"] == XP_TABLE["daily_login"]


@needs_postgres
async def test_two_first_visits_at_once_give_it_once(client, db_session, alice):
    async with asyncio.timeout(30):
        answers = await asyncio.gather(*(client.get(ME) for _ in range(4)))
    assert {answer.status_code for answer in answers} == {200}
    assert (await _earned(db_session, alice.id))[0] == XP_TABLE["daily_login"]
