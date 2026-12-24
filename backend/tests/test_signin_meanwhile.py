"""Something closes the sessions of an account while somebody signs in to it: that sign-in does
not survive it. The same with two sessions that wait for each other: ``test_postgres_sessions``."""
import ast
import time
from functools import partial

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from api.auth import login, profile
from core.security import decode_access_token, hash_password
from models.portal.profile import UserProfile
from models.user import User
from scripts import reset_admin
from services.auth_sessions import revoke_sessions
from services.portal import emby_auth
from services.portal.admin_users_actions import set_account_active
from services.portal.admin_users_lifecycle import restore_user, soft_delete_user
from services.portal.admin_users_security import force_logout, reset_local_password
from tests._session_tokens import session_token
from tests._signin_media_server_helpers import (
    ADMIN_PASSWORD,
    accepted,
    add_member,
    media_server,
    sign_in,
)
from tests.conftest import BACKEND_ROOT
from tests.test_notification_locks import ACCOUNT, locks_taken

NEW_PASSWORD = "Another-Synthetic-9!"
PROFILE = "user_profiles, its key shared"
pytestmark = pytest.mark.asyncio


async def _with_its_profile(db, user_id: int) -> tuple[UserProfile, User]:
    row = await db.execute(
        select(UserProfile, User).join(User, User.id == UserProfile.user_id).where(User.id == user_id)
    )
    return row.one()


async def _new_password(db, user_id):
    user = await db.get(User, user_id)
    await revoke_sessions(db, user)
    user.hashed_password = hash_password(NEW_PASSWORD)
    await db.commit()


def _by_an_admin(act, **more):
    async def change(db, user_id):
        await act(db, *await _with_its_profile(db, user_id), admin_user_id=None, **more)
    return change


_signed_out = _by_an_admin(force_logout)
_switched_off = _by_an_admin(set_account_active, active=False)
_deleted = _by_an_admin(soft_delete_user)


async def _gone(db, user_id):
    await db.delete(await db.get(User, user_id))
    await db.commit()


@pytest.fixture
def just_before(db_session, monkeypatch):
    """Do something to an account, in a session of its own, just before this step of a request."""
    def arrange(module, step: str, act, user_id: int):
        real = getattr(module, step)

        async def after_it(*args, **kwargs):
            async with AsyncSession(db_session.bind, expire_on_commit=False) as other:
                await act(other, user_id)
            return await real(*args, **kwargs)

        monkeypatch.setattr(module, step, after_it)
    return arrange


@pytest.mark.parametrize("happens", [_new_password, _signed_out, _switched_off, _gone])
@pytest.mark.parametrize("route", ["login", "portal-login"])
async def test_an_admin_does_not_enter_past_what_closes_their_sessions(
    client, admin_user, db_session, just_before, route, happens,
):
    db_session.add(UserProfile(user_id=admin_user.id, display_name="Admin", role="admin", source="local", account_active=True))
    await db_session.commit()
    just_before(login, "issue_session", happens, admin_user.id)

    answer = await client.post(f"/api/auth/{route}", json={"username": "admin", "password": ADMIN_PASSWORD})

    assert (answer.status_code, answer.json()["detail"]) == (401, "invalid_credentials")
    assert not answer.cookies.keys() & {"mk_token", "rq_token"}


@pytest.mark.parametrize("happens", [_signed_out, _switched_off, _deleted])
async def test_a_member_does_not_enter_past_what_closes_their_sessions(client, db_session, just_before, happens):
    member = await add_member(db_session, emby_id="emby-id-a")
    just_before(emby_auth, "hold_link", happens, member.id)

    with media_server(accepted()):
        answer = await sign_in(client, password="any")

    assert (answer.status_code, answer.json()["detail"]) == (401, "invalid_credentials")
    assert "rq_token" not in answer.cookies


async def test_a_member_erased_at_the_last_moment_is_refused_like_any_other(client, db_session, just_before):
    member = await add_member(db_session, emby_id="emby-id-a")
    just_before(emby_auth, "hold_link", _gone, member.id)

    with media_server(accepted()):
        answer = await sign_in(client, password="any")

    assert (answer.status_code, answer.json()["detail"]) == (403, "account_not_linked")
    assert "rq_token" not in answer.cookies


