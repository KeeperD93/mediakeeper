"""What an Emby user brought to an account is theirs: it leaves the account with the link."""
import json
from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from constants.notifications import NOTIF_NEW_DEVICE, NOTIF_SIGN_IN_REFUSED
from models.portal.account_sign_in import AccountSignIn
from services.portal import daily_digest_cache
from services.portal.account_notifications import tell_of_refused_tries
from services.portal.admin_users_expiration import expire_due_users
from services.portal.admin_users_links import link_emby_accounts, sync_emby_links
from services.portal.gdpr import _collect_full_user_data
from tests._admin_emby_links_helpers import emby_users, profile_of  # noqa: F401 -- fixture
from tests._detached_notices_helpers import let_them_run, settle, told
from tests._signin_media_server_helpers import (
    accepted,
    add_member,
    media_server,
    sign_in,
)

pytestmark = pytest.mark.asyncio

COMPUTER = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/1.2.3 Safari/537.36"
PHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 1_2 like Mac OS X) Version/1.2 Mobile Safari/604.1"
ALICE_PICTURE, BOB_PICTURE = "/api/emby/user-image/emby-id-a", "/api/emby/user-image/emby-id-b"


@pytest.fixture(autouse=True)
def notices(db_session, monkeypatch) -> None:
    let_them_run(db_session, monkeypatch)


@pytest.fixture
def signs_in(client):
    async def enter(name: str, emby_id: str, agent: str) -> None:
        client.headers["user-agent"] = agent
        with media_server(accepted(name, emby_id)):
            assert (await sign_in(client, name)).status_code == 200
        await settle()
    return enter


async def _link(db, user, emby_id: str, *, taken_from=()) -> None:
    answer = await link_emby_accounts(
        db, [((await profile_of(db, user)).id, emby_id)], admin_user_id=None,
        taken_from=[(await profile_of(db, other)).id for other in taken_from],
    )
    assert answer["linked"] == 1


async def _signed_in_with(db, user) -> list[tuple]:
    rows = await db.execute(select(AccountSignIn.name, AccountSignIn.device).where(AccountSignIn.user_id == user.id))
    return [tuple(row) for row in rows]


@pytest.mark.parametrize("taken_back", [True, False], ids=["for an account of their own", "for the member's own Emby user"])
async def test_an_emby_user_takes_back_what_they_brought(db_session, signs_in, taken_back):
    """Linked to Alice's by mistake, Bob kept her picture, had her email and her devices in his
    archive, and heard of the tries refused under her name."""
    alice, bob = [await add_member(db_session, name) for name in ("alice", "bob")]
    await _link(db_session, bob, "emby-id-a")
    await signs_in("alice", "emby-id-a", PHONE)

    if taken_back:
        await _link(db_session, alice, "emby-id-a", taken_from=[bob])
    else:
        await _link(db_session, bob, "emby-id-b")

    profile = await profile_of(db_session, bob)
    assert profile.avatar_url == (None if taken_back else BOB_PICTURE)
    assert (profile.email, profile.last_login_ip, profile.last_login_user_agent) == (None, None, None)
    archive = json.dumps(await _collect_full_user_data(db_session, bob, profile))
    assert [trace for trace in ("alice", "emby-id-a", "iPhone") if trace in archive] == []
    await tell_of_refused_tries(db_session, "alice")
    assert [notice.user_id for notice in await told(db_session, NOTIF_SIGN_IN_REFUSED)] == [alice.id]


async def test_whoever_signs_in_next_is_not_compared_with_them(db_session, signs_in):
    bob = await add_member(db_session, "bob")
    await _link(db_session, bob, "emby-id-a")
    await signs_in("alice", "emby-id-a", PHONE)
    await _link(db_session, bob, "emby-id-b")

    await signs_in("bob", "emby-id-b", COMPUTER)

    assert await _signed_in_with(db_session, bob) == [("bob", "Chrome · Windows")]
    assert await told(db_session, NOTIF_NEW_DEVICE) == []


async def test_what_the_member_had_of_their_own_stays(db_session, signs_in):
    alice = await add_member(db_session, "alice")
    bob = await add_member(
        db_session, "bob", emby_id="emby-id-b", email="bob@example.com", avatar_url="/chosen.png",
    )
    await signs_in("bob", "emby-id-b", COMPUTER)
    await _link(db_session, bob, "emby-id-a")
    await signs_in("alice", "emby-id-a", PHONE)

    await _link(db_session, alice, "emby-id-a", taken_from=[bob])

    profile = await profile_of(db_session, bob)
    assert (profile.email, profile.avatar_url) == ("bob@example.com", "/chosen.png")
    assert await _signed_in_with(db_session, bob) == [("bob", "Chrome · Windows")]


