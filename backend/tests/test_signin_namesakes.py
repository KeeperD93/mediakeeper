"""A media-server user never enters an account that is not linked to them, even under its
name: they are told so once their password is accepted, and the collector opens no way round.
An account that never was anybody's opens to the user who bears its name, once."""
from datetime import UTC, datetime
from unittest.mock import AsyncMock

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.rate_limit import limiter
from models.portal.audit import AdminAuditLog
from models.portal.profile import UserProfile
from models.security import SecurityBlock
from services.portal import (
    admin_users_expiration,
    emby_auth,
    emby_links,
    user_import,
)
from services.portal.admin_users_actions import set_account_active
from services.portal.admin_users_links import link_emby_accounts
from services.portal.emby_auth import AccountNotLinked, authenticate_emby_user
from services.portal.gdpr_erased import _identity_keys
from services.portal.user_import import ensure_user_for_emby_session
from services.settings import set_setting
from tests._signin_media_server_helpers import (
    ACCEPTED,
    ADMIN_PASSWORD,
    accepted,
    add_member,
    failures,
    media_server,
    sign_in,
)

pytestmark = pytest.mark.asyncio

# The user the fake media server authenticates.
THEIR_ID = "emby-id-a"
REFUSED = (403, "account_not_linked")


async def _link(db_session, user) -> str | None:
    return (await db_session.execute(
        select(UserProfile.emby_user_id)
        .where(UserProfile.user_id == user.id)
        .execution_options(populate_existing=True)
    )).scalar_one()


async def _profile(db_session, user) -> UserProfile:
    return (await db_session.execute(
        select(UserProfile).where(UserProfile.user_id == user.id).execution_options(populate_existing=True)
    )).scalar_one()


async def _give_their_id_to(db_session, monkeypatch, user) -> None:
    """What an administrator does from the member's panel."""
    listed = AsyncMock(return_value=[{"Id": THEIR_ID, "Name": "member-a"}])
    monkeypatch.setattr("services.portal.admin_users_links.list_emby_users", listed)
    profile = await _profile(db_session, user)
    assert (await link_emby_accounts(db_session, [(profile.id, THEIR_ID)], admin_user_id=None))["linked"] == 1


async def _erase(db_session, emby_id, name) -> None:
    for key in _identity_keys(emby_id, name):
        await set_setting(db_session, key, "1")


@pytest.mark.parametrize("typed", ["member-a", "MEMBER-A"])
async def test_a_namesake_does_not_enter_an_account_linked_to_somebody_else(db_session, typed):
    owner = await add_member(db_session, "member-a", emby_id="emby-id-owner")

    with media_server(ACCEPTED), pytest.raises(AccountNotLinked):
        await authenticate_emby_user(db_session, typed, "any")

    assert await _link(db_session, owner) == "emby-id-owner"


@pytest.mark.parametrize("left_by_the_former_rule", [None, THEIR_ID])
@pytest.mark.parametrize(("name", "role"), [("admin", "viewer"), ("member-a", "admin")])
async def test_an_administrator_s_local_account_is_never_opened_by_the_media_server(
    db_session, name, role, left_by_the_former_rule,
):
    """Listed in the configuration, or given the role: the name proves nothing."""
    local = await add_member(db_session, name, emby_id=left_by_the_former_rule, source="local", role=role)

    with media_server(accepted(name)), pytest.raises(AccountNotLinked):
        await authenticate_emby_user(db_session, name, "any")

    assert await _link(db_session, local) == left_by_the_former_rule


@pytest.mark.parametrize("written_since", [None, THEIR_ID])
async def test_a_member_s_account_made_by_hand_opens_and_is_an_emby_one_from_then_on(db_session, written_since):
    """Earlier versions called it local, yet only the media-server password ever opened it."""
    await add_member(db_session, "member-a", emby_id=written_since, source="local")

    with media_server(ACCEPTED):
        session = await authenticate_emby_user(db_session, "member-a", "any")

    assert (session["profile"].emby_user_id, session["profile"].source) == (THEIR_ID, "emby")


async def test_the_first_sign_in_that_links_an_account_is_noted_in_its_trail(db_session):
    user = await add_member(db_session, "member-a")

    with media_server(accepted("Member-A")):
        await authenticate_emby_user(db_session, "member-a", "any")
        await authenticate_emby_user(db_session, "member-a", "any")

    row = (await db_session.scalars(select(AdminAuditLog))).one()
    assert (row.target_user_id, row.admin_user_id, row.action, row.payload) == (
        user.id, None, "user.emby_link_changed",
        {"emby_user_id": THEIR_ID, "emby_username": "Member-A", "replaced": False},
    )


