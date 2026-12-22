"""An administrator chooses which Emby user opens a member's account: never one another
member uses, nor someone erased at their request, and nobody stays in under the old link."""
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import event, select

from core.security import create_access_token
from models.portal.audit import AdminAuditLog
from models.portal.profile import UserProfile
from models.portal.push_subscription import PushSubscription
from models.user import User
from services.portal.admin_users_actions import set_account_active
from services.portal.admin_users_emby import (
    import_selected_emby_users,
    list_unimported_emby_users,
)
from services.portal.admin_users_links import link_emby_accounts, sync_emby_links
from services.portal.emby_auth import AccountNotLinked, authenticate_emby_user
from services.portal.gdpr_erased import _identity_keys
from services.settings import set_setting
from tests._signin_media_server_helpers import ACCEPTED, accepted, add_member, media_server

pytestmark = pytest.mark.asyncio

ACCOUNTS = "/api/portal/admin/users/emby/accounts"
LINKS = "/api/portal/admin/users/emby/links"
LINK_CHANGED = "user.emby_link_changed"
# The fake media server signs in the first; it lists all three.
ALICE = {
    "Id": "emby-id-a", "Name": "alice", "ConnectUserName": "alice@example.com", "Policy": {"IsDisabled": True},
}
BOB = {"Id": "emby-id-b", "Name": "bob"}
CAROL = {"Id": "emby-id-c", "Name": "Carol"}


@pytest.fixture(autouse=True)
def emby_users(monkeypatch) -> list[dict]:
    known = [CAROL, BOB, ALICE]
    for module in ("admin_users_links", "admin_users_emby"):
        monkeypatch.setattr(
            f"services.portal.{module}.list_emby_users", AsyncMock(side_effect=lambda _db: list(known)),
        )
    return known


@pytest.fixture
def admin_client(client, admin_user):
    client.cookies.set("mk_token", create_access_token({"sub": admin_user.username, "scope": "admin"}))
    return client


async def _profile(db, user) -> UserProfile:
    return (await db.execute(
        select(UserProfile).where(UserProfile.user_id == user.id).execution_options(populate_existing=True)
    )).scalar_one()


async def _link(client, *pairs: tuple[int, str], **agreed) -> dict:
    resp = await client.post(LINKS, json={
        "links": [{"profile_id": profile_id, "emby_user_id": emby_id} for profile_id, emby_id in pairs],
        **agreed,
    })
    assert resp.status_code == 200, resp.text
    return resp.json()


async def _trail(db, user) -> list[tuple[str, dict | None, int | None]]:
    rows = await db.scalars(
        select(AdminAuditLog).where(AdminAuditLog.target_user_id == user.id).order_by(AdminAuditLog.id)
    )
    return [(row.action, row.payload, row.admin_user_id) for row in rows]


async def _phone(db, user) -> None:
    db.add(PushSubscription(user_id=user.id, endpoint=f"https://push.test/{user.id}", p256dh="k", auth="a"))
    await db.commit()


async def _phones(db) -> list[int]:
    return list(await db.scalars(select(PushSubscription.user_id)))


async def _erase(db, emby_id, name) -> None:
    for key in _identity_keys(emby_id, name):
        await set_setting(db, key, "1")


def _in_the_way(item: dict) -> tuple:
    return (
        item["username"], item["current"], [other["username"] for other in item["holders"]],
        [other["username"] for other in item["releases"]],
    )


async def test_the_emby_users_are_listed_with_who_stands_in_the_way(admin_client, db_session):
    await add_member(db_session, "bob", emby_id="emby-id-b")
    await add_member(db_session, "old-carol", emby_id="emby-id-c", active=False, switched_off=True)

    items = (await admin_client.get(ACCOUNTS)).json()["items"]

    assert [item["is_disabled"] for item in items] == [True, False, False]
    assert [_in_the_way(item) for item in items] == [
        ("alice", False, [], []), ("bob", False, ["bob"], []), ("Carol", False, [], ["old-carol"]),
    ]


