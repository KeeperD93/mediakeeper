"""An administrator chooses which Emby user opens a member's account: never one another
member uses, nor someone erased at their request, and nobody stays in under the old link."""
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import event

from core.security import create_access_token
from models.portal.profile import UserProfile
from services.portal.admin_users_actions import set_account_active
from services.portal.admin_users_emby import (
    import_selected_emby_users,
    list_unimported_emby_users,
)
from services.portal.admin_users_links import link_emby_accounts, sync_emby_links
from services.portal.emby_auth import AccountNotLinked, authenticate_emby_user
from services.portal.gdpr_erased import _identity_keys
from services.settings import set_setting
from tests._admin_emby_links_helpers import (  # noqa: F401 -- fixtures
    ACCOUNTS,
    LINK_CHANGED,
    LINKS,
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
    alice = await profile_of(db_session, await add_member(db_session, "alice", emby_id="emby-id-a"))
    bob = await profile_of(db_session, await add_member(db_session, "bob", emby_id="emby-id-b"))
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
    profile_id = (await profile_of(db_session, alice)).id

    item = (await admin_client.get(ACCOUNTS, params={"profile_id": profile_id})).json()["items"][0]
    answer = await post_links(admin_client, (profile_id, "emby-id-a"))

    assert item["holders"] == []
    assert [(other["state"], other["administrator"]) for other in item["releases"]] == [(state, administrator)]
    assert answer["linked"] == 1
    former = await profile_of(db_session, left)
    assert former.emby_user_id is None
    # Dated, one never let in would read as switched off; the administrator's own password still opens theirs.
    assert (former.tokens_invalidated_at is None) == (state in ("never_activated", "active"))
    assert (await profile_of(db_session, alice)).emby_user_id == "emby-id-a"


@pytest.mark.parametrize(("account", "signed_out"), [
    ({}, True),
    ({"access_end_date": datetime(2026, 1, 1, tzinfo=UTC)}, True),
    ({"source": "local", "role": "admin"}, False),
    ({"account_active": False}, False),
], ids=["member", "expired-not-closed-yet", "own-password", "never-let-in"])
async def test_who_will_be_signed_out_is_known_before_they_are(admin_client, db_session, account, signed_out):
    alice = await profile_of(db_session, await add_member(db_session, "alice", emby_id="emby-id-a"))
    left = await add_member(db_session, "left", emby_id="emby-id-a", **account)

    [item, *_] = (await admin_client.get(ACCOUNTS, params={"profile_id": alice.id})).json()["items"]
    await post_links(admin_client, (alice.id, "emby-id-a"))

    assert [other["enters_by_link"] for other in item["releases"]] == [signed_out]
    former = await profile_of(db_session, left)
    assert (former.emby_user_id, former.tokens_invalidated_at is not None) == (None, signed_out)


async def test_someone_erased_at_their_request_is_not_listed(admin_client, db_session):
    await _erase(db_session, "emby-id-b", "bob")

    items = (await admin_client.get(ACCOUNTS)).json()["items"]

    assert [item["username"] for item in items] == ["alice", "Carol"]


async def test_no_answer_from_the_media_server_is_said(admin_client, db_session, emby_users):
    member = await profile_of(db_session, await add_member(db_session))
    emby_users.clear()

    assert (await admin_client.get(ACCOUNTS)).json() == {"error": "no_source"}
    assert await post_links(admin_client, (member.id, "emby-id-a")) == {"error": "no_source"}


async def test_a_member_without_a_link_gets_the_chosen_one(admin_client, admin_user, db_session):
    user = await add_member(db_session)
    await add_phone(db_session, user)

    answer = await post_links(admin_client, ((await profile_of(db_session, user)).id, "emby-id-a"))

    assert answer == {"ok": True, "linked": 1, "refused": []}
    profile = await profile_of(db_session, user)
    assert (profile.emby_user_id, profile.emby_is_disabled, profile.email, profile.avatar_url) == (
        "emby-id-a", True, "alice@example.com", "/api/emby/user-image/emby-id-a",
    )
    # Nobody else ever came in: nothing to close.
    assert profile.tokens_invalidated_at is None
    assert await phones_told(db_session) == [user.id]
    assert await trail_of(db_session, user) == [(
        LINK_CHANGED, {"emby_user_id": "emby-id-a", "emby_username": "alice", "replaced": False}, admin_user.id,
    )]


async def test_whoever_came_in_under_the_former_link_is_out(admin_client, db_session):
    user = await add_member(
        db_session, emby_id="emby-gone", avatar_url="/api/emby/user-image/emby-gone", email="kept@example.com",
    )
    other = await add_member(db_session, "member-b", emby_id="emby-id-b")
    await add_phone(db_session, user)
    await add_phone(db_session, other)
    before = datetime.now(UTC) - timedelta(seconds=1)

    assert (await post_links(admin_client, ((await profile_of(db_session, user)).id, "emby-id-a")))["linked"] == 1

    profile = await profile_of(db_session, user)
    await db_session.refresh(user)
    assert profile.tokens_invalidated_at.replace(tzinfo=UTC) > before
    assert user.tokens_invalidated_at == profile.tokens_invalidated_at
    assert await phones_told(db_session) == [other.id]
    assert (profile.avatar_url, profile.email) == ("/api/emby/user-image/emby-id-a", "kept@example.com")
    assert (await trail_of(db_session, user))[0][1]["replaced"] is True


@pytest.mark.parametrize("given_away", [True, False], ids=["to another account", "for another Emby user"])
async def test_a_session_opened_as_the_account_was_switched_off_ends_with_the_link(
    admin_client, db_session, given_away,
):
    """Dated after the switch-off, it waited for the account to be switched on again."""
    left = await add_member(db_session, "bob", emby_id="emby-id-b", active=False, switched_off=True)
    await add_phone(db_session, left)
    admin_client.cookies.set("rq_token", create_access_token({"sub": "bob", "scope": "portal"}))
    other = await add_member(db_session, "member-b")
    chosen = (other, "emby-id-b") if given_away else (left, "emby-id-a")

    assert (await post_links(admin_client, ((await profile_of(db_session, chosen[0])).id, chosen[1])))["linked"] == 1
    await set_account_active(db_session, await profile_of(db_session, left), left, active=True, admin_user_id=None)

    assert (await admin_client.get("/api/portal/auth/me")).status_code == 401
    assert await phones_told(db_session) == []


async def test_a_picture_the_member_chose_stays(admin_client, db_session):
    user = await add_member(db_session, emby_id="emby-gone", avatar_url="/chosen.png")

    await post_links(admin_client, ((await profile_of(db_session, user)).id, "emby-id-a"))

    assert (await profile_of(db_session, user)).avatar_url == "/chosen.png"


async def test_an_account_never_let_in_does_not_start_reading_as_switched_off(admin_client, db_session):
    """The date that closes sessions is also what tells those two apart at sign-in."""
    user = await add_member(db_session, emby_id="emby-gone", account_active=False)

    await post_links(admin_client, ((await profile_of(db_session, user)).id, "emby-id-a"))

    profile = await profile_of(db_session, user)
    assert (profile.emby_user_id, profile.tokens_invalidated_at) == ("emby-id-a", None)


async def test_the_new_emby_user_enters_and_the_former_one_no_longer_does(admin_client, db_session):
    user = await add_member(db_session, "member-a", emby_id="emby-id-b")

    await post_links(admin_client, ((await profile_of(db_session, user)).id, "emby-id-a"))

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
    profile = await profile_of(db_session, admin_user)

    answer = await post_links(admin_client, (profile.id, "emby-id-a"))

    assert await _panel(admin_client, profile) == (False, True)
    assert answer == {"ok": True, "linked": 0, "refused": [{"profile_id": profile.id, "error": "link_local_account"}]}
    assert (await profile_of(db_session, admin_user)).emby_user_id == emby_id
    assert await trail_of(db_session, admin_user) == []


@pytest.mark.parametrize(("role", "emby_id"), [
    ("viewer", None), ("viewer", "emby-gone"), ("admin", None), ("admin", "emby-id-a"),
])
async def test_any_other_local_account_is_an_emby_one_once_linked(admin_client, db_session, role, emby_id):
    """Made by hand in an earlier version: its password never opened anything."""
    user = await add_member(db_session, source="local", role=role, emby_id=emby_id)
    profile = await profile_of(db_session, user)

    assert await _panel(admin_client, profile) == (True, role == "admin")
    assert (await post_links(admin_client, (profile.id, "emby-id-a")))["linked"] == 1

    profile = await profile_of(db_session, user)
    assert (profile.emby_user_id, profile.source) == ("emby-id-a", "emby")
    with media_server(ACCEPTED):
        assert (await authenticate_emby_user(db_session, "alice", "any"))["user"].id == user.id


async def test_a_deleted_account_is_never_linked(admin_client, db_session):
    user = await add_member(db_session, active=False, switched_off=True, deleted_at=datetime.now(UTC))
    profile = await profile_of(db_session, user)

    answer = await post_links(admin_client, (profile.id, "emby-id-a"))

    assert await _panel(admin_client, profile) == (False, False)
    assert answer["refused"] == [{"profile_id": profile.id, "error": "link_deleted_account"}]


async def test_two_accounts_on_one_emby_user_are_told_apart_by_linking_one(admin_client, db_session):
    """An earlier sync gave both the id. The one chosen keeps it, the other is signed out."""
    chosen = await add_member(db_session, "alicia", emby_id="emby-id-a")
    other = await add_member(db_session, "alice", emby_id="emby-id-a")
    await add_phone(db_session, chosen)
    await add_phone(db_session, other)

    assert (await post_links(admin_client, ((await profile_of(db_session, chosen)).id, "emby-id-a")))["linked"] == 1

    kept, left = await profile_of(db_session, chosen), await profile_of(db_session, other)
    await db_session.refresh(other)
    assert (kept.emby_user_id, kept.tokens_invalidated_at) == ("emby-id-a", None)
    assert left.emby_user_id is None
    assert left.tokens_invalidated_at is not None
    assert left.tokens_invalidated_at == other.tokens_invalidated_at
    assert await phones_told(db_session) == [chosen.id]
    assert [(action, payload) for action, payload, _ in await trail_of(db_session, other)] == [(LINK_CHANGED, None)]
    with media_server(ACCEPTED):
        assert (await authenticate_emby_user(db_session, "alice", "any"))["user"].id == chosen.id


@pytest.mark.parametrize("erased", [("emby-id-a", None), (None, "Alice")])
async def test_someone_erased_at_their_request_is_never_linked(admin_client, db_session, erased):
    profile = await profile_of(db_session, await add_member(db_session))
    await _erase(db_session, *erased)

    answer = await post_links(admin_client, (profile.id, "emby-id-a"))

    assert answer["refused"] == [{"profile_id": profile.id, "error": "link_erased_identity"}]


async def test_what_is_no_longer_there_is_refused_and_the_others_linked(admin_client, db_session):
    user = await add_member(db_session)
    profile_id = (await profile_of(db_session, user)).id

    answer = await post_links(admin_client, (profile_id, "emby-gone"), (99999, "emby-id-b"), (profile_id, "emby-id-a"))

    assert answer == {"ok": True, "linked": 1, "refused": [
        {"profile_id": profile_id, "error": "user_not_found"}, {"profile_id": 99999, "error": "profile_not_found"},
    ]}
    assert (await profile_of(db_session, user)).emby_user_id == "emby-id-a"


async def test_two_members_cannot_be_given_the_same_one_at_once(admin_client, db_session):
    first = await profile_of(db_session, await add_member(db_session, "member-a"))
    second = await profile_of(db_session, await add_member(db_session, "member-b"))

    answer = await post_links(admin_client, (first.id, "emby-id-a"), (second.id, "emby-id-a"))

    assert answer == {"ok": True, "linked": 1, "refused": [{"profile_id": second.id, "error": "link_held"}]}


async def test_the_link_already_there_changes_nothing(admin_client, db_session):
    user = await add_member(db_session, emby_id="emby-id-a")

    assert (await post_links(admin_client, ((await profile_of(db_session, user)).id, "emby-id-a")))["linked"] == 1

    assert (await profile_of(db_session, user)).tokens_invalidated_at is None
    assert await trail_of(db_session, user) == []


async def test_a_switched_off_account_of_the_same_name_no_longer_refuses_the_person(
    admin_client, admin_user, db_session,
):
    left = await add_member(db_session, "alice", emby_id="emby-id-a", active=False, switched_off=True)
    user = await add_member(db_session, "member-b")

    assert (await post_links(admin_client, ((await profile_of(db_session, user)).id, "emby-id-a")))["linked"] == 1

    assert (await profile_of(db_session, left)).emby_user_id is None
    assert await trail_of(db_session, left) == [(LINK_CHANGED, None, admin_user.id)]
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
    member = await profile_of(db_session, await add_member(db_session))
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
    assert (await profile_of(db_session, local)).emby_user_id is None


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
