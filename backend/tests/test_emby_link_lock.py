"""Every sign-in through the media server waits for the lock on the Emby links: nothing slow,
a password to hash or a call to Emby, is done while somebody holds it."""
from functools import partial
from unittest.mock import AsyncMock

import bcrypt
import pytest

from core.security import (
    external_auth_password_hash,
    is_external_auth_only_password,
)
from models.user import User
from services.portal import emby_links
from services.portal.admin_users_emby import import_selected_emby_users
from services.portal.admin_users_links import link_emby_accounts, sync_emby_links
from services.portal.emby_auth import AccountNotLinked, authenticate_emby_user
from services.portal.user_import import ensure_user_for_emby_session
from tests._signin_media_server_helpers import accepted, add_member, media_server

pytestmark = pytest.mark.asyncio

NEW = ("erin", "frank")


@pytest.fixture
def steps(monkeypatch) -> list[str]:
    """What is done, in order: the lock taken, a password hashed, Emby called."""
    done: list[str] = []
    hashpw = bcrypt.hashpw

    def hashing(*args):
        done.append("hash")
        return hashpw(*args)

    async def listing(_):
        done.append("emby")
        return [{"Id": f"emby-{name}", "Name": name} for name in ("alice", *NEW)]

    monkeypatch.setattr(bcrypt, "hashpw", hashing)
    monkeypatch.setattr(emby_links, "lock_until_commit", AsyncMock(side_effect=lambda *_: done.append("lock")))
    for module in ("admin_users_emby", "admin_users_links"):
        monkeypatch.setattr(f"services.portal.{module}.list_emby_users", listing)
    external_auth_password_hash.cache_clear()
    return done


async def _sign_in(db, name):
    with media_server(accepted(name, f"emby-{name}")):
        await authenticate_emby_user(db, name, "any")


@pytest.mark.parametrize("act", [
    pytest.param(partial(import_selected_emby_users, emby_user_ids=[f"emby-{n}" for n in NEW], admin_user_id=None),
                 id="importing accounts"),
    pytest.param(partial(ensure_user_for_emby_session, emby_username="erin", emby_user_id="emby-erin"),
                 id="the first play of somebody new"),
    pytest.param(partial(link_emby_accounts, links=[(1, "emby-alice")], admin_user_id=None), id="linking"),
    pytest.param(partial(sync_emby_links, admin_user_id=None), id="syncing"),
    pytest.param(partial(_sign_in, name="alice"), id="signing in"),
])
async def test_nothing_slow_is_done_under_the_lock(db_session, steps, act):
    await add_member(db_session, "alice")
    steps.clear()

    await act(db_session)

    assert steps.count("lock") == 1
    assert steps[-1] == "lock"


async def test_imported_accounts_still_hold_the_placeholder_password(db_session, steps):
    await import_selected_emby_users(db_session, emby_user_ids=[f"emby-{n}" for n in NEW], admin_user_id=None)

    assert steps.count("hash") == 1
    imported = [await db_session.get(User, user_id) for user_id in (1, 2)]
    assert [user.username for user in imported] == list(NEW)
    assert all(is_external_auth_only_password(user.hashed_password) for user in imported)


async def test_a_refused_sign_in_gives_the_lock_back_before_its_answer_goes_out(db_session, monkeypatch):
    """The session of a request stays open until the last byte is sent, at the reader's pace."""
    await add_member(db_session, "alice", emby_id="emby-alice")
    monkeypatch.setattr("services.portal.emby_auth.hold_link", AsyncMock(return_value=False))

    with pytest.raises(AccountNotLinked):
        await _sign_in(db_session, "alice")

    assert not db_session.in_transaction()
