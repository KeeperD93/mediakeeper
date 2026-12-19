"""``photogenic_1`` — the "Photogenic" trophy rewards a picture you chose.

The check read ``avatar_url``, the avatar synced from Emby, so the trophy
unlocked for an account that merely had a picture on the media server side,
without ever uploading one. It now reads ``avatar_custom_path``, which only the
upload endpoint writes and the delete endpoint clears.
"""
from sqlalchemy import select

from core.security import hash_password
from models.portal.achievement import UserAchievement
from models.portal.profile import UserProfile
from models.user import User
from services.portal.achievements import (
    check_all_achievements,
    seed_achievements,
)


async def _make_viewer(
    db,
    username: str,
    *,
    avatar_url: str | None = None,
    avatar_custom_path: str | None = None,
) -> User:
    user = User(
        username=username,
        hashed_password=hash_password("ViewerPassword123!"),
        is_active=True,
        must_change_password=False,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    db.add(UserProfile(
        user_id=user.id,
        display_name=username.title(),
        role="viewer",
        account_active=True,
        emby_user_id=f"emby-{username}",
        avatar_url=avatar_url,
        avatar_custom_path=avatar_custom_path,
    ))
    await db.commit()
    return user


async def _unlocked(db, user_id: int) -> bool:
    row = (await db.execute(
        select(UserAchievement).where(
            UserAchievement.user_id == user_id,
            UserAchievement.achievement_id == "photogenic_1",
        )
    )).scalar_one_or_none()
    return bool(row and row.unlocked)


async def test_photogenic_stays_locked_with_only_an_emby_avatar(db_session):
    """A picture synced from the media server is not a picture one chose."""
    alice = await _make_viewer(
        db_session, "alice",
        avatar_url="http://media.invalid/Users/emby-alice/Images/Primary",
    )
    await seed_achievements(db_session)

    await check_all_achievements(db_session, alice.id)
    assert not await _unlocked(db_session, alice.id)


async def test_photogenic_unlocks_on_an_uploaded_picture(db_session):
    alice = await _make_viewer(
        db_session, "alice",
        avatar_custom_path="avatars/1/portrait.webp",
    )
    await seed_achievements(db_session)

    await check_all_achievements(db_session, alice.id)
    assert await _unlocked(db_session, alice.id)


async def test_photogenic_stays_locked_without_any_picture(db_session):
    alice = await _make_viewer(db_session, "alice")
    await seed_achievements(db_session)

    await check_all_achievements(db_session, alice.id)
    assert not await _unlocked(db_session, alice.id)


async def test_photogenic_survives_removing_the_picture(db_session):
    """A trophy already won stays won: the check never re-locks it."""
    alice = await _make_viewer(
        db_session, "alice",
        avatar_custom_path="avatars/1/portrait.webp",
    )
    await seed_achievements(db_session)
    await check_all_achievements(db_session, alice.id)
    assert await _unlocked(db_session, alice.id)

    profile = (await db_session.execute(
        select(UserProfile).where(UserProfile.user_id == alice.id)
    )).scalar_one()
    profile.avatar_custom_path = None
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert await _unlocked(db_session, alice.id)
