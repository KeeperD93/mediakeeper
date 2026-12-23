"""The "Sync Emby ids" action fills the empty links of the members, and only reports the ones
it would have to change: whoever holds the link enters the account."""
from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select, update

from core.security import create_access_token
from models.portal.audit import AdminAuditLog
from models.portal.profile import UserProfile
from models.user import User
from services.portal import admin_users_expiration
from services.portal.admin_users_links import link_emby_accounts, sync_emby_links
from services.portal.gdpr_erased import _identity_keys
from services.portal.xp import account_earns
from services.settings import set_setting

pytestmark = pytest.mark.asyncio

ALICE = {"Id": "emby-67890", "Name": "alice", "ConnectUserName": "alice@example.com", "Policy": {"IsDisabled": False}}
ADMIN = {"Id": "emby-12345", "Name": "admin", "ConnectUserName": "admin@example.com", "Policy": {"IsDisabled": True}}


@pytest.fixture
def emby(monkeypatch):
    """Sets what the media server lists."""
    def lists(*users: dict) -> None:
        monkeypatch.setattr(
            "services.portal.admin_users_links.list_emby_users", AsyncMock(return_value=list(users)),
        )
    return lists


async def _member(
    db, name: str, emby_user_id: str | None = None, *, source: str = "emby", role: str = "viewer",
    account_active: bool = True, **profile,
) -> UserProfile:
    user = User(username=name, hashed_password="x", is_active=True, must_change_password=False)
    db.add(user)
    await db.flush()
    created = UserProfile(
        user_id=user.id, display_name=name, role=role, account_active=account_active, source=source,
        emby_user_id=emby_user_id, **profile,
    )
    db.add(created)
    await db.commit()
    return created


async def _sync(db) -> dict:
    result = await sync_emby_links(db, admin_user_id=1)
    db.expire_all()
    return result


async def _links(db) -> dict[str, str | None]:
    rows = await db.execute(select(User.username, UserProfile.emby_user_id).join(User, User.id == UserProfile.user_id))
    return dict(rows.all())


def _shown(result: dict) -> list[tuple]:
    return [
        (row["username"], row["emby_user_id"], row["gone"], row["linked_to"],
         ", ".join(holder["username"] for holder in row["holders"]) or None)
        for row in result["changes"]
    ]


def _releases(result: dict) -> list[tuple]:
    return [(row["username"], [other["username"] for other in row["releases"]]) for row in result["changes"]]


async def test_an_account_its_own_password_opens_is_never_linked(db_session, emby):
    admin = await _member(db_session, "admin", source="local", role="admin")
    alice = await _member(db_session, "alice")
    admin_id, alice_id = admin.user_id, alice.user_id
    emby(ADMIN, ALICE)

    result = await _sync(db_session)

    assert (result["updated"], result["already_linked"], result["unmatched"], result["changes"]) == (1, 0, 0, [])
    assert await _links(db_session) == {"admin": None, "alice": "emby-67890"}
    assert await account_earns(db_session, admin_id) is False
    assert await account_earns(db_session, alice_id) is True


@pytest.mark.parametrize("written_since", [None, "emby-67890"])
async def test_a_member_s_account_made_by_hand_is_an_emby_one_from_then_on(db_session, emby, written_since):
    alice = await _member(db_session, "alice", written_since, source="local")
    user_id = alice.user_id
    emby(ALICE)

    result = await _sync(db_session)

    await db_session.refresh(alice)
    assert (result["updated"], result["changes"], alice.emby_user_id, alice.source) == (1, [], "emby-67890", "emby")
    assert await account_earns(db_session, user_id) is True


@pytest.mark.parametrize("account", [
    {}, {"source": "local"}, {"source": "local", "emby_user_id": "emby-67890"},
])
async def test_an_administrator_is_never_linked_by_name_alone(db_session, emby, account):
    await _member(db_session, "alice", role="admin", **account)
    emby(ALICE)

    result = await _sync(db_session)

    row = result["changes"][0]
    assert (row["emby_user_id"], row["administrator"], row["gone"], row["linked_to"]) == ("emby-67890", True, False, None)
    assert await _links(db_session) == {"alice": account.get("emby_user_id")}