async def test_a_member_sees_their_own_link_and_who_shares_it(admin_client, db_session):
    alice = await _profile(db_session, await add_member(db_session, "alice", emby_id="emby-id-a"))
    bob = await _profile(db_session, await add_member(db_session, "bob", emby_id="emby-id-b"))
    await add_member(db_session, "robert", emby_id="emby-id-b")

    async def seen_by(profile) -> list[tuple]:
        items = (await admin_client.get(ACCOUNTS, params={"profile_id": profile.id})).json()["items"]
        return [_in_the_way(item) for item in items][:2]

    assert await seen_by(alice) == [("alice", True, [], []), ("bob", False, ["bob", "robert"], [])]
    assert await seen_by(bob) == [("alice", False, ["alice"], []), ("bob", True, [], ["robert"])]


@pytest.mark.parametrize(("account", "state", "administrator"), [
    ({"account_active": False}, "never_activated", False),
    ({"active": False, "account_active": False, "switched_off": True}, "deactivated", False),
    ({"active": False, "switched_off": True, "access_end_date": datetime(2026, 1, 1, tzinfo=UTC)}, "expired", False),
    ({"active": False, "switched_off": True, "deleted_at": datetime(2026, 1, 1, tzinfo=UTC)}, "deleted", False),
    ({"source": "local", "role": "admin"}, "active", True),
])
async def test_an_account_nobody_enters_by_it_gives_its_emby_user_up_and_says_why(
    admin_client, db_session, account, state, administrator,
):
    """The one the collector made for a play included: it kept the real member out."""
    left = await add_member(db_session, "left", emby_id="emby-id-a", **account)
    alice = await add_member(db_session, "alice")
    profile_id = (await _profile(db_session, alice)).id

    item = (await admin_client.get(ACCOUNTS, params={"profile_id": profile_id})).json()["items"][0]
    answer = await _link(admin_client, (profile_id, "emby-id-a"))

    assert item["holders"] == []
    assert [(other["state"], other["administrator"]) for other in item["releases"]] == [(state, administrator)]
    assert answer["linked"] == 1
    former = await _profile(db_session, left)
    assert former.emby_user_id is None
    # Dated, one never let in would read as switched off; the administrator's own password still opens theirs.
    assert (former.tokens_invalidated_at is None) == (state in ("never_activated", "active"))
    assert (await _profile(db_session, alice)).emby_user_id == "emby-id-a"


async def test_someone_erased_at_their_request_is_not_listed(admin_client, db_session):
    await _erase(db_session, "emby-id-b", "bob")

    items = (await admin_client.get(ACCOUNTS)).json()["items"]

    assert [item["username"] for item in items] == ["alice", "Carol"]


async def test_no_answer_from_the_media_server_is_said(admin_client, db_session, emby_users):
    member = await _profile(db_session, await add_member(db_session))
    emby_users.clear()

    assert (await admin_client.get(ACCOUNTS)).json() == {"error": "no_source"}
    assert await _link(admin_client, (member.id, "emby-id-a")) == {"error": "no_source"}


async def test_a_member_without_a_link_gets_the_chosen_one(admin_client, admin_user, db_session):
    user = await add_member(db_session)
    await _phone(db_session, user)

    answer = await _link(admin_client, ((await _profile(db_session, user)).id, "emby-id-a"))

    assert answer == {"ok": True, "linked": 1, "refused": []}
    profile = await _profile(db_session, user)
    assert (profile.emby_user_id, profile.emby_is_disabled, profile.email, profile.avatar_url) == (
        "emby-id-a", True, "alice@example.com", "/api/emby/user-image/emby-id-a",
    )
    # Nobody else ever came in: nothing to close.
    assert profile.tokens_invalidated_at is None
    assert await _phones(db_session) == [user.id]
    assert await _trail(db_session, user) == [(
        LINK_CHANGED, {"emby_user_id": "emby-id-a", "emby_username": "alice", "replaced": False}, admin_user.id,
    )]


