"""What this side knows of who is disabled on the media server follows it: at each check, and as
soon as somebody signs in. The accounts closed here are left as they are."""
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update

from models.portal.profile import UserProfile
from services.portal import emby_access_check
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


@pytest.mark.parametrize("here", [True, False])
async def test_a_lockout_after_wrong_passwords_tells_nothing(db_session, emby, here):  # noqa: F811
    """The media server may then say its user is disabled, for a moment."""
    await _add(db_session, emby, "alice", there=True, here=here)
    emby.locked_out["emby-alice"] = 111

    await check_emby_accounts(db_session)

    assert await _copies(db_session) == {"alice": here}


@pytest.mark.parametrize("meanwhile", [{"emby_is_disabled": True}, {"emby_user_id": "emby-new"}, {"account_active": False}])
async def test_what_changed_while_the_server_was_asked_is_kept(db_session, emby, monkeypatch, meanwhile):  # noqa: F811
    """The administrator disables them, links them to somebody else or closes the account."""
    before = not meanwhile.get("emby_is_disabled", False)
    await _add(db_session, emby, "alice", there=not before, here=before)
    real = emby_access_check.list_emby_users

    async def changed(db):
        listed = await real(db)
        await db.execute(update(UserProfile).values(**meanwhile).execution_options(synchronize_session=False))
        await db.commit()
        return listed

    monkeypatch.setattr(emby_access_check, "list_emby_users", changed)
    await check_emby_accounts(db_session)

    assert await _copies(db_session) == {"alice": meanwhile.get("emby_is_disabled", before)}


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