async def test_an_account_whose_link_was_taken_away_is_not_given_another_by_name(db_session, emby):
    alice = await _member(db_session, "alice", "emby-67890")
    (await db_session.get(User, alice.user_id)).is_active = False
    alice_m = await _member(db_session, "alice.m")
    emby(ALICE)
    assert (await link_emby_accounts(db_session, [(alice_m.id, "emby-67890")], admin_user_id=1))["linked"] == 1
    db_session.expire_all()
    emby({**ALICE, "Name": "alice.m"}, {"Id": "emby-newcomer", "Name": "alice"})

    result = await _sync(db_session)

    assert _shown(result) == [("alice", "emby-newcomer", False, None, None)]
    await db_session.refresh(alice)
    assert alice.emby_user_id is None


async def test_an_empty_link_is_filled_and_leaves_a_trace(db_session, emby):
    alice = await _member(db_session, "Alice")
    user_id = alice.user_id
    emby(ALICE)

    result = await _sync(db_session)

    assert (result["updated"], result["emails_synced"], result["disabled_synced"]) == (1, 1, 1)
    await db_session.refresh(alice)
    assert (alice.emby_user_id, alice.emby_is_disabled, alice.email) == ("emby-67890", False, "alice@example.com")
    trail = (await db_session.execute(select(AdminAuditLog))).scalar_one()
    assert (trail.target_user_id, trail.admin_user_id, trail.action) == (user_id, 1, "user.emby_link_changed")


@pytest.mark.parametrize(("login", "emby_name"), [("\u00c9lodie", " e\u0301lodie"), ("E\u0301lodie", "\u00e9lodie")])
async def test_a_name_is_matched_whatever_its_accents_are_made_of(db_session, emby, login, emby_name):
    """The import takes the two spellings for one name: the sync must find the same member."""
    await _member(db_session, login)
    emby({"Id": "emby-elodie", "Name": emby_name})

    assert (await _sync(db_session))["updated"] == 1
    assert await _links(db_session) == {login: "emby-elodie"}


async def test_after_a_reinstall_every_link_waits_for_the_administrator(db_session, emby):
    for name in ("alice", "bob"):
        await _member(db_session, name, f"former-{name}")
    emby(ALICE, {"Id": "emby-bob", "Name": "Bob"})

    result = await _sync(db_session)

    assert _shown(result) == [("alice", "emby-67890", True, None, None), ("bob", "emby-bob", True, None, None)]
    assert (result["updated"], result["already_linked"], result["unmatched"]) == (0, 0, 0)
    assert await _links(db_session) == {"alice": "former-alice", "bob": "former-bob"}
    assert (await db_session.scalars(select(AdminAuditLog))).all() == []

    chosen = [(row["profile_id"], row["emby_user_id"]) for row in result["changes"]]
    assert (await link_emby_accounts(db_session, chosen, admin_user_id=1))["linked"] == 2
    db_session.expire_all()
    assert await _links(db_session) == {"alice": "emby-67890", "bob": "emby-bob"}
    assert (await _sync(db_session))["changes"] == []


async def test_a_profile_nobody_uses_does_not_block_the_real_one(db_session, emby):
    """Emby reinstalled, the account first named Alice2: the collector made a profile for it."""
    alice = await _member(db_session, "Alice", "emby-old")
    await _member(db_session, "Alice2", "emby-new", account_active=False)
    alice_id = alice.id
    emby({"Id": "emby-new", "Name": "Alice"})

    result = await _sync(db_session)

    assert _shown(result) == [("Alice", "emby-new", True, None, None)]
    assert [(other["username"], other["state"]) for other in result["changes"][0]["releases"]] == [
        ("Alice2", "never_activated"),
    ]
    assert (await link_emby_accounts(db_session, [(alice_id, "emby-new")], admin_user_id=1))["linked"] == 1
    db_session.expire_all()
    assert await _links(db_session) == {"Alice": "emby-new", "Alice2": None}
    again = await _sync(db_session)
    assert (again["changes"], again["unmatched"]) == ([], 1)