async def test_whoever_came_in_under_the_former_link_is_out(admin_client, db_session):
    user = await add_member(
        db_session, emby_id="emby-gone", avatar_url="/api/emby/user-image/emby-gone", email="kept@example.com",
    )
    other = await add_member(db_session, "member-b", emby_id="emby-id-b")
    await _phone(db_session, user)
    await _phone(db_session, other)
    before = datetime.now(UTC) - timedelta(seconds=1)

    assert (await _link(admin_client, ((await _profile(db_session, user)).id, "emby-id-a")))["linked"] == 1

    profile = await _profile(db_session, user)
    await db_session.refresh(user)
    assert profile.tokens_invalidated_at.replace(tzinfo=UTC) > before
    assert user.tokens_invalidated_at == profile.tokens_invalidated_at
    assert await _phones(db_session) == [other.id]
    assert (profile.avatar_url, profile.email) == ("/api/emby/user-image/emby-id-a", "kept@example.com")
    assert (await _trail(db_session, user))[0][1]["replaced"] is True


@pytest.mark.parametrize("given_away", [True, False], ids=["to another account", "for another Emby user"])
async def test_a_session_opened_as_the_account_was_switched_off_ends_with_the_link(
    admin_client, db_session, given_away,
):
    """Dated after the switch-off, it waited for the account to be switched on again."""
    left = await add_member(db_session, "bob", emby_id="emby-id-b", active=False, switched_off=True)
    await _phone(db_session, left)
    admin_client.cookies.set("rq_token", create_access_token({"sub": "bob", "scope": "portal"}))
    other = await add_member(db_session, "member-b")
    chosen = (other, "emby-id-b") if given_away else (left, "emby-id-a")

    assert (await _link(admin_client, ((await _profile(db_session, chosen[0])).id, chosen[1])))["linked"] == 1
    await set_account_active(db_session, await _profile(db_session, left), left, active=True, admin_user_id=None)

    assert (await admin_client.get("/api/portal/auth/me")).status_code == 401
    assert await _phones(db_session) == []


async def test_a_picture_the_member_chose_stays(admin_client, db_session):
    user = await add_member(db_session, emby_id="emby-gone", avatar_url="/chosen.png")

    await _link(admin_client, ((await _profile(db_session, user)).id, "emby-id-a"))

    assert (await _profile(db_session, user)).avatar_url == "/chosen.png"


async def test_an_account_never_let_in_does_not_start_reading_as_switched_off(admin_client, db_session):
    """The date that closes sessions is also what tells those two apart at sign-in."""
    user = await add_member(db_session, emby_id="emby-gone", account_active=False)

    await _link(admin_client, ((await _profile(db_session, user)).id, "emby-id-a"))

    profile = await _profile(db_session, user)
    assert (profile.emby_user_id, profile.tokens_invalidated_at) == ("emby-id-a", None)


async def test_the_new_emby_user_enters_and_the_former_one_no_longer_does(admin_client, db_session):
    user = await add_member(db_session, "member-a", emby_id="emby-id-b")

    await _link(admin_client, ((await _profile(db_session, user)).id, "emby-id-a"))

    with media_server(ACCEPTED):
        assert (await authenticate_emby_user(db_session, "alice", "any"))["user"].id == user.id
    with media_server(accepted("member-a", "emby-id-b")), pytest.raises(AccountNotLinked):
        await authenticate_emby_user(db_session, "member-a", "any")


async def _panel(client, profile) -> tuple:
    user = (await client.get(f"/api/portal/admin/users/{profile.id}")).json()
    return user["emby_linkable"], user["administrator"]


@pytest.mark.parametrize("emby_id", [None, "emby-gone"])
async def test_an_account_its_own_password_opens_is_never_linked(admin_client, admin_user, db_session, emby_id):
    db_session.add(UserProfile(
        user_id=admin_user.id, display_name="Admin", role="admin", account_active=True, source="local",
        emby_user_id=emby_id,
    ))
    await db_session.commit()
    profile = await _profile(db_session, admin_user)

    answer = await _link(admin_client, (profile.id, "emby-id-a"))

    assert await _panel(admin_client, profile) == (False, True)
    assert answer == {"ok": True, "linked": 0, "refused": [{"profile_id": profile.id, "error": "link_local_account"}]}
    assert (await _profile(db_session, admin_user)).emby_user_id == emby_id
    assert await _trail(db_session, admin_user) == []


