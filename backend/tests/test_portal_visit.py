"""What a visit to the portal leaves behind, and that the page opens whether or not it is saved."""
import pytest
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from tests._portal_profile_helpers import PORTAL_COOKIE, make_portal_user, portal_token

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
async def test_the_portal_opens_when_the_visit_cannot_be_saved(client, alice, busy_once, at):
    played = busy_once(at)

    answer = await client.get(ME)

    assert played == [True]
    assert answer.status_code == 200
    assert answer.json() == (await client.get(ME)).json()