async def test_accounts_that_share_an_emby_user_are_brought_up(db_session, emby):
    """An earlier sync gave Bob the id of Alice, who took his name on the media server."""
    alice = await _member(db_session, "alice", "emby-67890")
    await _member(db_session, "bob", "emby-67890")
    alice_id = alice.id
    emby({**ALICE, "Name": "bob"})

    result = await _sync(db_session)

    assert _shown(result) == [
        ("alice", "emby-67890", False, "bob", None), ("bob", "emby-67890", False, "bob", None),
    ]
    assert _releases(result) == [("alice", ["bob"]), ("bob", ["alice"])]
    assert [(row["shared"], row["preselected"]) for row in result["changes"]] == [(True, False)] * 2
    # Both come in as that Emby user: whether they are blocked there is copied to both.
    assert result["disabled_synced"] == 2
    assert (await link_emby_accounts(db_session, [(alice_id, "emby-67890")], admin_user_id=1))["linked"] == 1
    db_session.expire_all()
    assert await _links(db_session) == {"alice": "emby-67890", "bob": None}


async def test_a_switched_off_twin_is_brought_up_by_the_one_in_service(db_session, emby):
    await _member(db_session, "alicia", "emby-67890")
    twin = await _member(db_session, "alice", "emby-67890", account_active=False, tokens_invalidated_at=datetime.now(UTC))
    (await db_session.get(User, twin.user_id)).is_active = False
    await db_session.commit()
    emby(ALICE)

    assert _releases(await _sync(db_session)) == [("alicia", ["alice"])]


@pytest.mark.parametrize(("in_service", "copied"), [(True, False), (False, True)])
async def test_the_end_of_an_access_never_blocks_the_emby_user_of_a_member_in_service(
    db_session, emby, monkeypatch, in_service, copied,
):
    """Bob's access ended and closed the Emby user he shared, which was opened again for Alice."""
    blocked = AsyncMock(return_value={"ok": True})
    monkeypatch.setattr(admin_users_expiration, "set_emby_user_enabled", blocked)
    await _member(db_session, "alice", "emby-67890", account_active=in_service, email="alice@example.com")
    bob = await _member(
        db_session, "bob", "emby-67890", account_active=False, emby_is_disabled=True,
        access_end_date=datetime(2026, 1, 1, tzinfo=UTC),
    )
    await db_session.execute(update(User).where(User.id == bob.user_id).values(is_active=False))
    await db_session.commit()
    emby(ALICE)

    await _sync(db_session)
    await db_session.refresh(bob)
    assert (bob.emby_is_disabled, bob.email) == ((False, "alice@example.com") if copied else (True, None))
    await admin_users_expiration.expire_due_users(db_session)

    assert blocked.await_count == int(copied)


async def test_a_departure_and_a_newcomer_of_the_same_name_are_not_ticked(db_session, emby):
    """Ticked from the start, one click would give the newcomer the account they were refused."""
    await _member(db_session, "alice", "emby-alice-gone", role="admin")
    await _member(db_session, "bob", "emby-bob")
    emby(ALICE, {"Id": "emby-bob", "Name": "bob"})

    row = (await _sync(db_session))["changes"][0]

    assert (row["username"], row["gone"], row["administrator"], row["preselected"]) == ("alice", True, True, False)


@pytest.mark.parametrize("others", [
    {},
    {"bob": "emby-bob-gone"},
    {"bob": "emby-alice-gone"},
    {"carol": "emby-carol-gone"},
], ids=["alone", "another left too", "a link they shared", "another who never came in"])
async def test_a_single_link_that_died_does_not_read_as_a_reinstall(db_session, emby, others):
    """Ticked from the start, one click would give the account, its role included, to a newcomer."""
    await _member(db_session, "alice", "emby-alice-gone", role="admin")
    for name, link in others.items():
        await _member(db_session, name, link, account_active=name != "carol")
    emby(ALICE, {"Id": "emby-carol", "Name": "carol"}, {"Id": "emby-newcomer", "Name": "dave"})

    row = (await _sync(db_session))["changes"][0]

    assert (row["username"], row["gone"], row["preselected"]) == ("alice", True, False)