@pytest.mark.parametrize(("role", "emby_id"), [
    ("viewer", None), ("viewer", "emby-gone"), ("admin", None), ("admin", "emby-id-a"),
])
async def test_any_other_local_account_is_an_emby_one_once_linked(admin_client, db_session, role, emby_id):
    """Made by hand in an earlier version: its password never opened anything."""
    user = await add_member(db_session, source="local", role=role, emby_id=emby_id)
    profile = await _profile(db_session, user)

    assert await _panel(admin_client, profile) == (True, role == "admin")
    assert (await _link(admin_client, (profile.id, "emby-id-a")))["linked"] == 1

    profile = await _profile(db_session, user)
    assert (profile.emby_user_id, profile.source) == ("emby-id-a", "emby")
    with media_server(ACCEPTED):
        assert (await authenticate_emby_user(db_session, "alice", "any"))["user"].id == user.id


async def test_a_deleted_account_is_never_linked(admin_client, db_session):
    user = await add_member(db_session, active=False, switched_off=True, deleted_at=datetime.now(UTC))
    profile = await _profile(db_session, user)

    answer = await _link(admin_client, (profile.id, "emby-id-a"))

    assert await _panel(admin_client, profile) == (False, False)
    assert answer["refused"] == [{"profile_id": profile.id, "error": "link_deleted_account"}]


async def test_two_accounts_on_one_emby_user_are_told_apart_by_linking_one(admin_client, db_session):
    """An earlier sync gave both the id. The one chosen keeps it, the other is signed out."""
    chosen = await add_member(db_session, "alicia", emby_id="emby-id-a")
    other = await add_member(db_session, "alice", emby_id="emby-id-a")
    await _phone(db_session, chosen)
    await _phone(db_session, other)

    assert (await _link(admin_client, ((await _profile(db_session, chosen)).id, "emby-id-a")))["linked"] == 1

    kept, left = await _profile(db_session, chosen), await _profile(db_session, other)
    await db_session.refresh(other)
    assert (kept.emby_user_id, kept.tokens_invalidated_at) == ("emby-id-a", None)
    assert left.emby_user_id is None
    assert left.tokens_invalidated_at is not None
    assert left.tokens_invalidated_at == other.tokens_invalidated_at
    assert await _phones(db_session) == [chosen.id]
    assert [(action, payload) for action, payload, _ in await _trail(db_session, other)] == [(LINK_CHANGED, None)]
    with media_server(ACCEPTED):
        assert (await authenticate_emby_user(db_session, "alice", "any"))["user"].id == chosen.id


async def test_a_member_keeps_their_emby_user_to_themselves(admin_client, db_session):
    bob = await add_member(db_session, "bob", emby_id="emby-id-b")
    user = await add_member(db_session)
    profile_id = (await _profile(db_session, user)).id

    answer = await _link(admin_client, (profile_id, "emby-id-b"))

    assert answer["refused"] == [{"profile_id": profile_id, "error": "link_held"}]
    assert (await _profile(db_session, bob)).emby_user_id == "emby-id-b"
    assert (await _profile(db_session, user)).emby_user_id is None


@pytest.mark.parametrize("role", ["viewer", "admin"])
async def test_a_link_given_to_the_wrong_member_is_taken_back_once_they_are_named(
    admin_client, admin_user, db_session, role,
):
    """Linked to Bob by mistake, Alice entered his account and had no way to hers."""
    bob = await add_member(db_session, "bob", emby_id="emby-id-a", role=role)
    alice = await add_member(db_session, "alice")
    await _phone(db_session, bob)
    with media_server(ACCEPTED):
        session = (await authenticate_emby_user(db_session, "alice", "any"))["token"]
    alice_id, bob_id = (await _profile(db_session, alice)).id, (await _profile(db_session, bob)).id

    assert await _link(admin_client, (alice_id, "emby-id-a"), taken_from=[bob_id]) == {
        "ok": True, "linked": 1, "refused": [],
    }

    assert (await _profile(db_session, bob)).emby_user_id is None
    assert await _phones(db_session) == []
    admin_client.cookies.set("rq_token", session)
    assert (await admin_client.get("/api/portal/auth/me")).status_code == 401
    assert await _trail(db_session, bob) == [(LINK_CHANGED, None, admin_user.id)]
    with media_server(ACCEPTED):
        assert (await authenticate_emby_user(db_session, "alice", "any"))["user"].id == alice.id
    with media_server(accepted("bob", "emby-id-b")), pytest.raises(AccountNotLinked):
        await authenticate_emby_user(db_session, "bob", "any")


