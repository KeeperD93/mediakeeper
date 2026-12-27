"""What this side knows of who is disabled on the media server follows it: at each check, and as
soon as somebody signs in. Those whose access is over are left as they are."""
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import httpx
import pytest
from sqlalchemy import event, select, update

from models.portal.profile import UserProfile
from services.portal import admin_users_expiration, emby_access_check
from services.portal.admin_users_expiration import expire_due_users
from services.portal.emby_access_check import check_emby_accounts
from tests._signin_media_server_helpers import (
    accepted,
    add_member,
    media_server,
    sign_in,
)
from tests.test_emby_access_check import emby  # noqa: F401 -- the same media server

pytestmark = pytest.mark.asyncio


async def _copies(db) -> dict[str, bool | None]:
    rows = await db.execute(select(UserProfile.display_name, UserProfile.emby_is_disabled))
    return dict(rows.tuples().all())


async def _add(db, server, name: str, *, there: bool, here: bool | None, **more):
    server.users[f"emby-{name}"] = there
    return await add_member(db, name, emby_id=f"emby-{name}", emby_is_disabled=here, **more)


async def test_a_check_brings_the_copy_in_line_both_ways(db_session, emby):  # noqa: F811
    await _add(db_session, emby, "alice", there=False, here=True)
    await _add(db_session, emby, "bob", there=True, here=False)
    await _add(db_session, emby, "carol", there=True, here=None)
    await _add(db_session, emby, "dave", there=False, here=None)

    await check_emby_accounts(db_session)

    assert await _copies(db_session) == {"alice": False, "bob": True, "carol": True, "dave": None}


async def test_an_access_over_and_opened_again_there_is_not_closed_by_the_check(db_session, emby):  # noqa: F811
    """An administrator did so by hand: brought in line, the next task would close it once more."""
    over = datetime.now(UTC) - timedelta(days=30)
    await _add(db_session, emby, "alice", there=False, here=True, active=False, account_active=False,
               switched_off=True, access_end_date=over)

    await check_emby_accounts(db_session)

    assert await _copies(db_session) == {"alice": True}
    assert (await expire_due_users(db_session))["processed"] == 0


async def test_the_end_of_an_access_extended_since_closes_whom_was_opened_there_by_hand(db_session, emby, monkeypatch):  # noqa: F811
    """Extended here, opened again there, and never here: they only use the media server."""
    await _add(db_session, emby, "alice", there=False, here=True, active=False, account_active=False,
               switched_off=True, access_end_date=datetime.now(UTC) + timedelta(days=30))
    await check_emby_accounts(db_session)
    assert await _copies(db_session) == {"alice": False}

    closed = AsyncMock(return_value={"ok": True})
    monkeypatch.setattr(admin_users_expiration, "set_emby_user_enabled", closed)
    await db_session.execute(update(UserProfile).values(access_end_date=datetime.now(UTC) - timedelta(minutes=1)))
    await db_session.commit()
    assert (await expire_due_users(db_session))["emby_disabled"] == 1
    closed.assert_awaited_once()


async def test_an_account_nobody_enters_does_not_follow_the_user_of_a_member(db_session, emby):  # noqa: F811
    await _add(db_session, emby, "alice", there=False, here=False)
    await add_member(db_session, "bob", emby_id="emby-alice", emby_is_disabled=True, active=False, account_active=False)

    await check_emby_accounts(db_session)

    assert await _copies(db_session) == {"alice": False, "bob": True}


@pytest.mark.parametrize("policy", [None, {}, {"IsAdministrator": False}], ids=repr)
async def test_a_user_listed_without_a_policy_tells_nothing(db_session, emby, policy):  # noqa: F811
    await _add(db_session, emby, "alice", there=False, here=True)
    emby.listing = httpx.Response(200, json=[{"Id": "emby-alice", "Name": "alice", "Policy": policy}])

    await check_emby_accounts(db_session)

    assert await _copies(db_session) == {"alice": True}


@pytest.mark.parametrize("here", [True, False])
async def test_a_lockout_after_wrong_passwords_tells_nothing(db_session, emby, here):  # noqa: F811
    """The media server may then say its user is disabled, for a moment."""
    await _add(db_session, emby, "alice", there=True, here=here)
    emby.locked_out["emby-alice"] = 111

    await check_emby_accounts(db_session)

    assert await _copies(db_session) == {"alice": here}


@pytest.mark.parametrize(("there", "here", "meanwhile", "kept"), [
    (True, None, {"emby_is_disabled": False}, False),
    (False, True, {"emby_user_id": "emby-new"}, True),
    (False, True, {"access_end_date": datetime(2026, 1, 1, tzinfo=UTC)}, True),
], ids=["opened again by the administrator", "linked to somebody else", "the access ended"])
async def test_what_changed_while_the_server_was_asked_is_kept(db_session, emby, monkeypatch, there, here, meanwhile, kept):  # noqa: F811
    await _add(db_session, emby, "alice", there=there, here=here)
    real = emby_access_check.list_emby_users

    async def changed(db):
        listed = await real(db)
        await db.execute(update(UserProfile).values(**meanwhile).execution_options(synchronize_session=False))
        await db.commit()
        return listed

    monkeypatch.setattr(emby_access_check, "list_emby_users", changed)
    await check_emby_accounts(db_session)

    assert await _copies(db_session) == {"alice": kept}


async def test_each_account_is_written_on_its_own(db_session, emby, monkeypatch):  # noqa: F811
    """Held together, this task and one that writes to them in another order would each wait for the other."""
    await _add(db_session, emby, "alice", there=False, here=True)
    await _add(db_session, emby, "bob", there=True, here=False)
    real, written = emby_access_check.list_emby_users, []
    count = lambda _session: written.append(1)  # noqa: E731 -- the very same one is taken off below

    async def then_count(db):
        listed = await real(db)
        event.listen(db.sync_session, "after_commit", count)
        return listed

    monkeypatch.setattr(emby_access_check, "list_emby_users", then_count)
    await check_emby_accounts(db_session)
    event.remove(db_session.sync_session, "after_commit", count)
    await db_session.rollback()

    assert len(written) == 2
    assert await _copies(db_session) == {"alice": False, "bob": True}


async def test_a_server_that_does_not_answer_changes_nothing(db_session, emby):  # noqa: F811
    await _add(db_session, emby, "alice", there=False, here=True)
    emby.listing = ConnectionError("down")

    await check_emby_accounts(db_session)

    assert await _copies(db_session) == {"alice": True}


async def test_whoever_the_server_lets_in_is_not_disabled_there(client, db_session):
    await add_member(db_session, "alice", emby_id="emby-alice", emby_is_disabled=True)

    with media_server(accepted("alice", "emby-alice")):
        assert (await sign_in(client, "alice", "any")).status_code == 200

    assert await _copies(db_session) == {"alice": False}
