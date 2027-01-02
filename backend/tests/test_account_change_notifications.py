"""What an account hears when its password changes or its name is reset, and that
neither action ever fails over it."""
import pytest

from constants.notifications import NOTIF_DISPLAY_NAME_RESET, NOTIF_PASSWORD_CHANGED
from core.security import verify_password
from models.portal.profile import UserProfile
from models.user import User
from services.portal import notifications as notifs
from services.portal.admin_users_security import (
    reset_display_name,
    reset_local_password,
)
from tests._detached_notices_helpers import told
from tests._portal_profile_helpers import make_portal_user

NEW_PASSWORD = "Synthetic-Pass-42!"
CHANGE = {
    "current_password": "TestPassword123!",
    "new_password": NEW_PASSWORD,
    "confirm_password": NEW_PASSWORD,
}


def _break_the_bell(monkeypatch) -> None:
    async def refuses(*_args, **_kwargs):
        raise RuntimeError("synthetic failure")

    monkeypatch.setattr(notifs, "create", refuses)


@pytest.mark.asyncio
async def test_a_changed_password_is_told_without_a_word_of_it(authed_client, db_session, admin_user):
    response = await authed_client.post("/api/auth/change-password", json=CHANGE)

    assert response.status_code == 200, response.text
    rows = await told(db_session, NOTIF_PASSWORD_CHANGED)
    assert [(n.user_id, n.payload) for n in rows] == [(admin_user.id, {})]


@pytest.mark.asyncio
async def test_a_refused_change_tells_nothing(authed_client, db_session, admin_user):
    response = await authed_client.post(
        "/api/auth/change-password", json=CHANGE | {"current_password": "Wrong-Synthetic-1!"},
    )

    assert response.status_code == 400
    assert await told(db_session, NOTIF_PASSWORD_CHANGED) == []


@pytest.mark.asyncio
async def test_the_password_changes_even_when_the_bell_breaks(
    authed_client, db_session, admin_user, monkeypatch, caplog
):
    _break_the_bell(monkeypatch)

    response = await authed_client.post("/api/auth/change-password", json=CHANGE)

    assert response.status_code == 200, response.text
    user = await db_session.get(User, admin_user.id, populate_existing=True)
    assert verify_password(NEW_PASSWORD, user.hashed_password)
    # Logged in plain words: which secret changed is nobody's business there.
    assert "The news of an account change could not be written: synthetic failure" in caplog.text
    assert NOTIF_PASSWORD_CHANGED not in caplog.text


@pytest.mark.asyncio
async def test_a_password_the_administrator_resets_is_told_to_its_owner(db_session, admin_user, monkeypatch):
    # Only the accounts of the backoffice have a password that opens something.
    monkeypatch.setenv("MK_ADMIN_USERS", "admin,alice")
    user, profile = await make_portal_user(db_session, username="alice", emby_user_id=None)
    profile.source = "local"

    result = await reset_local_password(db_session, profile, user, admin_user_id=admin_user.id)

    rows = await told(db_session, NOTIF_PASSWORD_CHANGED)
    assert [n.user_id for n in rows] == [user.id]
    assert result["password"] not in str(rows[0].payload)


@pytest.mark.asyncio
async def test_a_reset_name_is_told_once_however_often_it_is_reset(db_session, admin_user):
    user, profile = await make_portal_user(db_session, username="alice", display_name="Alice")

    for _ in range(2):
        assert (await reset_display_name(db_session, profile, admin_user_id=admin_user.id))["ok"]
    assert [n.user_id for n in await told(db_session, NOTIF_DISPLAY_NAME_RESET)] == [user.id]

    # A name picked since makes the next reset news again.
    profile.display_name_must_set = False
    await db_session.commit()
    await reset_display_name(db_session, profile, admin_user_id=admin_user.id)
    assert len(await told(db_session, NOTIF_DISPLAY_NAME_RESET)) == 2


@pytest.mark.asyncio
async def test_an_administrator_resetting_their_own_name_is_told_nothing(db_session):
    user, profile = await make_portal_user(db_session, username="alice", role="admin")

    await reset_display_name(db_session, profile, admin_user_id=user.id)

    assert await told(db_session, NOTIF_DISPLAY_NAME_RESET) == []


@pytest.mark.asyncio
async def test_the_name_is_reset_even_when_the_bell_breaks(db_session, admin_user, monkeypatch):
    user, profile = await make_portal_user(db_session, username="alice", display_name="Alice")
    profile_id = profile.id
    _break_the_bell(monkeypatch)

    assert (await reset_display_name(db_session, profile, admin_user_id=admin_user.id))["ok"]

    stored = await db_session.get(UserProfile, profile_id, populate_existing=True)
    assert stored.display_name_must_set is True
