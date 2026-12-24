"""An Emby user a member in service holds: kept, unless the administrator takes it from them
by name."""
from datetime import UTC, datetime

import pytest

from core.security import sign_token
from models.portal.profile import UserProfile
from models.user import User
from services.portal.emby_auth import AccountNotLinked, authenticate_emby_user
from tests._admin_emby_links_helpers import (  # noqa: F401 -- fixtures
    LINK_CHANGED,
    add_phone,
    admin_client,
    emby_users,
    phones_told,
    post_links,
    profile_of,
    trail_of,
)
from tests._signin_media_server_helpers import ACCEPTED, accepted, add_member, media_server

pytestmark = pytest.mark.asyncio


async def test_a_member_keeps_their_emby_user_to_themselves(admin_client, db_session):
    bob = await add_member(db_session, "bob", emby_id="emby-id-b")
    user = await add_member(db_session)
    profile_id = (await profile_of(db_session, user)).id

    answer = await post_links(admin_client, (profile_id, "emby-id-b"))

    assert answer["refused"] == [{"profile_id": profile_id, "error": "link_held"}]
    assert (await profile_of(db_session, bob)).emby_user_id == "emby-id-b"
    assert (await profile_of(db_session, user)).emby_user_id is None


@pytest.mark.parametrize("role", ["viewer", "admin"])
async def test_a_link_given_to_the_wrong_member_is_taken_back_once_they_are_named(
    admin_client, admin_user, db_session, role,
):
    """Linked to Bob by mistake, Alice entered his account and had no way to hers."""
    bob = await add_member(db_session, "bob", emby_id="emby-id-a", role=role)
    alice = await add_member(db_session, "alice")
    await add_phone(db_session, bob)
    with media_server(ACCEPTED):
        session = (await authenticate_emby_user(db_session, "alice", "any"))["session"]
    alice_id, bob_id = (await profile_of(db_session, alice)).id, (await profile_of(db_session, bob)).id

    assert await post_links(admin_client, (alice_id, "emby-id-a"), taken_from=[bob_id]) == {
        "ok": True, "linked": 1, "refused": [],
    }

    assert (await profile_of(db_session, bob)).emby_user_id is None
    assert await phones_told(db_session) == []
    admin_client.cookies.set("rq_token", sign_token({**session, "scope": "portal"}))
    assert (await admin_client.get("/api/portal/auth/me")).status_code == 401
    assert await trail_of(db_session, bob) == [(LINK_CHANGED, None, admin_user.id)]
    with media_server(ACCEPTED):
        assert (await authenticate_emby_user(db_session, "alice", "any"))["user"].id == alice.id
    with media_server(accepted("bob", "emby-id-b")), pytest.raises(AccountNotLinked):
        await authenticate_emby_user(db_session, "bob", "any")


async def test_two_links_the_wrong_way_round_are_put_right_at_once(admin_client, db_session):
    alice = await profile_of(db_session, await add_member(db_session, "alice", emby_id="emby-id-b"))
    bob = await profile_of(db_session, await add_member(db_session, "bob", emby_id="emby-id-a"))

    answer = await post_links(admin_client, (alice.id, "emby-id-a"), (bob.id, "emby-id-b"), taken_from=[alice.id, bob.id])

    assert answer["linked"] == 2
    await db_session.refresh(alice)
    await db_session.refresh(bob)
    assert (alice.emby_user_id, bob.emby_user_id) == ("emby-id-a", "emby-id-b")


@pytest.mark.parametrize("named", ["nobody", "one of the two", "somebody else"])
async def test_only_who_the_administrator_named_loses_their_link(admin_client, db_session, named):
    """The window was left open: the link may have changed hands since."""
    bob, robert, carol, member = [
        await profile_of(db_session, await add_member(db_session, name, emby_id=emby_id))
        for name, emby_id in (("bob", "emby-id-b"), ("robert", "emby-id-b"), ("carol", "emby-id-c"), ("m", None))
    ]
    taken_from = {"nobody": [], "one of the two": [bob.id], "somebody else": [carol.id]}[named]

    answer = await post_links(admin_client, (member.id, "emby-id-b"), taken_from=taken_from)

    assert answer["refused"] == [{"profile_id": member.id, "error": "link_held"}]
    for profile, link in ((bob, "emby-id-b"), (robert, "emby-id-b"), (carol, "emby-id-c"), (member, None)):
        await db_session.refresh(profile)
        assert (profile.emby_user_id, profile.tokens_invalidated_at) == (link, None)


async def test_naming_the_holder_opens_no_account_that_may_not_be_linked(admin_client, admin_user, db_session):
    """The administrator's own password opens theirs, and a deleted one stays closed."""
    bob = await profile_of(db_session, await add_member(db_session, "bob", emby_id="emby-id-b"))
    db_session.add(UserProfile(user_id=admin_user.id, display_name="Admin", role="admin", source="local"))
    gone = await add_member(db_session, "gone", active=False, switched_off=True, deleted_at=datetime.now(UTC))
    ids = [(await profile_of(db_session, user)).id for user in (admin_user, gone)]

    answer = await post_links(admin_client, *((each, "emby-id-b") for each in ids), taken_from=[bob.id])

    assert [refusal["error"] for refusal in answer["refused"]] == ["link_local_account", "link_deleted_account"]
    assert (await profile_of(db_session, await db_session.get(User, bob.user_id))).emby_user_id == "emby-id-b"
