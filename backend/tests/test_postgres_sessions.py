"""Sign-ins, sign-outs and revocations at the same moment, each on a connection of its own.

Only PostgreSQL makes one wait for the other: what one of them does before the other commits is
played in ``test_signin_meanwhile`` for every kind of change.
"""
import asyncio
import re
from datetime import UTC, datetime

import httpx
import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.ext.asyncio import AsyncSession

from api.auth._media_server import SIGN_INS_AT_ONCE
from core.security import hash_password
from models.closed_session import ClosedSession
from models.portal.profile import UserProfile
from models.user import User
from services import security_admin
from services.auth_sessions import (
    close_sessions,
    hold_portal_session,
    issue_session,
    revoke_sessions,
)
from services.portal.admin_users_security import force_logout
from services.portal.emby_auth import authenticate_emby_user
from services.portal.push._store import ready_devices, save_device
from services.security import create_block
from tests._portal_profile_helpers import make_portal_user
from tests._postgres_database import needs_postgres
from tests._session_tokens import session_token
from tests._signin_media_server_helpers import (
    ADMIN_PASSWORD,
    accepted,
    add_member,
    media_server,
    sign_in,
)
from tests.conftest import BACKEND_ROOT
from tests.test_postgres_concurrency import _at_once, _somebody_waits
from tests.test_signin_slow_media_server import device_at

pytestmark = needs_postgres

ME = "/api/portal/auth/me"


async def _account(db, username: str) -> User:
    return await db.scalar(select(User).where(User.username == username))


@pytest.mark.parametrize("new_password", [True, False], ids=["a new password", "a forced sign-out"])
async def test_a_sign_in_waits_for_a_revocation_not_written_yet(client, admin_user, db_session, new_password):
    """It is dated before this sign-in, which read the account as it was: neither the date nor
    the password it knows would tell."""
    async with asyncio.timeout(30), AsyncSession(db_session.bind, expire_on_commit=False) as owner:
        account = await _account(owner, "admin")
        await revoke_sessions(owner, account)
        if new_password:
            account.hashed_password = hash_password("Another-Synthetic-9!")
        await owner.flush()

        signing_in = asyncio.create_task(sign_in(client, "admin", ADMIN_PASSWORD))
        await _somebody_waits(owner)
        assert not signing_in.done()
        await owner.commit()
        answer: httpx.Response = await signing_in

    assert (answer.status_code, answer.json()["detail"]) == (401, "invalid_credentials")
    assert not answer.cookies.keys() & {"mk_token", "rq_token"}
    # Nothing holds the account afterwards.
    assert (await sign_in(client, "admin", ADMIN_PASSWORD)).status_code == (401 if new_password else 200)


async def test_a_revocation_waits_for_the_sign_in_it_closes(client, db_session):
    """Dated only once the account is its own, it comes after that sign-in."""
    alice, _ = await make_portal_user(db_session, username="alice")
    async with asyncio.timeout(30), AsyncSession(db_session.bind, expire_on_commit=False) as phone:
        session = await issue_session(phone, await _account(phone, "alice"), datetime.now(UTC), remember=True)

        async def signed_out_by_an_admin():
            async with AsyncSession(db_session.bind, expire_on_commit=False) as db:
                profile = await db.scalar(select(UserProfile).where(UserProfile.user_id == alice.id))
                return await force_logout(db, profile, await _account(db, "alice"), admin_user_id=None)

        signing_out = asyncio.create_task(signed_out_by_an_admin())
        await _somebody_waits(phone)
        await phone.commit()
        assert (await signing_out)["ok"] is True

    client.cookies.set("rq_token", session_token("alice", "portal", **{key: session[key] for key in ("sid", "iat", "remember", "exp")}))
    refused = await client.get(ME)
    assert (refused.status_code, refused.json()["detail"]) == (401, "session_revoked")


_BOX = {"endpoint": "https://push.example.net/phone", "p256dh": "k", "auth": "a"}


async def test_a_sign_out_waits_for_the_phone_being_saved_and_silences_it(db_session):
    alice, _ = await make_portal_user(db_session, username="alice")
    async with asyncio.timeout(30), AsyncSession(db_session.bind, expire_on_commit=False) as phone:
        await hold_portal_session(phone, await phone.scalar(select(UserProfile)))
        await save_device(phone, alice.id, **_BOX, label=None)

        async def signed_out():
            async with AsyncSession(db_session.bind, expire_on_commit=False) as db:
                await revoke_sessions(db, await _account(db, "alice"))
                await db.commit()

        signing_out = asyncio.create_task(signed_out())
        await _somebody_waits(phone)
        await phone.commit()
        await signing_out
        assert await ready_devices(phone, [alice.id]) == {}
        assert await ready_devices(phone, [alice.id], signed_out=True)