async def test_a_reinstall_ticks_the_members_in_service_whose_new_emby_user_is_free(db_session, emby):
    for name in ("alice", "bob", "carol"):
        await _member(db_session, name, f"former-{name}")
    off = await _member(db_session, "dave", "former-dave")
    (await db_session.get(User, off.user_id)).is_active = False
    await _member(db_session, "carol.m", "emby-carol", account_active=False)  # by the collector, since
    emby(ALICE, *({"Id": f"emby-{name}", "Name": name} for name in ("bob", "carol", "dave")))

    result = await _sync(db_session)

    assert {row["username"]: row["preselected"] for row in result["changes"]} == {
        "alice": True, "bob": True, "carol": False, "dave": False,
    }


async def test_a_name_given_to_somebody_else_changes_nobody(db_session, emby):
    """Bob is now called Alice on the media server, and a newcomer is called Bob."""
    await _member(db_session, "Alice", "emby-alice-gone")
    await _member(db_session, "Bob", "emby-bob")
    emby({"Id": "emby-bob", "Name": "Alice"}, {"Id": "emby-newcomer", "Name": "Bob"})

    result = await _sync(db_session)

    assert await _links(db_session) == {"Alice": "emby-alice-gone", "Bob": "emby-bob"}
    assert _shown(result) == [
        ("Alice", "emby-bob", True, None, "Bob"), ("Bob", "emby-newcomer", False, "Alice", None),
    ]


async def test_a_member_renamed_on_emby_keeps_their_link_in_line(db_session, emby):
    alice = await _member(db_session, "alice", "emby-67890", email="kept@example.com")
    emby({**ALICE, "Name": "Alicia", "Policy": {"IsDisabled": True}})

    result = await _sync(db_session)

    assert (result["updated"], result["unmatched"], result["changes"]) == (1, 0, [])
    await db_session.refresh(alice)
    assert (alice.emby_is_disabled, alice.email) == (True, "kept@example.com")
    assert (await _sync(db_session))["already_linked"] == 1


@pytest.mark.parametrize(("picture", "shown"), [
    ("/api/emby/user-image/emby-gone", "/api/emby/user-image/emby-67890"), ("/chosen.png", "/chosen.png"), (None, None),
])
async def test_the_picture_of_a_former_link_gives_way_to_the_member_s(db_session, emby, picture, shown):
    """An earlier sync changed the link alone."""
    alice = await _member(db_session, "alice", "emby-67890", avatar_url=picture)
    emby(ALICE)

    await _sync(db_session)

    await db_session.refresh(alice)
    assert alice.avatar_url == shown
    assert (await _sync(db_session))["already_linked"] == 1


async def test_nothing_is_copied_from_a_namesake_the_account_is_not_linked_to(db_session, emby):
    alice = await _member(db_session, "alice", "emby-own")
    emby({"Id": "emby-own", "Name": "Alicia", "Policy": {"IsDisabled": False}}, {**ALICE, "Policy": {"IsDisabled": True}})

    await _sync(db_session)

    await db_session.refresh(alice)
    assert (alice.emby_user_id, alice.emby_is_disabled, alice.email) == ("emby-own", False, None)


async def test_a_name_two_members_answer_to_is_not_brought_up_when_both_links_work(db_session, emby):
    await _member(db_session, "alice", "emby-own")
    await _member(db_session, "bob", "emby-67890")
    emby({"Id": "emby-own", "Name": "Alicia"}, ALICE)

    assert (await _sync(db_session))["changes"] == []


async def test_an_empty_link_never_takes_an_emby_user_from_another_account(db_session, emby):
    await _member(db_session, "alice")
    left = await _member(db_session, "old-alice", "emby-67890")
    (await db_session.get(User, left.user_id)).is_active = False
    await db_session.commit()
    emby(ALICE)

    result = await _sync(db_session)

    assert _shown(result) == [("alice", "emby-67890", False, None, None)]
    assert _releases(result) == [("alice", ["old-alice"])]
    assert await _links(db_session) == {"alice": None, "old-alice": "emby-67890"}