@pytest.mark.parametrize("named", [{"Name": "member-b"}, {}])
async def test_the_name_is_the_one_the_media_server_gives_not_the_one_typed(db_session, named):
    older = await add_member(db_session, "member-a")

    with media_server(httpx.Response(200, json={"User": {"Id": THEIR_ID, **named}})):
        assert await authenticate_emby_user(db_session, "member-a", "any") is None

    assert await _link(db_session, older) is None


@pytest.mark.parametrize(("theirs", "links"), [
    ("member-a", {"member-a": THEIR_ID, "MEMBER-A": None}),
    ("MEMBER-A", {"member-a": None, "MEMBER-A": THEIR_ID}),
    ("Member-A", {"member-a": None, "MEMBER-A": None}),
])
async def test_of_two_accounts_a_capital_apart_only_the_one_spelled_like_them_is_theirs(db_session, theirs, links):
    users = {name: await add_member(db_session, name) for name in links}

    with media_server(accepted(theirs)):
        session = await authenticate_emby_user(db_session, theirs, "any")

    assert (session and session["user"].username) == (theirs if theirs in links else None)
    assert {name: await _link(db_session, user) for name, user in users.items()} == links


@pytest.mark.parametrize(("theirs", "linked"), [("member-a", THEIR_ID), ("MEMBER-A", None), ("Member-A", None)])
async def test_a_play_never_links_a_twin_spelled_otherwise(db_session, theirs, linked):
    """It is credited to the older of the two whoever plays: that proves nothing."""
    older = await add_member(db_session, "member-a")
    twin = await add_member(db_session, "MEMBER-A")

    await ensure_user_for_emby_session(db_session, emby_username=theirs, emby_user_id=THEIR_ID)

    assert (await _link(db_session, older), await _link(db_session, twin)) == (linked, None)


@pytest.mark.parametrize(("names", "theirs", "opens"), [
    (("MEMBER-A", "member-a"), "member-a", "member-a"),
    (("MEMBER-A", "member-a"), "Member-A", None),
    # One account, its accent written as a letter then its mark.
    (("\u00c9lodie", "bob"), "e\u0301lodie", "\u00c9lodie"),
], ids=["as it is", "a guess", "decomposed"])
async def test_accounts_on_one_emby_user_are_told_by_the_name_never_by_a_guess(db_session, names, theirs, opens):
    for name in names:
        await add_member(db_session, name, emby_id=THEIR_ID)

    with media_server(accepted(theirs)):
        session = await authenticate_emby_user(db_session, theirs, "any")

    assert (session and session["user"].username) == opens


@pytest.mark.parametrize("typed", ["member-a", "MEMBER-A", "Member-A"])
async def test_a_linked_member_enters_whatever_the_twin_of_their_name(client, db_session, typed):
    for name, emby_id in (("MEMBER-A", "emby-id-twin"), ("member-a", THEIR_ID)):
        await add_member(db_session, name, emby_id=emby_id)

    with media_server(accepted("Member-A")):
        resp = await sign_in(client, typed, "any")

    assert (resp.status_code, resp.json().get("username")) == (200, "member-a")


async def test_an_account_whose_link_was_taken_away_no_longer_opens_to_a_name(db_session, monkeypatch):
    """It was somebody's: switched on again, it waits for an administrator."""
    left = await add_member(db_session, "member-a", emby_id=THEIR_ID, active=False, switched_off=True)
    await _give_their_id_to(db_session, monkeypatch, await add_member(db_session, "member-b"))
    await set_account_active(db_session, await _profile(db_session, left), left, active=True, admin_user_id=None)
    namesake = accepted("member-a", "emby-id-newcomer")

    await ensure_user_for_emby_session(db_session, emby_username="member-a", emby_user_id="emby-id-newcomer")
    with media_server(namesake), pytest.raises(AccountNotLinked):
        await authenticate_emby_user(db_session, "member-a", "any")

    assert await _link(db_session, left) is None