@pytest.mark.parametrize(("path", "box"), [("subscribe", _BOX), ("release", {"endpoint": _BOX["endpoint"]})])
async def test_a_phone_waits_for_the_sign_out_not_written_yet_and_is_refused(client, db_session, path, box):
    alice, _ = await make_portal_user(db_session, username="alice")
    client.cookies.set("rq_token", session_token("alice", "portal"))
    async with asyncio.timeout(30), AsyncSession(db_session.bind, expire_on_commit=False) as owner:
        await save_device(owner, alice.id, **_BOX, label=None)
        await owner.commit()
        await revoke_sessions(owner, await _account(owner, "alice"))
        await owner.flush()

        asking = asyncio.create_task(client.post(f"/api/portal/push/{path}", json=box))
        await _somebody_waits(owner)
        await owner.commit()
        answer: httpx.Response = await asking
        assert (answer.status_code, answer.json()["detail"]) == (401, "session_revoked")
        assert await ready_devices(owner, [alice.id]) == {}


async def test_one_sign_in_closed_several_times_at_once_is_closed_once(db_session):
    tokens = [session_token("alice", "portal", sid=sid) for sid in ("one", "two")]

    async def closes(db, these):
        await close_sessions(db, *these)
        await db.commit()

    await _at_once(db_session, closes, tokens, tokens[::-1], tokens, tokens[::-1])

    assert set(await db_session.scalars(select(ClosedSession.sid))) == {"one", "two"}


async def test_everything_that_touches_an_account_at_once_ends(db_session):
    """Its first sign-ins, which write its link, with administrators signing it out: in
    different orders, PostgreSQL would cancel one of them."""
    alice, _ = await make_portal_user(db_session, username="alice", emby_user_id=None)

    async def signs_in(db):
        try:
            return await authenticate_emby_user(db, "alice", "any")
        except Exception as exc:
            # Refused for what came meanwhile, never cancelled.
            assert getattr(exc, "detail", None) == "invalid_credentials", exc

    async def signs_out(db):
        profile = await db.scalar(select(UserProfile).where(UserProfile.user_id == alice.id))
        await force_logout(db, profile, await _account(db, "alice"), admin_user_id=None)

    with media_server(accepted("alice", "emby-alice")):
        for _ in range(5):
            await _at_once(db_session, lambda db, act: act(db), *[signs_in, signs_out] * 4)


async def test_twenty_first_sign_ins_wait_for_the_media_server_without_the_database(client, db_session):
    """Fifteen connections for everybody: a member already there goes on reading, then all
    twenty enter at once, each writing their link."""
    names = [f"member-{number}" for number in range(20)]
    for name in names:
        await add_member(db_session, name)
    await make_portal_user(db_session, username="alice")
    asked, everyone_asked, answers = [], asyncio.Event(), asyncio.Event()

    async def takes_its_time(_url, json, **_):
        asked.append(json["Username"])
        if len(asked) == SIGN_INS_AT_ONCE:
            everyone_asked.set()
        await answers.wait()
        return accepted(json["Username"], f"emby-{json['Username']}")

    async def signs_in(number: int, name: str) -> int:
        async with device_at(number) as device:
            return (await sign_in(device, name, "any")).status_code

    with media_server(raises=takes_its_time):
        async with asyncio.timeout(60):
            waiting = [asyncio.create_task(signs_in(number, name)) for number, name in enumerate(names, 1)]
            try:
                async with asyncio.timeout(10):
                    await everyone_asked.wait()
                async with asyncio.timeout(5), device_at(100, cookies={"rq_token": session_token("alice", "portal")}) as alice:
                    pages = [(await alice.get(page)).status_code for page in (ME, "/api/portal/notifications/count")]
            finally:
                answers.set()
                ended = await asyncio.gather(*waiting, return_exceptions=True)

    assert pages == [200, 200]
    assert ended == [200] * 20
    linked = await db_session.execute(select(User.username, UserProfile.emby_user_id).join(UserProfile, UserProfile.user_id == User.id))
    assert {name: link for name, link in linked if name in names} == {name: f"emby-{name}" for name in names}


async def test_a_burst_of_tries_on_one_name_stops_at_its_block(client, db_session):
    """Sent together, all before the first is counted. The right password among them, and it
    is told what the others are."""
    await add_member(db_session, "alice", emby_id="emby-alice")
    judged = []

    async def judges(_url, json, **_):
        judged.append(json["Pw"])
        await asyncio.sleep(0.05)
        return accepted("alice", "emby-alice") if json["Pw"] == "guess-60" else httpx.Response(401)

    async def tries(number: int) -> int:
        async with device_at(number) as device:
            return (await sign_in(device, "alice", f"guess-{number}")).status_code

    with media_server(raises=judges):
        async with asyncio.timeout(60):
            told = await asyncio.gather(*map(tries, range(1, 61)))

    # The first fifteen, and at most the two that came in before a third was counted.
    assert len(judged) <= 17
    assert set(told) == {401, 429}
    assert told.count(429) >= 60 - len(judged)


async def _administrator(db_session, monkeypatch, name: str) -> User:
    """Who never opened the portal: no session of theirs there for a block to date."""
    monkeypatch.setenv("MK_ADMIN_USERS", f"admin,{name}")
    db_session.add(User(username=name, hashed_password=hash_password(ADMIN_PASSWORD), is_active=True, must_change_password=False))
    await db_session.commit()
    return await _account(db_session, name)


