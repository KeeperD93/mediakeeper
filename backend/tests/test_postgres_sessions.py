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
from sqlalchemy.ext.asyncio import AsyncSession

from api.auth._media_server import SIGN_INS_AT_ONCE
from core.security import hash_password
from models.closed_session import ClosedSession
from models.portal.profile import UserProfile
from models.user import User
from services.auth_sessions import close_sessions, issue_session, revoke_sessions
from services.portal.admin_users_security import force_logout
from services.portal.emby_auth import authenticate_emby_user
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


async def test_the_command_of_the_restore_guide_signs_everyone_out(client, db_session):
    """Copied by hand from the guide, it has to work as it is written there. An account nobody
    ever let in keeps no date: the sign-in page would tell its password is right."""
    await make_portal_user(db_session, username="alice")
    never_let_in = await add_member(db_session, "bob", active=True, account_active=False)
    client.cookies.set("rq_token", session_token("alice", "portal"))
    assert (await client.get(ME)).status_code == 200
    guide = (BACKEND_ROOT.parent / "docs/operations/backup-restore.md").read_text(encoding="utf-8")
    [command] = re.findall(r"<<'SQL'\n(.*?)\nSQL\n", guide, flags=re.S)

    for statement in command.split(";"):
        if statement.strip():
            await db_session.execute(text(statement))
    await db_session.commit()

    refused = await client.get(ME)
    assert (refused.status_code, refused.json()["detail"]) == (401, "session_revoked")
    dated = select(UserProfile.tokens_invalidated_at).where(UserProfile.user_id == never_let_in.id)
    assert await db_session.scalar(dated) is None