async def test_a_link_made_during_the_first_sign_in_wins(db_session, monkeypatch):
    older = await add_member(db_session, "member-a")
    chosen = await add_member(db_session, "member-b")

    async def meanwhile(*_):
        await _give_their_id_to(db_session, monkeypatch, chosen)
        return False

    monkeypatch.setattr(admin_users_expiration, "expire_profile_if_due", meanwhile)
    with media_server(ACCEPTED), pytest.raises(AccountNotLinked):
        await authenticate_emby_user(db_session, "member-a", "any")

    assert (await _link(db_session, older), await _link(db_session, chosen)) == (None, THEIR_ID)


async def test_whoever_loses_the_link_during_their_sign_in_does_not_enter(db_session, monkeypatch):
    """Let in, they would hold a session dated after the change that signs them out."""
    owner = await add_member(db_session, "member-a", emby_id="emby-id-owner")

    async def meanwhile(*_):
        async with AsyncSession(db_session.bind, expire_on_commit=False) as elsewhere:
            await _give_their_id_to(elsewhere, monkeypatch, owner)
        return False

    monkeypatch.setattr(admin_users_expiration, "expire_profile_if_due", meanwhile)
    with media_server(accepted("member-a", "emby-id-owner")), pytest.raises(AccountNotLinked):
        await authenticate_emby_user(db_session, "member-a", "any")

    assert await _link(db_session, owner) == THEIR_ID


async def test_a_member_who_signs_in_twice_at_once_the_first_time_enters_twice(db_session, monkeypatch):
    user = await add_member(db_session, "member-a")

    async def meanwhile(*_):
        monkeypatch.setattr(admin_users_expiration, "expire_profile_if_due", AsyncMock(return_value=False))
        async with AsyncSession(db_session.bind, expire_on_commit=False) as elsewhere:
            await authenticate_emby_user(elsewhere, "member-a", "any")
        return False

    monkeypatch.setattr(admin_users_expiration, "expire_profile_if_due", meanwhile)
    with media_server(ACCEPTED):
        session = await authenticate_emby_user(db_session, "member-a", "any")

    assert session["user"].id == user.id
    assert len((await db_session.scalars(select(AdminAuditLog))).all()) == 1


@pytest.mark.parametrize("emby_id", [None, THEIR_ID])
async def test_a_session_is_issued_while_no_link_can_change(db_session, monkeypatch, emby_id):
    """A change that comes next is then dated after it, and closes it."""
    await add_member(db_session, "member-a", emby_id=emby_id)
    order = []

    def noted(step, real):
        def call(*args, **kwargs):
            order.append(step)
            return real(*args, **kwargs)
        return call

    monkeypatch.setattr(emby_links, "lock_until_commit", noted("lock", AsyncMock()))
    monkeypatch.setattr(emby_auth, "issue_session", noted("issued", emby_auth.issue_session))
    monkeypatch.setattr(db_session, "commit", noted("commit", db_session.commit))
    with media_server(ACCEPTED):
        await authenticate_emby_user(db_session, "member-a", "any")

    # The first gives the connection back while the media server is asked.
    assert order == ["commit", "lock", "issued", "commit"]


async def test_a_link_made_during_the_first_play_wins(db_session, monkeypatch):
    older = await add_member(db_session, "member-a")
    chosen = await add_member(db_session, "member-b")
    real = user_import.load_erased_identities

    async def meanwhile(db):
        monkeypatch.setattr(user_import, "load_erased_identities", real)
        await _give_their_id_to(db_session, monkeypatch, chosen)
        return await real(db)

    monkeypatch.setattr(user_import, "load_erased_identities", meanwhile)
    await ensure_user_for_emby_session(db_session, emby_username="member-a", emby_user_id=THEIR_ID)

    assert (await _link(db_session, older), await _link(db_session, chosen)) == (None, THEIR_ID)
    assert (await _profile(db_session, older)).avatar_url is None


@pytest.mark.parametrize("arrives", [
    lambda db: authenticate_emby_user(db, "member-a", "any"),
    lambda db: ensure_user_for_emby_session(db, emby_username="member-a", emby_user_id=THEIR_ID),
    lambda db: ensure_user_for_emby_session(db, emby_username="newcomer", emby_user_id=THEIR_ID),
], ids=["sign-in", "play", "first sighting"])
async def test_a_link_is_written_one_at_a_time(db_session, monkeypatch, arrives):
    await add_member(db_session, "member-a")
    lock = AsyncMock()
    monkeypatch.setattr(emby_links, "lock_until_commit", lock)

    with media_server(ACCEPTED):
        await arrives(db_session)

    lock.assert_awaited_once()


