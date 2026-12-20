"""The Emby import never opens a second account for a name one already holds."""
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from models.portal.profile import UserProfile
from models.user import User
from services.portal.admin_users_emby import (
    import_selected_emby_users,
    list_unimported_emby_users,
)

pytestmark = pytest.mark.asyncio

EMBY_ID = "emby-alice"


def _emby_user(name: str, emby_id: str = EMBY_ID) -> dict:
    return {
        "Id": emby_id,
        "Name": name,
        "Policy": {"IsAdministrator": False, "IsDisabled": False},
    }


async def _member(db, username: str) -> User:
    """An account already there, with its portal profile and no Emby id yet."""
    user = User(
        username=username, hashed_password="x", is_active=True, must_change_password=False,
    )
    db.add(user)
    await db.flush()
    db.add(UserProfile(user_id=user.id, display_name=f"pseudo-{user.id}", account_active=True))
    await db.commit()
    return user


async def _import(db, emby_users: list[dict], ids: list[str]) -> dict:
    with patch(
        "services.portal.admin_users_emby.list_emby_users",
        new=AsyncMock(return_value=emby_users),
    ):
        return await import_selected_emby_users(db, emby_user_ids=ids, admin_user_id=None)


async def _usernames(db) -> list[str]:
    return sorted((await db.execute(select(User.username))).scalars().all())


@pytest.mark.parametrize("emby_name", ["Alice", "ALICE", " alice ", "alice"])
async def test_a_name_an_account_holds_is_skipped_whatever_its_case_or_spacing(
    db_session, emby_name,
):
    await _member(db_session, "alice")

    result = await _import(db_session, [_emby_user(emby_name)], [EMBY_ID])

    assert result == {"ok": True, "created": 0, "skipped": 1, "skipped_name_taken": 1}
    assert await _usernames(db_session) == ["alice"]


async def test_the_account_whose_name_was_claimed_is_left_untouched(db_session):
    member = await _member(db_session, "alice")

    await _import(db_session, [_emby_user("Alice")], [EMBY_ID])

    profiles = (await db_session.execute(
        select(UserProfile).where(UserProfile.user_id == member.id)
    )).scalars().all()
    assert len(profiles) == 1
    assert profiles[0].emby_user_id is None


async def test_two_emby_users_whose_names_are_twins_land_as_one_account(db_session):
    emby_users = [_emby_user("Alice", "emby-upper"), _emby_user("alice", "emby-lower")]

    result = await _import(db_session, emby_users, ["emby-upper", "emby-lower"])

    assert result == {"ok": True, "created": 1, "skipped": 1, "skipped_name_taken": 1}
    assert await _usernames(db_session) == ["Alice"]


async def test_the_import_window_hides_a_name_held_a_space_apart(db_session):
    # A play seen by the collector provisions the name as the media server spells it.
    await _member(db_session, "alice ")

    with patch(
        "services.portal.admin_users_emby.list_emby_users",
        new=AsyncMock(return_value=[_emby_user("alice")]),
    ):
        result = await list_unimported_emby_users(db_session)

    assert result["items"] == []
    assert result["total_emby"] == 1


async def test_a_free_name_is_still_imported(db_session):
    result = await _import(db_session, [_emby_user("alice")], [EMBY_ID])

    assert result == {"ok": True, "created": 1, "skipped": 0, "skipped_name_taken": 0}
    assert await _usernames(db_session) == ["alice"]
