"""Lazy provisioning of MediaKeeper accounts from Emby playback sessions.

A user observed by the playback collector who has no MediaKeeper row
yet should get one created on the spot. XP only lands once an admin
activates the account.
"""
from __future__ import annotations

import pytest
from sqlalchemy import func, select

from models.portal.profile import UserProfile
from models.user import User
from services.portal._pseudo_words import generate_pseudo
from services.portal.admin_users_constants import SOURCE_EMBY
from services.portal.user_import import ensure_user_for_emby_session
from services.portal.xp import account_earns


@pytest.mark.asyncio
async def test_ensure_user_creates_inactive_account_on_first_sight(db_session):
    user = await ensure_user_for_emby_session(
        db_session, emby_username="alice", emby_user_id="EMBY-123",
    )
    assert user is not None
    assert user.username == "alice"

    profile = (await db_session.execute(
        select(UserProfile).where(UserProfile.user_id == user.id)
    )).scalar_one_or_none()
    assert profile is not None
    assert profile.account_active is False
    assert profile.display_name_must_set is True
    assert profile.role == "viewer"
    assert profile.avatar_url == "/api/emby/user-image/EMBY-123"


@pytest.mark.asyncio
async def test_ensure_user_returns_existing_without_changes(db_session):
    first = await ensure_user_for_emby_session(
        db_session, emby_username="bob", emby_user_id="EMBY-777",
    )
    profile = (await db_session.execute(
        select(UserProfile).where(UserProfile.user_id == first.id)
    )).scalar_one()
    profile.display_name = "BobChosen"
    profile.display_name_must_set = False
    db_session.add(profile)
    await db_session.commit()

    again = await ensure_user_for_emby_session(
        db_session, emby_username="bob", emby_user_id="EMBY-777",
    )
    assert again.id == first.id

    refreshed = (await db_session.execute(
        select(UserProfile).where(UserProfile.user_id == first.id)
    )).scalar_one()
    assert refreshed.display_name == "BobChosen"
    assert refreshed.display_name_must_set is False


@pytest.mark.asyncio
async def test_ensure_user_prefers_stable_emby_id_over_session_name(db_session):
    user = User(
        username="portal-alice",
        hashed_password="x",
        is_active=True,
    )
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)

    db_session.add(UserProfile(
        user_id=user.id,
        display_name="Alice",
        role="viewer",
        account_active=True,
        emby_user_id="EMBY-42",
    ))
    await db_session.commit()

    found = await ensure_user_for_emby_session(
        db_session,
        emby_username="Alice From Emby",
        emby_user_id="EMBY-42",
    )

    assert found.id == user.id
    user_count = (await db_session.execute(
        select(func.count(User.id))
    )).scalar_one()
    assert user_count == 1


async def _logins(db) -> list[str]:
    return sorted((await db.execute(select(User.username))).scalars().all())


async def _add_emby_account(
    db, *, username: str, is_active: bool, account_active: bool, emby_user_id: str,
) -> int:
    user = User(username=username, hashed_password="x", is_active=is_active)
    db.add(user)
    await db.commit()
    await db.refresh(user)
    db.add(UserProfile(
        user_id=user.id,
        display_name=username,
        role="viewer",
        source=SOURCE_EMBY,
        account_active=account_active,
        emby_user_id=emby_user_id,
    ))
    await db.commit()
    return user.id


@pytest.mark.asyncio
async def test_ensure_user_picks_the_account_that_earns_on_a_shared_emby_id(db_session):
    """An old deactivated account (portal access still on) and a newer one
    never activated share one Emby GUID: only the newer one may earn, so the
    collector must pay it, whatever the ids and portal access say."""
    await _add_emby_account(
        db_session, username="alice-old", is_active=False,
        account_active=True, emby_user_id="EMBY-SHARED",
    )
    new_id = await _add_emby_account(
        db_session, username="alice-new", is_active=True,
        account_active=False, emby_user_id="EMBY-SHARED",
    )

    found = await ensure_user_for_emby_session(
        db_session, emby_username="alice", emby_user_id="EMBY-SHARED",
    )

    assert found.id == new_id
    assert await account_earns(db_session, found.id)