async def test_two_links_the_wrong_way_round_are_put_right_at_once(admin_client, db_session):
    alice = await _profile(db_session, await add_member(db_session, "alice", emby_id="emby-id-b"))
    bob = await _profile(db_session, await add_member(db_session, "bob", emby_id="emby-id-a"))

    answer = await _link(admin_client, (alice.id, "emby-id-a"), (bob.id, "emby-id-b"), taken_from=[alice.id, bob.id])

    assert answer["linked"] == 2
    await db_session.refresh(alice)
    await db_session.refresh(bob)
    assert (alice.emby_user_id, bob.emby_user_id) == ("emby-id-a", "emby-id-b")


@pytest.mark.parametrize("named", ["nobody", "one of the two", "somebody else"])
async def test_only_who_the_administrator_named_loses_their_link(admin_client, db_session, named):
    """The window was left open: the link may have changed hands since."""
    bob, robert, carol, member = [
        await _profile(db_session, await add_member(db_session, name, emby_id=emby_id))
        for name, emby_id in (("bob", "emby-id-b"), ("robert", "emby-id-b"), ("carol", "emby-id-c"), ("m", None))
    ]
    taken_from = {"nobody": [], "one of the two": [bob.id], "somebody else": [carol.id]}[named]

    answer = await _link(admin_client, (member.id, "emby-id-b"), taken_from=taken_from)

    assert answer["refused"] == [{"profile_id": member.id, "error": "link_held"}]
    for profile, link in ((bob, "emby-id-b"), (robert, "emby-id-b"), (carol, "emby-id-c"), (member, None)):
        await db_session.refresh(profile)
        assert (profile.emby_user_id, profile.tokens_invalidated_at) == (link, None)


async def test_naming_the_holder_opens_no_account_that_may_not_be_linked(admin_client, admin_user, db_session):
    """The administrator's own password opens theirs, and a deleted one stays closed."""
    bob = await _profile(db_session, await add_member(db_session, "bob", emby_id="emby-id-b"))
    db_session.add(UserProfile(user_id=admin_user.id, display_name="Admin", role="admin", source="local"))
    gone = await add_member(db_session, "gone", active=False, switched_off=True, deleted_at=datetime.now(UTC))
    ids = [(await _profile(db_session, user)).id for user in (admin_user, gone)]

    answer = await _link(admin_client, *((each, "emby-id-b") for each in ids), taken_from=[bob.id])

    assert [refusal["error"] for refusal in answer["refused"]] == ["link_local_account", "link_deleted_account"]
    assert (await _profile(db_session, await db_session.get(User, bob.user_id))).emby_user_id == "emby-id-b"


@pytest.mark.parametrize("erased", [("emby-id-a", None), (None, "Alice")])
async def test_someone_erased_at_their_request_is_never_linked(admin_client, db_session, erased):
    profile = await _profile(db_session, await add_member(db_session))
    await _erase(db_session, *erased)

    answer = await _link(admin_client, (profile.id, "emby-id-a"))

    assert answer["refused"] == [{"profile_id": profile.id, "error": "link_erased_identity"}]


async def test_what_is_no_longer_there_is_refused_and_the_others_linked(admin_client, db_session):
    user = await add_member(db_session)
    profile_id = (await _profile(db_session, user)).id

    answer = await _link(admin_client, (profile_id, "emby-gone"), (99999, "emby-id-b"), (profile_id, "emby-id-a"))

    assert answer == {"ok": True, "linked": 1, "refused": [
        {"profile_id": profile_id, "error": "user_not_found"}, {"profile_id": 99999, "error": "profile_not_found"},
    ]}
    assert (await _profile(db_session, user)).emby_user_id == "emby-id-a"


async def test_two_members_cannot_be_given_the_same_one_at_once(admin_client, db_session):
    first = await _profile(db_session, await add_member(db_session, "member-a"))
    second = await _profile(db_session, await add_member(db_session, "member-b"))

    answer = await _link(admin_client, (first.id, "emby-id-a"), (second.id, "emby-id-a"))

    assert answer == {"ok": True, "linked": 1, "refused": [{"profile_id": second.id, "error": "link_held"}]}


