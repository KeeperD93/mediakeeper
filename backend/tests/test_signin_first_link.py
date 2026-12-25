"""A member signs in for the first time while something else makes their link: their other
device, a film they start, an administrator."""
from functools import partial
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from models.portal.audit import AdminAuditLog
from models.portal.profile import UserProfile
from services.portal import admin_users_expiration, emby_auth
from services.portal.admin_users_links import link_emby_accounts
from services.portal.emby_auth import AccountNotLinked, authenticate_emby_user
from services.portal.user_import import ensure_user_for_emby_session
from tests._signin_media_server_helpers import ACCEPTED, add_member, media_server

pytestmark = pytest.mark.asyncio


@pytest.fixture
def between_two_reads(db_session, monkeypatch):
    """Run something on a session of its own once the sign-in has read an empty link, and
    before it asks the trail whether that link ever changed."""
    real = emby_auth.links_seen_changing

    def run(act):
        async def meanwhile(db, user_id):
            monkeypatch.setattr(emby_auth, "links_seen_changing", real)
            async with AsyncSession(db_session.bind, expire_on_commit=False) as elsewhere:
                await act(elsewhere)
            return await real(db, user_id)

        monkeypatch.setattr(emby_auth, "links_seen_changing", meanwhile)

    return run


async def _links(db) -> dict[int, str | None]:
    rows = await db.execute(select(UserProfile.user_id, UserProfile.emby_user_id))
    return {user_id: emby_id for user_id, emby_id in rows}


@pytest.mark.parametrize("arrives", [
    partial(authenticate_emby_user, username="member-a", password="any"),
    partial(ensure_user_for_emby_session, emby_username="member-a", emby_user_id="emby-id-a"),
], ids=["another device", "a film"])
async def test_a_link_made_for_them_meanwhile_lets_them_in(db_session, between_two_reads, arrives):
    """The trail tells of a change: the one that made this link theirs."""
    user = await add_member(db_session, "member-a")
    between_two_reads(arrives)

    with media_server(ACCEPTED):
        session = await authenticate_emby_user(db_session, "member-a", "any")

    assert (session["user"].id, session["profile"].emby_user_id) == (user.id, "emby-id-a")
    assert len((await db_session.scalars(select(AdminAuditLog))).all()) == 1


async def test_a_link_made_for_somebody_else_meanwhile_keeps_them_out(db_session, between_two_reads, monkeypatch):
    user = await add_member(db_session, "member-a")
    profile_id = await db_session.scalar(select(UserProfile.id).where(UserProfile.user_id == user.id))
    monkeypatch.setattr(
        "services.portal.admin_users_links.list_emby_users",
        AsyncMock(return_value=[{"Id": "emby-id-owner", "Name": "owner"}]),
    )
    between_two_reads(partial(link_emby_accounts, links=[(profile_id, "emby-id-owner")], admin_user_id=None))

    with media_server(ACCEPTED), pytest.raises(AccountNotLinked):
        await authenticate_emby_user(db_session, "member-a", "any")


async def test_whoever_just_got_their_link_is_read_again(db_session, between_two_reads, monkeypatch):
    """This session had read them without it: from memory, two members would share one Emby user."""
    older = await add_member(db_session, "member-a")
    chosen = await add_member(db_session, "member-b")
    read_before = await db_session.scalar(select(UserProfile).where(UserProfile.user_id == chosen.id))
    assert read_before.emby_user_id is None
    monkeypatch.setattr(
        "services.portal.admin_users_links.list_emby_users",
        AsyncMock(return_value=[{"Id": "emby-id-a", "Name": "member-a"}]),
    )
    between_two_reads(partial(link_emby_accounts, links=[(read_before.id, "emby-id-a")], admin_user_id=None))

    with media_server(ACCEPTED), pytest.raises(AccountNotLinked):
        await authenticate_emby_user(db_session, "member-a", "any")

    assert await _links(db_session) == {older.id: None, chosen.id: "emby-id-a"}


async def test_a_link_emptied_during_the_sign_in_is_not_written_again(db_session, monkeypatch):
    """Given to nobody else, only its absence tells that the account is no longer theirs."""
    user = await add_member(db_session, "member-a", emby_id="emby-id-a")

    async def emptied(*_):
        async with AsyncSession(db_session.bind, expire_on_commit=False) as elsewhere:
            await elsewhere.execute(update(UserProfile).values(emby_user_id=None))
            await elsewhere.commit()
        return False

    monkeypatch.setattr(admin_users_expiration, "expire_profile_if_due", emptied)
    with media_server(ACCEPTED), pytest.raises(AccountNotLinked):
        await authenticate_emby_user(db_session, "member-a", "any")

    assert await _links(db_session) == {user.id: None}


async def test_an_account_gone_meanwhile_is_refused_like_any_other(db_session, between_two_reads):
    user = await add_member(db_session, "member-a", emby_id="emby-id-owner")

    async def goes(db):
        await db.execute(delete(UserProfile).where(UserProfile.user_id == user.id))
        await db.commit()

    between_two_reads(goes)
    with media_server(ACCEPTED), pytest.raises(AccountNotLinked):
        await authenticate_emby_user(db_session, "member-a", "any")
