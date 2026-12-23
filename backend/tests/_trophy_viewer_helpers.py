"""A viewer, their plays and the titles of the library, for the trophies tested through the real check."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import select

from core.security import hash_password
from models.playback_stats import PlaybackSession
from models.portal.achievement import UserAchievement
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.profile import UserProfile
from models.user import User
from services.watch_hours import spread_over_hours


async def make_user_and_profile(
    db, username: str = "viewer", *, role: str = "viewer"
) -> tuple[User, UserProfile]:
    user = User(
        username=username,
        hashed_password=hash_password("ViewerPassword123!"),
        is_active=True,
        must_change_password=False,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)

    profile = UserProfile(
        user_id=user.id,
        display_name=username.title(),
        role=role,
        account_active=True,
        emby_user_id=f"emby-{username}",
    )
    db.add(profile)
    await db.commit()
    await db.refresh(profile)
    return user, profile


async def make_viewer(db, username: str) -> User:
    user, _ = await make_user_and_profile(db, username)
    return user


def make_session(
    db,
    *,
    emby_user_id: str,
    user_name: str,
    item_id: str,
    started_at: datetime,
    ended_at: datetime | None,
    item_type: str = "Movie",
    suffix: str = "",
) -> None:
    """Insert one ``PlaybackSession`` row, watched without a pause, with the
    minimum fields the rules need. ``user_id`` is the **Emby user_id string**, which is
    what ``played_by`` keys off."""
    seconds = int(((ended_at or started_at) - started_at).total_seconds())
    db.add(PlaybackSession(
        session_key=f"sess-{user_name}-{item_id}-{int(started_at.timestamp())}-{suffix}",
        user_id=emby_user_id,
        user_name=user_name,
        item_id=item_id,
        item_name=f"Item {item_id}",
        item_type=item_type,
        library_name="Movies",
        started_at=started_at,
        last_seen_at=ended_at or started_at,
        ended_at=ended_at,
        completed_at=ended_at,
        measured=True,
        watched_seconds=seconds,
        exclusive_seconds=seconds,
        watched_by_hour=spread_over_hours(started_at, seconds),
        is_active=ended_at is None,
    ))


def index_row(
    db,
    *,
    item_id: str,
    date_created: datetime | None,
    media_type: str = "movie",
) -> None:
    db.add(EmbyTmdbIndex(
        emby_item_id=item_id,
        tmdb_id=hash(item_id) % 1_000_000,
        media_type=media_type,
        title=f"Item {item_id}",
        date_created=date_created,
    ))


async def ach_unlocked(db, user_id: int, ach_id: str) -> bool:
    row = (await db.execute(
        select(UserAchievement).where(
            UserAchievement.user_id == user_id,
            UserAchievement.achievement_id == ach_id,
        )
    )).scalar_one_or_none()
    return bool(row and row.unlocked)