async def test_the_same_person_under_another_id_keeps_everything(db_session, signs_in):
    """Emby was reinstalled. They sign in there under another name than their account's."""
    user = await add_member(db_session, "member-a", emby_id="emby-gone", email="alice@example.com")
    await signs_in("alice", "emby-gone", PHONE)

    await _link(db_session, user, "emby-id-a")
    await signs_in("alice", "emby-id-a", PHONE)

    profile = await profile_of(db_session, user)
    assert (profile.email, profile.avatar_url) == ("alice@example.com", ALICE_PICTURE)
    assert await _signed_in_with(db_session, user) == [("alice", "Safari · iPhone")]
    assert await told(db_session, NOTIF_NEW_DEVICE) == []


async def test_an_administrator_signed_in_by_their_own_password_keeps_the_trace_of_it(db_session):
    """An earlier version left Alice's id on their local account, where it opens nothing."""
    boss = await add_member(
        db_session, "boss", emby_id="emby-id-a", source="local", role="admin", avatar_url=ALICE_PICTURE,
        email="alice@example.com", last_login_ip="198.51.100.1", last_login_user_agent=COMPUTER,
        last_login_at=datetime.now(UTC),
    )
    alice = await add_member(db_session, "alice")

    await _link(db_session, alice, "emby-id-a")

    profile = await profile_of(db_session, boss)
    assert (profile.avatar_url, profile.email) == (None, None)
    assert (profile.last_login_ip, profile.last_login_user_agent) == ("198.51.100.1", COMPUTER)


async def test_an_account_without_a_link_shows_no_emby_picture(db_session):
    """An earlier sync had changed its link and left the picture of the one before."""
    bob = await add_member(db_session, "bob", emby_id="emby-id-a", avatar_url="/api/emby/user-image/emby-gone")
    alice = await add_member(db_session, "alice")

    await _link(db_session, alice, "emby-id-a", taken_from=[bob])

    assert (await profile_of(db_session, bob)).avatar_url is None


async def test_the_state_of_an_emby_user_leaves_with_the_link(db_session):
    """Alice is blocked on Emby. Once her link is taken back, Bob is not, wherever he is shown."""
    alice, bob = [await add_member(db_session, name) for name in ("alice", "bob")]
    await _link(db_session, bob, "emby-id-a")
    assert (await profile_of(db_session, bob)).emby_is_disabled is True

    await _link(db_session, alice, "emby-id-a", taken_from=[bob])

    assert (await profile_of(db_session, bob)).emby_is_disabled is None
    assert (await profile_of(db_session, alice)).emby_is_disabled is True


async def test_an_expired_account_that_loses_its_link_is_left_alone(db_session):
    """Closed, and blocked on Emby, before the link went to another member."""
    alice = await add_member(db_session, "alice")
    bob = await add_member(
        db_session, "bob", emby_id="emby-id-a", active=False, account_active=False, switched_off=True,
        emby_is_disabled=True, access_end_date=datetime(2026, 1, 1, tzinfo=UTC),
    )
    await _link(db_session, alice, "emby-id-a")

    assert (await expire_due_users(db_session))["processed"] == 0
    assert (await profile_of(db_session, bob)).emby_user_id is None


async def test_linking_again_an_account_that_kept_the_picture_of_a_former_link_gives_it_theirs(db_session):
    bob = await add_member(db_session, "bob", avatar_url=ALICE_PICTURE)

    await _link(db_session, bob, "emby-id-b")

    assert (await profile_of(db_session, bob)).avatar_url == BOB_PICTURE


@pytest.mark.parametrize("synced", [True, False], ids=["syncing", "linking"])
async def test_the_picture_of_a_former_link_leaves_the_podiums_at_once(db_session, synced):
    """The summary of the day is kept an hour, with the picture of the members it ranks."""
    alice = await add_member(db_session, "alice", emby_id="emby-id-a", avatar_url=BOB_PICTURE)
    daily_digest_cache.put(alice.id, "2026-12-23", "fr", {"podium": [BOB_PICTURE]})

    if synced:
        await sync_emby_links(db_session, admin_user_id=None)
    else:
        await _link(db_session, alice, "emby-id-a")

    assert daily_digest_cache.get(alice.id, "2026-12-23", "fr") is None