async def test_an_id_left_on_an_administrator_does_not_hide_the_member_who_holds_it(db_session):
    await add_member(db_session, "admin", emby_id=THEIR_ID, source="local")
    await add_member(db_session, "member-b", emby_id=THEIR_ID)

    with media_server(ACCEPTED):
        session = await authenticate_emby_user(db_session, "member-a", "any")

    assert session["user"].username == "member-b"


async def test_a_person_erased_at_their_request_does_not_enter_an_older_profile(db_session):
    """Renamed on the media server like a member whose profile has no id yet."""
    older = await add_member(db_session, "member-a")
    await _erase(db_session, THEIR_ID, "their-former-name")

    with media_server(ACCEPTED), pytest.raises(AccountNotLinked):
        await authenticate_emby_user(db_session, "member-a", "any")

    assert await _link(db_session, older) is None


async def test_the_refusal_is_told_and_costs_no_try(client, db_session):
    await add_member(db_session, emby_id="emby-id-owner")

    with media_server(ACCEPTED):
        answers = [await sign_in(client, password="any") for _ in range(4)]

    assert [(a.status_code, a.json()["detail"]) for a in answers] == [REFUSED] * 4
    assert "rq_token" not in client.cookies
    assert await failures(db_session) == []


async def test_guessing_the_password_of_a_namesake_is_counted_like_any_other(client, db_session):
    """The refusal shows only to who already has the password: wrong ones still block."""
    await add_member(db_session, emby_id="emby-id-owner")

    with media_server(httpx.Response(401)):
        wrong = [await sign_in(client) for _ in range(3)]
    with media_server(ACCEPTED):
        blocked = await sign_in(client, password="any")

    assert {(w.status_code, w.json()["detail"]) for w in wrong} == {(401, "invalid_credentials")}
    assert (blocked.status_code, blocked.json()["detail"]) == (429, "login_blocked")


async def test_an_account_never_let_in_still_reads_like_a_wrong_password(client, db_session):
    """Anyone who watches something has one: told apart, it would confirm their password."""
    await add_member(db_session, emby_id="emby-id-owner", account_active=False)

    with media_server(ACCEPTED):
        resp = await sign_in(client, password="any")

    assert (resp.status_code, resp.json()["detail"]) == (401, "invalid_credentials")
    assert await failures(db_session) == ["portal"]


async def test_a_namesake_does_not_learn_that_the_account_is_switched_off(client, db_session):
    await add_member(db_session, emby_id="emby-id-owner", active=False, switched_off=True)

    with media_server(ACCEPTED):
        resp = await sign_in(client, password="any")

    assert (resp.status_code, resp.json()["detail"]) == REFUSED


async def test_a_namesake_of_the_administrator_cannot_try_their_password_for_free(
    client, admin_user, db_session,
):
    """Each new password set on the media server would otherwise be one more guess at the
    administrator's own, never counted."""
    db_session.add(UserProfile(
        user_id=admin_user.id, display_name="Admin", role="admin", account_active=True, source="local",
    ))
    await db_session.commit()

    with media_server(accepted("admin")):
        tries = [await sign_in(client, "admin", f"Guess-{n}-Synthetic!") for n in range(3)]
        blocked = await sign_in(client, "admin", ADMIN_PASSWORD)

    assert [(t.status_code, t.json()["detail"]) for t in tries] == [REFUSED] * 3
    assert not {"mk_token", "rq_token"} & set(client.cookies)
    assert await failures(db_session) == ["admin"] * 3
    assert (blocked.status_code, blocked.json()["detail"]) == (429, "login_blocked")
    assert (await db_session.execute(select(SecurityBlock.scope).distinct())).scalars().all() == ["admin"]