async def _enters_the_portal(number: int, name: str) -> httpx.Response:
    """From the dashboard."""
    csrf = "pytest-csrf-token-padded-to-pass-allowlist"
    cookies = {"mk_token": session_token(name, "admin"), "mk_csrf": csrf}
    async with device_at(number, cookies=cookies, headers={"X-CSRF-Token": csrf}) as office:
        return await office.post("/api/portal/admin/requests/enter")


async def test_the_portal_waits_for_the_block_of_a_name_being_set(client, admin_user, db_session, monkeypatch):
    """Not written yet, the block could not be seen, and it dates nothing on somebody who never
    came: whoever entered meanwhile would stay."""
    await _administrator(db_session, monkeypatch, "alice")
    entering, real = [], security_admin._sign_out

    async def signs_out_then_waits(db, *args, **kwargs):
        await real(db, *args, **kwargs)
        entering.append(asyncio.create_task(_enters_the_portal(1, "alice")))
        await _somebody_waits(db)

    monkeypatch.setattr(security_admin, "_sign_out", signs_out_then_waits)
    async with asyncio.timeout(30), AsyncSession(db_session.bind, expire_on_commit=False) as owner:
        await create_block(owner, admin_id=admin_user.id, ip=None, username="alice", scope="portal", permanent=True)
        refused = await entering[0]
    assert (refused.status_code, refused.json()["detail"], dict(refused.cookies)) == (401, "login_blocked", {})


async def test_a_block_and_an_entrance_at_the_same_moment_leave_the_portal_shut(client, admin_user, db_session, monkeypatch):
    """Whichever comes first: what was given before the block is closed by it."""
    for number in range(1, 11):
        name = f"office-{number}"
        await _administrator(db_session, monkeypatch, name)

        async def blocks(name=name):
            async with AsyncSession(db_session.bind, expire_on_commit=False) as owner:
                await create_block(owner, admin_id=admin_user.id, ip=None, username=name, scope="portal", permanent=True)

        async with asyncio.timeout(30):
            entered, _ = await asyncio.gather(_enters_the_portal(number, name), blocks())
        assert entered.status_code in (200, 401)
        async with device_at(number + 100, cookies=dict(entered.cookies)) as kept:
            assert (await kept.get(ME)).status_code == 401


async def test_a_sign_out_wins_over_a_renewal_at_the_same_moment(client, admin_user, db_session):
    """Whichever comes first, what is renewed is the sign-in that was closed."""
    copy = session_token("admin", "admin", lasts=60)
    client.cookies.set("mk_token", copy)

    async with asyncio.timeout(30):
        renewed, signed_out = await asyncio.gather(client.get("/api/auth/me"), client.post("/api/auth/logout"))

    assert signed_out.status_code == 200
    for token in filter(None, (copy, renewed.cookies.get("mk_token"))):
        client.cookies.clear()
        client.cookies.set("mk_token", token)
        assert (await client.get("/api/auth/me")).status_code == 401


def _sql_of_the_restore_guide(*, in_a_step: bool) -> str:
    """The lines it gives to ``psql``: those of a numbered step, or those that stand alone."""
    guide = (BACKEND_ROOT.parent / "docs/operations/backup-restore.md").read_text(encoding="utf-8")
    margin = " +" if in_a_step else ""
    [command] = re.findall(rf"^{margin}docker exec -i mediakeeper psql [^\n]*<<'SQL'\n(.*?)\n{margin}SQL$", guide, flags=re.S | re.M)
    return command


async def test_the_erasure_of_the_restore_guide_wants_real_numbers(db_session):
    """Pasted as it is written, it would otherwise erase whoever bears the numbers of the example."""
    await make_portal_user(db_session, username="alice")
    bob = (await make_portal_user(db_session, username="bob"))[0].id
    command = _sql_of_the_restore_guide(in_a_step=True)
    with pytest.raises(ProgrammingError):
        await db_session.execute(text(command))
    await db_session.rollback()

    await db_session.execute(text(command.replace("<number>, <number>", str(bob))))

    asked = await db_session.scalars(select(User.id).where(User.pending_deletion_at.is_not(None)))
    assert asked.all() == [bob]


async def test_the_command_of_the_restore_guide_signs_everyone_out(client, db_session):
    """Copied by hand from the guide, it has to work as it is written there. An account nobody
    ever let in keeps no date: the sign-in page would tell its password is right."""
    await make_portal_user(db_session, username="alice")
    never_let_in = await add_member(db_session, "bob", active=True, account_active=False)
    client.cookies.set("rq_token", session_token("alice", "portal"))
    assert (await client.get(ME)).status_code == 200

    for statement in _sql_of_the_restore_guide(in_a_step=False).split(";"):
        if statement.strip():
            await db_session.execute(text(statement))
    await db_session.commit()

    refused = await client.get(ME)
    assert (refused.status_code, refused.json()["detail"]) == (401, "session_revoked")
    dated = select(UserProfile.tokens_invalidated_at).where(UserProfile.user_id == never_let_in.id)
    assert await db_session.scalar(dated) is None