@pytest.mark.asyncio
async def test_the_name_pays_when_two_live_accounts_share_an_emby_id(db_session):
    """Two live profiles on one Emby GUID: the id no longer says who watched.

    It is the same line the trophies are drawn on, so the name on the play decides and
    the watch XP lands on the account that earns it.
    """
    first_id = await _add_emby_account(
        db_session, username="bob-first", is_active=True,
        account_active=False, emby_user_id="EMBY-TWIN",
    )
    second_id = await _add_emby_account(
        db_session, username="bob-second", is_active=True,
        account_active=True, emby_user_id="EMBY-TWIN",
    )

    for name, expected in (("bob-first", first_id), ("bob-second", second_id)):
        found = await ensure_user_for_emby_session(
            db_session, emby_username=name, emby_user_id="EMBY-TWIN",
        )
        assert found.id == expected, f"{name} must be paid, not the other holder"


@pytest.mark.asyncio
async def test_a_name_no_holder_carries_is_paid_to_nobody(db_session):
    """A third name on a shared GUID: the trophies read that play for neither holder,
    so it pays neither — and no account is invented to hold it. An Emby account carries
    one name at a time, so a name none of its holders answers to says nothing about who
    watched."""
    for username in ("bob-first", "bob-second"):
        await _add_emby_account(
            db_session, username=username, is_active=True,
            account_active=True, emby_user_id="EMBY-TWIN",
        )

    found = await ensure_user_for_emby_session(
        db_session, emby_username="zoe", emby_user_id="EMBY-TWIN",
    )

    assert found is None
    assert await _logins(db_session) == ["bob-first", "bob-second"]


@pytest.mark.asyncio
async def test_a_namesake_holding_another_emby_id_is_not_paid(db_session):
    """The stray name on a shared GUID belongs to a member with a GUID of their own.
    Their own plays are read under that GUID, never this one, so this play is not
    theirs to be paid for."""
    for username in ("bob-first", "bob-second"):
        await _add_emby_account(
            db_session, username=username, is_active=True,
            account_active=True, emby_user_id="EMBY-TWIN",
        )
    await _add_emby_account(
        db_session, username="zoe", is_active=True,
        account_active=True, emby_user_id="EMBY-OF-ZOE",
    )

    found = await ensure_user_for_emby_session(
        db_session, emby_username="zoe", emby_user_id="EMBY-TWIN",
    )

    assert found is None


@pytest.mark.parametrize("on_the_play", ["EMBY-TWIN", "EMBY-OF-THE-OLD-SERVER"])
@pytest.mark.asyncio
async def test_two_logins_apart_by_case_alone_answer_with_the_older(db_session, on_the_play):
    """Importing selected Emby users accepts a login the manual form refuses: ``Alice``
    beside ``alice``. Whether they hold the GUID on the play or hold none of it, the
    lookup answers with the older of the two — counting them instead would raise and
    abandon the whole pass of plays."""
    older = await _add_emby_account(
        db_session, username="Alice", is_active=True,
        account_active=True, emby_user_id="EMBY-TWIN",
    )
    await _add_emby_account(
        db_session, username="alice", is_active=True,
        account_active=True, emby_user_id="EMBY-TWIN",
    )

    found = await ensure_user_for_emby_session(
        db_session, emby_username="alice", emby_user_id=on_the_play,
    )

    assert found is not None and found.id == older


@pytest.mark.asyncio
async def test_an_id_no_profile_holds_pays_the_matching_login(db_session):
    """The media server was reinstalled: the old GUID is nobody's, the login claims it."""
    alice_id = await _add_emby_account(
        db_session, username="alice", is_active=True,
        account_active=True, emby_user_id="EMBY-NEW",
    )
    await _add_emby_account(
        db_session, username="bob", is_active=True,
        account_active=True, emby_user_id="EMBY-ALSO-NEW",
    )

    found = await ensure_user_for_emby_session(
        db_session, emby_username="alice", emby_user_id="EMBY-OF-THE-OLD-SERVER",
    )

    assert found.id == alice_id