async def test_the_link_already_there_changes_nothing(admin_client, db_session):
    user = await add_member(db_session, emby_id="emby-id-a")

    assert (await _link(admin_client, ((await _profile(db_session, user)).id, "emby-id-a")))["linked"] == 1

    assert (await _profile(db_session, user)).tokens_invalidated_at is None
    assert await _trail(db_session, user) == []


async def test_a_switched_off_account_of_the_same_name_no_longer_refuses_the_person(
    admin_client, admin_user, db_session,
):
    left = await add_member(db_session, "alice", emby_id="emby-id-a", active=False, switched_off=True)
    user = await add_member(db_session, "member-b")

    assert (await _link(admin_client, ((await _profile(db_session, user)).id, "emby-id-a")))["linked"] == 1

    assert (await _profile(db_session, left)).emby_user_id is None
    assert await _trail(db_session, left) == [(LINK_CHANGED, None, admin_user.id)]
    with media_server(ACCEPTED):
        assert (await authenticate_emby_user(db_session, "alice", "any"))["user"].id == user.id


@pytest.mark.parametrize("body", [
    {}, {"links": []}, {"links": [{"profile_id": 1}]}, {"links": [{"profile_id": 1, "emby_user_id": ""}]},
    {"links": [{"profile_id": 1, "emby_user_id": "x" * 65}]},
    {"links": [{"profile_id": 1, "emby_user_id": "x", "force": True}]}, {"links": [], "force": True},
    {"links": [{"profile_id": 1, "emby_user_id": "x"}], "taken_from": ["bob"]},
])
async def test_a_malformed_request_is_refused(admin_client, body):
    assert (await admin_client.post(LINKS, json=body)).status_code == 422


async def test_only_an_administrator_reaches_them(client, db_session):
    member = await _profile(db_session, await add_member(db_session))
    client.cookies.set("rq_token", create_access_token({"sub": "member-a", "scope": "portal"}))

    assert (await client.get(ACCOUNTS)).status_code == 401
    refused = await client.post(LINKS, json={"links": [{"profile_id": member.id, "emby_user_id": "emby-id-a"}]})
    assert refused.status_code == 401


async def test_an_id_left_on_an_administrator_no_longer_keeps_the_person_out_of_the_import(db_session):
    """Renamed on the media server since, they had no way to an account of their own."""
    local = await add_member(db_session, "admin", emby_id="emby-id-b", source="local")

    listed = await list_unimported_emby_users(db_session)
    result = await import_selected_emby_users(db_session, emby_user_ids=["emby-id-b"], admin_user_id=None)

    assert "bob" in [item["username"] for item in listed["items"]]
    assert result["created"] == 1
    assert (await _profile(db_session, local)).emby_user_id is None


@pytest.mark.parametrize("source", ["emby", "local"])
async def test_a_member_renamed_on_emby_is_not_imported_twice(db_session, source):
    await add_member(db_session, "robert", emby_id="emby-id-b", source=source)

    result = await import_selected_emby_users(db_session, emby_user_ids=["emby-id-b"], admin_user_id=None)

    assert result == {"ok": True, "created": 0, "skipped": 1, "skipped_name_taken": 0}


@pytest.mark.parametrize("change", [
    lambda db: link_emby_accounts(db, [(1, "emby-id-a")], admin_user_id=None),
    lambda db: sync_emby_links(db, admin_user_id=None),
    lambda db: import_selected_emby_users(db, emby_user_ids=["emby-id-a"], admin_user_id=None),
], ids=["link", "sync", "import"])
async def test_who_holds_what_is_read_once_nobody_else_can_change_it(db_session, monkeypatch, change):
    asked, engine = [], db_session.bind.sync_engine
    monkeypatch.setattr("services.portal.emby_links.lock_until_commit", AsyncMock(side_effect=lambda *_: asked.append("lock")))

    def note(_conn, _cursor, statement, *_):
        asked.append(statement)

    event.listen(engine, "before_cursor_execute", note)
    try:
        await change(db_session)
    finally:
        event.remove(engine, "before_cursor_execute", note)

    assert asked.index("lock") < next(i for i, said in enumerate(asked) if "emby_user_id" in said.partition("FROM")[0])