@pytest.mark.parametrize(("right_tries", "wrong_name", "blocks"), [
    (2, "admin", [(None, "admin")]),
    (2, "other-admin", []),
    (3, "other-admin", [(None, "admin")]),
], ids=["then a typo under that name", "then another administrator's typo", "enough to block the name"])
@pytest.mark.parametrize(("own_id", "answer"), [(THEIR_ID, 200), (None, 403)], ids=["a namesake", "theirs"])
async def test_a_right_password_under_the_administrator_s_name_never_counts_for_the_address(
    client, admin_user, db_session, monkeypatch, own_id, answer, right_tries, wrong_name, blocks,
):
    """The media-server password of a member who bears that name there, or of the administrator:
    it may block the name, never the household, not even with the first typo that follows."""
    monkeypatch.setenv("MK_ADMIN_USERS", "admin,other-admin")
    db_session.add(UserProfile(
        user_id=admin_user.id, display_name="Admin", role="admin", account_active=True, source="local",
    ))
    await add_member(db_session, "member-a", emby_id=own_id)
    await add_member(db_session, "member-b", emby_id="emby-id-b")

    with media_server(accepted("admin")):
        theirs = [(await sign_in(client, "admin", "Their-Own-1!")).status_code for _ in range(right_tries)]
    limiter.reset()
    with media_server(httpx.Response(401)):
        typo = await sign_in(client, wrong_name)
    with media_server(accepted("member-b", "emby-id-b")):
        neighbour = await sign_in(client, "member-b", "any")

    assert theirs == [answer] * right_tries
    assert typo.status_code == 401
    assert neighbour.status_code == 200
    found = (await db_session.execute(select(SecurityBlock.ip, SecurityBlock.username))).all()
    assert [tuple(block) for block in found] == blocks


async def test_wrong_passwords_still_block_the_address_between_right_ones(
    client, admin_user, db_session, monkeypatch,
):
    monkeypatch.setenv("MK_ADMIN_USERS", "admin,admin-b,admin-c")
    await add_member(db_session, "member-a", emby_id=THEIR_ID)
    wrong = httpx.Response(401)

    for name, answer in (("admin", wrong), ("admin", ACCEPTED), ("admin-b", wrong), ("admin-c", wrong)):
        assert not (await db_session.scalars(select(SecurityBlock))).all()
        with media_server(answer):
            await sign_in(client, name)

    found = (await db_session.execute(select(SecurityBlock.ip, SecurityBlock.username))).all()
    assert [tuple(block) for block in found] == [("127.0.0.1", None)]


@pytest.mark.parametrize(("own_account", "answer"), [
    ({}, (200, None)),
    ({"active": False, "switched_off": True}, (403, "account_disabled")),
])
async def test_a_member_named_like_the_administrator_guesses_at_the_same_cost(
    client, admin_user, db_session, own_account, answer,
):
    """Their id leads to their own account, but the name typed is the administrator's."""
    await add_member(db_session, "member-a", emby_id=THEIR_ID, **own_account)

    with media_server(ACCEPTED):
        resp = await sign_in(client, "admin", "Guess-Synthetic-1!")

    assert (resp.status_code, resp.json().get("detail")) == answer
    assert resp.json().get("username") in (None, "member-a")
    assert await failures(db_session) == ["admin"]


async def test_an_administrator_linked_to_the_media_server_may_use_that_password(client, admin_user, db_session):
    db_session.add(UserProfile(
        user_id=admin_user.id, display_name="Admin", role="admin", account_active=True, emby_user_id=THEIR_ID,
    ))
    await db_session.commit()

    with media_server(ACCEPTED):
        resp = await sign_in(client, "admin", "Media-Server-1!")

    assert (resp.status_code, resp.json()["scope"], resp.json()["username"]) == (200, "portal", "admin")
    assert await failures(db_session) == []


@pytest.mark.parametrize("account", [
    {"source": "local", "role": "admin"}, {"role": "admin"}, {"active": False, "deleted_at": datetime.now(UTC)},
])
async def test_watching_as_a_namesake_opens_neither_an_administrator_s_account_nor_a_deleted_one(db_session, account):
    """The play is still found under the name, as before: only the link is refused."""
    local = await add_member(db_session, "member-a", **account)

    seen = await ensure_user_for_emby_session(db_session, emby_username="member-a", emby_user_id=THEIR_ID)

    assert seen.id == local.id
    assert await _link(db_session, local) is None


async def test_watching_does_not_link_an_erased_person_to_an_older_profile(db_session):
    older = await add_member(db_session, "member-a")
    await _erase(db_session, THEIR_ID, "their-former-name")

    seen = await ensure_user_for_emby_session(db_session, emby_username="member-a", emby_user_id=THEIR_ID)

    assert seen.id == older.id
    assert await _link(db_session, older) is None