@pytest.mark.parametrize("link", [None, "emby-gone"])
async def test_someone_erased_at_their_request_is_neither_linked_nor_offered(db_session, emby, link):
    """Renamed on the media server like a member since."""
    await _member(db_session, "alice", link)
    for key in _identity_keys("emby-67890", None):
        await set_setting(db_session, key, "1")
    emby(ALICE)

    result = await _sync(db_session)

    assert (result["unmatched"], result["changes"]) == (1, [])
    assert await _links(db_session) == {"alice": link}


async def test_a_deleted_account_is_left_alone(db_session, emby):
    await _member(db_session, "alice", deleted_at=datetime.now(UTC))
    emby(ALICE)

    result = await _sync(db_session)

    assert (result["updated"], result["unmatched"], result["changes"]) == (0, 0, [])
    assert await _links(db_session) == {"alice": None}


@pytest.mark.parametrize("capital", ["\u00c9lodie", "E\u0301lodie"])
async def test_two_accounts_a_capital_apart_wait_for_the_administrator(db_session, emby, capital):
    """Whichever came first, the other would be refused at the door, or worse, enter it."""
    await _member(db_session, capital)
    await _member(db_session, "\u00e9lodie")
    emby({"Id": "emby-elodie", "Name": "\u00e9lodie"})

    result = await _sync(db_session)

    assert await _links(db_session) == {capital: None, "\u00e9lodie": None}
    assert {row["username"]: row["emby_user_id"] for row in result["changes"]} == {
        capital: "emby-elodie", "\u00e9lodie": "emby-elodie",
    }


async def test_two_emby_users_a_capital_apart_are_told_by_their_spelling_and_left_to_the_administrator(db_session, emby):
    await _member(db_session, "\u00c9lodie")
    await _member(db_session, "bob", "emby-lower")
    emby({"Id": "emby-capital", "Name": "\u00c9lodie"}, {"Id": "emby-lower", "Name": "\u00e9lodie"})

    result = await _sync(db_session)

    assert _shown(result) == [("\u00c9lodie", "emby-capital", False, None, None)]
    assert await _links(db_session) == {"\u00c9lodie": None, "bob": "emby-lower"}


async def test_a_member_still_named_like_their_emby_user_is_not_brought_up_for_a_twin(db_session, emby):
    await _member(db_session, "\u00c9lodie", "emby-lower")
    emby({"Id": "emby-lower", "Name": "\u00e9lodie"}, {"Id": "emby-capital", "Name": "\u00c9lodie"})

    assert (await _sync(db_session))["changes"] == []


async def test_a_reinstall_ticks_nobody_whose_name_two_accounts_answer_to(db_session, emby):
    for name in ("\u00c9lodie", "\u00e9lodie", "alice", "bob"):
        await _member(db_session, name, f"former-{name}")
    emby(ALICE, {"Id": "emby-bob", "Name": "bob"}, {"Id": "emby-elodie", "Name": "\u00e9lodie"})

    result = await _sync(db_session)

    assert {row["username"]: row["preselected"] for row in result["changes"]} == {
        "alice": True, "bob": True, "\u00c9lodie": False, "\u00e9lodie": False,
    }


async def test_two_accounts_of_one_name_do_not_make_a_reinstall_by_themselves(db_session, emby):
    for name in ("\u00c9lodie", "\u00e9lodie", "alice"):
        await _member(db_session, name, f"former-{name}")
    emby(ALICE, {"Id": "emby-elodie", "Name": "\u00e9lodie"})

    assert not any(row["preselected"] for row in (await _sync(db_session))["changes"])


async def test_the_route_signs_the_trail_with_the_administrator(client, admin_user, db_session, emby):
    await _member(db_session, "alice")
    emby(ALICE)
    client.cookies.set("mk_token", create_access_token({"sub": admin_user.username, "scope": "admin"}))

    resp = await client.post("/api/portal/admin/users/emby/sync-ids")

    assert (resp.status_code, resp.json()["updated"], resp.json()["changes"]) == (200, 1, [])
    assert (await db_session.scalars(select(AdminAuditLog.admin_user_id))).one() == admin_user.id


async def test_no_answer_from_the_media_server_changes_nothing(db_session, emby):
    await _member(db_session, "alice", "emby-67890")
    emby()

    assert await _sync(db_session) == {"error": "no_source"}