@pytest.mark.asyncio
async def test_a_dead_holder_still_answers_for_its_id_alone(db_session):
    """One live holder and one switched off: the id still says who watched."""
    await _add_emby_account(
        db_session, username="alice-old", is_active=False,
        account_active=True, emby_user_id="EMBY-ONE-LIVE",
    )
    live_id = await _add_emby_account(
        db_session, username="alice-new", is_active=True,
        account_active=False, emby_user_id="EMBY-ONE-LIVE",
    )

    found = await ensure_user_for_emby_session(
        db_session, emby_username="a name neither of them carries",
        emby_user_id="EMBY-ONE-LIVE",
    )

    assert found.id == live_id


@pytest.mark.asyncio
async def test_ensure_user_backfills_emby_id_for_existing_username(db_session):
    user = User(
        username="carol",
        hashed_password="x",
        is_active=True,
    )
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)

    db_session.add(UserProfile(
        user_id=user.id,
        display_name="Carol",
        role="viewer",
        account_active=True,
    ))
    await db_session.commit()

    found = await ensure_user_for_emby_session(
        db_session,
        emby_username="carol",
        emby_user_id="EMBY-99",
    )

    assert found.id == user.id
    profile = (await db_session.execute(
        select(UserProfile).where(UserProfile.user_id == user.id)
    )).scalar_one()
    assert profile.emby_user_id == "EMBY-99"
    assert profile.avatar_url == "/api/emby/user-image/EMBY-99"


@pytest.mark.asyncio
async def test_ensure_user_stores_generated_pseudo_not_emby_login(db_session):
    """The provisioned profile stores a generated pseudo, never the raw
    Emby login — which stays on ``User.username`` for operators."""
    user = await ensure_user_for_emby_session(
        db_session, emby_username="secret_emby_login", emby_user_id="EMBY-555",
    )
    profile = (await db_session.execute(
        select(UserProfile).where(UserProfile.user_id == user.id)
    )).scalar_one()
    assert user.username == "secret_emby_login"  # login preserved for operators
    assert profile.display_name == generate_pseudo(user.id, "fr")
    assert profile.display_name != "secret_emby_login"
    assert profile.display_name_must_set is True


@pytest.mark.asyncio
async def test_ensure_user_returns_none_for_empty_username(db_session):
    assert await ensure_user_for_emby_session(db_session, emby_username="") is None
    assert await ensure_user_for_emby_session(db_session, emby_username=None) is None


@pytest.mark.asyncio
async def test_ensure_user_savepoint_swallows_concurrent_provision(db_session, monkeypatch):
    """Two playback observations of the same Emby login can both pass the
    existing-account lookup, then both INSERT the same username — one wins,
    the other trips the unique constraint. Single-process we reproduce that
    by pre-inserting the winner and monkeypatching the lookup to miss it
    (the TOCTOU window). The losing call must recover the winner's row via
    the SAVEPOINT rollback instead of poisoning the session.
    """
    from services.portal import user_import as ui_mod

    winner = User(username="racer", hashed_password="x", is_active=True)
    db_session.add(winner)
    await db_session.commit()
    await db_session.refresh(winner)

    async def _pretend_absent(_db, *, emby_username, emby_user_id):
        return None

    monkeypatch.setattr(ui_mod, "find_account_for_emby_user", _pretend_absent)

    result = await ensure_user_for_emby_session(
        db_session, emby_username="racer", emby_user_id="EMBY-RACE",
    )
    assert result is not None
    assert result.id == winner.id
    # The caller goes on with trophies: the lock every sign-in waits for is back by then.
    assert not db_session.in_transaction()

    # Sentinel write proves the outer transaction survived the savepoint
    # rollback — without the SAVEPOINT this commit would explode.
    db_session.add(User(username="sentinel", hashed_password="x", is_active=True))
    await db_session.commit()

    count = (await db_session.execute(
        select(func.count(User.id)).where(func.lower(User.username) == "racer")
    )).scalar_one()
    assert count == 1
