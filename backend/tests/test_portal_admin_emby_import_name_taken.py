"""Twin names: neither the import nor a play ever opens a second account for a name one
already holds, and a play never provisions one only its surrounding spaces tell apart."""
import unicodedata
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from models.portal.profile import UserProfile
from models.user import User
from services.portal.admin_users_emby import (
    import_selected_emby_users,
    list_unimported_emby_users,
)
from services.portal.user_import import (
    ensure_user_for_emby_session,
    find_account_for_emby_user,
)

pytestmark = pytest.mark.asyncio

EMBY_ID = "emby-alice"
# The same name, its accent spelled the two ways a reader cannot tell apart.
COMPOSED = unicodedata.normalize("NFC", "Élodie")
DECOMPOSED = unicodedata.normalize("NFD", "Élodie")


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


@pytest.mark.parametrize(
    ("held", "seen"),
    [
        (COMPOSED, COMPOSED.lower()),
        (COMPOSED, DECOMPOSED),
        (DECOMPOSED, COMPOSED),
    ],
)
async def test_an_accent_never_opens_a_second_account(db_session, held, seen):
    await _member(db_session, held)

    result = await _import(db_session, [_emby_user(seen)], [EMBY_ID])

    assert result == {"ok": True, "created": 0, "skipped": 1, "skipped_name_taken": 1}
    assert await _usernames(db_session) == [held]


@pytest.mark.parametrize("emby_id", [EMBY_ID, None])
@pytest.mark.parametrize(("held", "seen"), [(COMPOSED, COMPOSED.lower()), (COMPOSED, DECOMPOSED), (DECOMPOSED, COMPOSED)])
async def test_an_accent_never_makes_a_play_open_a_second_account(db_session, held, seen, emby_id):
    """The import and the link by name wait for them; the play is nobody's meanwhile."""
    await _member(db_session, held)

    assert await ensure_user_for_emby_session(db_session, emby_username=seen, emby_user_id=emby_id) is None

    # The caller goes on with other plays: the lock every sign-in waits for is back by then.
    assert not db_session.in_transaction()
    assert await _usernames(db_session) == [held]


async def test_the_import_window_hides_a_name_held_with_the_other_accent_spelling(db_session):
    await _member(db_session, COMPOSED)

    with patch(
        "services.portal.admin_users_emby.list_emby_users",
        new=AsyncMock(return_value=[_emby_user(DECOMPOSED)]),
    ):
        result = await list_unimported_emby_users(db_session)

    assert result["items"] == []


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


async def test_a_play_provisions_the_name_without_its_surrounding_spaces(db_session):
    user = await ensure_user_for_emby_session(
        db_session, emby_username=" alice ", emby_user_id="emby-spaced",
    )

    assert user is not None
    assert user.username == "alice"
    assert await _usernames(db_session) == ["alice"]


async def test_a_play_whose_name_is_padded_finds_the_account_already_there(db_session):
    member = await _member(db_session, "alice")

    seen = await ensure_user_for_emby_session(
        db_session, emby_username=" alice ", emby_user_id="emby-spaced",
    )

    assert seen is not None
    assert seen.id == member.id
    assert await _usernames(db_session) == ["alice"]


async def test_the_account_resolver_reads_a_padded_name_as_the_account_without_spaces(
    db_session,
):
    # The watch-XP recalculation resolves accounts through this function and must answer
    # the account the collector paid, for the very same play.
    member = await _member(db_session, "alice")

    found = await find_account_for_emby_user(
        db_session, emby_username=" alice ", emby_user_id=None,
    )

    assert found is not None
    assert found.id == member.id


async def test_a_free_name_is_still_imported(db_session):
    result = await _import(db_session, [_emby_user("alice")], [EMBY_ID])

    assert result == {"ok": True, "created": 1, "skipped": 0, "skipped_name_taken": 0}
    assert await _usernames(db_session) == ["alice"]