@pytest.mark.parametrize("route", ["login", "portal-login", "member"])
async def test_a_session_is_dated_before_the_account_is_read(client, admin_user, db_session, monkeypatch, route):
    """Whatever closes the sessions of the account from then on is dated later, and closes it."""
    read_at = []

    def noted(module, name):
        real = getattr(module, name)

        async def call(*args, **kwargs):
            read_at.append(time.time())
            return await real(*args, **kwargs)
        monkeypatch.setattr(module, name, call)

    if route == "member":
        await add_member(db_session, emby_id="emby-id-a")
        noted(emby_auth, "_imported_account")
        with media_server(accepted()):
            answer = await sign_in(client, password="any")
    else:
        noted(login, "account_named")
        answer = await client.post(f"/api/auth/{route}", json={"username": "admin", "password": ADMIN_PASSWORD})

    token = answer.cookies.get("mk_token") or answer.cookies["rq_token"]
    assert decode_access_token(token)["iat"] <= read_at[0]


async def test_of_two_password_changes_at_once_the_second_is_refused(client, admin_user, just_before):
    """Both knew the former password: whoever comes second no longer does."""
    just_before(profile, "lock_account", _new_password, admin_user.id)
    client.cookies.set("mk_token", session_token("admin", "admin"))
    answer = await client.post("/api/auth/change-password", json={
        "current_password": ADMIN_PASSWORD, "new_password": "BrandNewPassw0rd!", "confirm_password": "BrandNewPassw0rd!",
    })

    assert (answer.status_code, answer.json()["detail"]) == (401, "session_revoked")
    assert "mk_token" not in answer.cookies
    assert (await sign_in(client, "admin", NEW_PASSWORD)).status_code == 200


async def test_a_sign_in_holds_the_account_and_never_its_profile(client, admin_user, db_session):
    """A recalculation may hold a profile for long, and every sign-in of the media server
    would wait with this one."""
    await add_member(db_session, emby_id="emby-id-a")
    with media_server(accepted()), locks_taken(db_session) as locked:
        assert (await sign_in(client, password="any")).status_code == 200
        assert (await sign_in(client, "admin", ADMIN_PASSWORD)).status_code == 200
    # The administrator's twice: for the session, then for what may shut the portal to them.
    assert [table for table in locked if table != "user_profiles"].count(ACCOUNT) == 3
    assert PROFILE not in locked


@pytest.mark.parametrize("change", [
    _signed_out, _switched_off, _deleted,
    _by_an_admin(set_account_active, active=True), _by_an_admin(reset_local_password),
], ids=["sign-out", "switch-off", "deletion", "switch-on", "new password"])
async def test_whatever_changes_an_account_takes_its_profile_first(db_session, change):
    """In another order, two of them would each wait for the other."""
    member = await add_member(db_session, source="local")
    with locks_taken(db_session) as locked:
        await change(db_session, member.id)
    assert locked[:2] == [PROFILE, ACCOUNT]


async def test_an_account_restored_is_held_like_the_others(db_session):
    member = await add_member(db_session, source="local")
    await _deleted(db_session, member.id)
    with locks_taken(db_session) as locked:
        await _by_an_admin(restore_user)(db_session, member.id)
    assert locked[:2] == [PROFILE, ACCOUNT]


async def test_the_recovery_script_closes_both_sides(client, admin_user, db_session):
    db_session.add(UserProfile(user_id=admin_user.id, display_name="Admin", role="admin", account_active=True))
    await db_session.commit()
    token = session_token("admin", "portal")

    in_the_test = partial(AsyncSession, db_session.bind, expire_on_commit=False)
    assert await reset_admin._reset("admin", session_factory=in_the_test) == 0

    client.cookies.set("rq_token", token)
    assert (await client.get("/api/portal/auth/me")).status_code == 401


async def test_only_one_place_closes_the_sessions_of_an_account():
    """Written elsewhere, the date would not wait for a sign-in in progress."""
    written = []
    for folder in ("api", "services", "scripts", "core"):
        for file in (BACKEND_ROOT / folder).rglob("*.py"):
            for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
                targets = node.targets if isinstance(node, ast.Assign) else []
                named = [t.attr for t in targets if isinstance(t, ast.Attribute)]
                named += [k.arg for k in node.keywords] if isinstance(node, ast.Call) else []
                if "tokens_invalidated_at" in named:
                    written.append(file.relative_to(BACKEND_ROOT).as_posix())
    assert set(written) == {"services/auth_sessions.py"}
