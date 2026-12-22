"""A media-server user never enters an account that is not linked to them, even under its
name: they are told so once their password is accepted, and the collector opens no way round."""
import httpx
import pytest
from sqlalchemy import select

from core.rate_limit import limiter
from models.portal.profile import UserProfile
from models.security import SecurityBlock
from services.portal.emby_auth import AccountNotLinked, authenticate_emby_user
from services.portal.gdpr_erased import _identity_keys
from services.portal.user_import import ensure_user_for_emby_session
from services.settings import set_setting
from tests._signin_media_server_helpers import (
    ACCEPTED,
    ADMIN_PASSWORD,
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
async def test_a_local_account_is_never_opened_by_the_media_server(db_session, left_by_the_former_rule):
    local = await add_member(db_session, "member-a", emby_id=left_by_the_former_rule, source="local")

    with media_server(ACCEPTED), pytest.raises(AccountNotLinked):
        await authenticate_emby_user(db_session, "member-a", "any")

    assert await _link(db_session, local) == left_by_the_former_rule


async def test_an_id_left_on_a_local_account_does_not_hide_the_member_who_holds_it(db_session):
    await add_member(db_session, "member-a", emby_id=THEIR_ID, source="local")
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

    with media_server(ACCEPTED):
        tries = [await sign_in(client, "admin", f"Guess-{n}-Synthetic!") for n in range(3)]
        blocked = await sign_in(client, "admin", ADMIN_PASSWORD)

    assert [(t.status_code, t.json()["detail"]) for t in tries] == [REFUSED] * 3
    assert not {"mk_token", "rq_token"} & set(client.cookies)
    assert await failures(db_session) == ["admin"] * 3
    assert (blocked.status_code, blocked.json()["detail"]) == (429, "login_blocked")
    assert (await db_session.execute(select(SecurityBlock.scope).distinct())).scalars().all() == ["admin"]


async def test_a_member_named_like_the_administrator_never_blocks_their_whole_address(
    client, admin_user, db_session,
):
    """Their own password is right every time: it may block the name, not the household."""
    await add_member(db_session, "member-a", emby_id=THEIR_ID)
    await add_member(db_session, "member-b", emby_id="emby-id-b")

    with media_server(ACCEPTED):
        theirs = [(await sign_in(client, "admin", "Their-Own-1!")).status_code for _ in range(3)]
    limiter.reset()
    with media_server(httpx.Response(200, json={"User": {"Id": "emby-id-b"}})):
        neighbour = await sign_in(client, "member-b", "any")
    named = await sign_in(client, "admin", ADMIN_PASSWORD)

    assert theirs == [200] * 3
    assert neighbour.status_code == 200
    assert (named.status_code, named.json()["detail"]) == (429, "login_blocked")
    blocks = (await db_session.execute(select(SecurityBlock.ip, SecurityBlock.username))).all()
    assert [tuple(block) for block in blocks] == [(None, "admin")]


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


async def test_watching_as_a_namesake_does_not_open_a_local_account(db_session):
    """The play is still found under the name, as before: only the link is refused."""
    local = await add_member(db_session, "member-a", source="local")

    seen = await ensure_user_for_emby_session(db_session, emby_username="member-a", emby_user_id=THEIR_ID)

    assert seen.id == local.id
    assert await _link(db_session, local) is None


async def test_watching_does_not_link_an_erased_person_to_an_older_profile(db_session):
    older = await add_member(db_session, "member-a")
    await _erase(db_session, THEIR_ID, "their-former-name")

    seen = await ensure_user_for_emby_session(db_session, emby_username="member-a", emby_user_id=THEIR_ID)

    assert seen.id == older.id
    assert await _link(db_session, older) is None
