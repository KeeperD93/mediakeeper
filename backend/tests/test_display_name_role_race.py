"""Two hands on one name at once: kept by its owner, reset or replaced by a colleague, taken
back with the role. Whichever goes first, no member is left under a sign-in name, no reset
is undone, and no name stays held for nobody."""
import asyncio
from datetime import UTC, datetime

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from models.portal.profile import UserProfile
from services.portal.admin_users import update_user_identity
from services.portal.admin_users_actions import update_role
from services.portal.admin_users_security import reset_display_name
from services.portal.display_name_text import display_name_key, display_name_skeleton
from services.portal.profiles import update_profile
from tests._portal_profile_helpers import make_portal_user
from tests._postgres_database import needs_postgres


async def _change_beside(db_session, profile, **values) -> None:
    """What another request saves once ``profile`` is read, unknown to the object in hand."""
    await db_session.execute(
        update(UserProfile).where(UserProfile.id == profile.id).values(**values)
        .execution_options(synchronize_session=False)
    )
    await db_session.commit()


async def test_a_role_lost_since_the_page_was_read_still_refuses_the_name(db_session):
    _, profile = await make_portal_user(db_session, username="olivia", role="admin", must_set=True)
    await _change_beside(db_session, profile, role="viewer")

    with pytest.raises(HTTPException) as refused:
        await update_profile(db_session, profile, {"display_name": "olivia"})
    assert (refused.value.status_code, refused.value.detail) == (409, "display_name_previous")
    await db_session.refresh(profile)
    assert profile.display_name_must_set is True


async def test_a_name_kept_since_the_page_was_read_is_taken_back_with_the_role(db_session):
    _, profile = await make_portal_user(db_session, username="olivia", role="admin", must_set=True)
    await _change_beside(
        db_session, profile, display_name_must_set=False,
        display_name_key=display_name_key("olivia"), display_name_skeleton=display_name_skeleton("olivia"),
    )

    await update_role(db_session, profile, role="viewer", admin_user_id=None)
    await db_session.refresh(profile)
    assert profile.display_name_must_set is True
    assert (profile.display_name_key, profile.display_name_skeleton) == (None, None)  # Free for anybody.


async def test_a_name_reset_since_the_page_was_read_is_still_refused(db_session):
    _, profile = await make_portal_user(db_session, username="olivia", display_name="Chief", role="admin")
    await _change_beside(
        db_session, profile, display_name_must_set=True, display_name_changed_at=datetime.now(UTC),
    )

    with pytest.raises(HTTPException) as refused:
        await update_profile(db_session, profile, {"display_name": "Chief"})
    assert (refused.value.status_code, refused.value.detail) == (409, "display_name_previous")


async def test_a_member_renamed_since_a_reset_shows_the_name_given(db_session):
    user, profile = await make_portal_user(db_session, username="olivia", display_name="Alice")
    await _change_beside(
        db_session, profile, display_name_must_set=True, display_name_key=None, display_name_skeleton=None,
    )

    await update_user_identity(db_session, profile, user, display_name="Nina")
    await db_session.refresh(profile)
    assert (profile.display_name, profile.display_name_must_set) == ("Nina", False)


@pytest.mark.parametrize("act", [
    lambda db, user, profile: update_role(db, profile, role="moderator", admin_user_id=None),
    lambda db, user, profile: reset_display_name(db, profile, admin_user_id=None),
    lambda db, user, profile: update_user_identity(db, profile, user, display_name="Nina"),
], ids=["role", "reset", "rename"])
async def test_an_account_erased_since_the_page_was_read_is_not_found(db_session, act):
    user, profile = await make_portal_user(db_session, username="olivia")
    await db_session.execute(
        delete(UserProfile).where(UserProfile.id == profile.id).execution_options(synchronize_session=False)
    )
    await db_session.commit()

    with pytest.raises(HTTPException) as refused:
        await act(db_session, user, profile)
    assert (refused.value.status_code, refused.value.detail) == (404, "profile_not_found")


@needs_postgres
async def test_both_at_once_never_leave_the_name_to_a_member(db_session):
    """In-memory SQLite has one connection and no row lock: only PostgreSQL tells."""
    owner, _ = await make_portal_user(db_session, username="olivia", role="admin", must_set=True)
    both_read = asyncio.Barrier(2)

    async def read_then(act) -> None:
        async with AsyncSession(db_session.bind, expire_on_commit=False) as db:
            profile = await db.scalar(select(UserProfile).where(UserProfile.user_id == owner.id))
            await both_read.wait()
            try:
                await act(db, profile)
            except HTTPException:  # the role went first: the name is refused
                pass

    async with asyncio.timeout(30):
        await asyncio.gather(
            read_then(lambda db, profile: update_profile(db, profile, {"display_name": "olivia"})),
            read_then(lambda db, profile: update_role(db, profile, role="viewer", admin_user_id=None)),
        )

    stored = (await db_session.execute(
        select(UserProfile.role, UserProfile.display_name_must_set, UserProfile.display_name_key)
        .where(UserProfile.user_id == owner.id)
    )).one()
    assert tuple(stored) == ("viewer", True, None)
