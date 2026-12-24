"""``secret_double`` — "Watch 2 movies back-to-back without a break".

The check used to compare each play with the next one by start time and take
the absolute gap, which granted the trophy for two players running at once or
for the same movie restarted, and missed a real back-to-back pair whenever
another play sat between the two in start order. These tests pin both ends of
the promise: what must no longer unlock it, and what must still unlock it.
"""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from core.security import hash_password
from models.playback_stats import PlaybackSession
from models.portal.achievement import UserAchievement
from models.portal.profile import UserProfile
from models.user import User
from services.portal.achievements import (
    check_all_achievements,
    seed_achievements,
)

EVENING = datetime(2026, 3, 14, 20, 0, tzinfo=timezone.utc)


async def _make_viewer(db, username: str) -> User:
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
    ))
    await db.commit()
    return user


def _make_play(
    db,
    *,
    user_name: str,
    item_id: str,
    started_at: datetime,
    ended_at: datetime | None,
    **fields,
) -> None:
    """Insert one movie that viewer watched to the end."""
    db.add(PlaybackSession(**{**dict(
        session_key=f"sess-{item_id}-{int(started_at.timestamp())}",
        user_id=f"emby-{user_name}",
        user_name=user_name,
        item_id=item_id,
        item_name=f"Test Movie {item_id}",
        item_type="Movie",
        library_name="Movies",
        started_at=started_at,
        last_seen_at=ended_at or started_at,
        ended_at=ended_at,
        completed_at=ended_at,
        is_active=ended_at is None,
        measured=True,
    ), **fields}))


async def _unlocked(db, user_id: int) -> bool:
    row = (await db.execute(
        select(UserAchievement).where(
            UserAchievement.user_id == user_id,
            UserAchievement.achievement_id == "secret_double",
        )
    )).scalar_one_or_none()
    return bool(row and row.unlocked)


async def test_double_feature_unlocks_on_two_movies_in_a_row(db_session):
    alice = await _make_viewer(db_session, "alice")
    await seed_achievements(db_session)

    _make_play(
        db_session, user_name="alice", item_id="movie-alpha",
        started_at=EVENING, ended_at=EVENING + timedelta(hours=2),
    )
    _make_play(
        db_session, user_name="alice", item_id="movie-beta",
        started_at=EVENING + timedelta(hours=2, minutes=2),
        ended_at=EVENING + timedelta(hours=4),
    )
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert await _unlocked(db_session, alice.id)


@pytest.mark.parametrize("which", ["movie-alpha", "movie-beta"])
@pytest.mark.parametrize("fields", [{"completed_at": None}, {"measured": False}])
async def test_double_feature_needs_both_movies_watched_to_the_end(db_session, which, fields):
    """Two minutes of each used to do. What was not measured does not say when it ended."""
    alice = await _make_viewer(db_session, "alice")
    await seed_achievements(db_session)
    for item, start in (("movie-alpha", EVENING), ("movie-beta", EVENING + timedelta(hours=2, minutes=2))):
        _make_play(
            db_session, user_name="alice", item_id=item, started_at=start, ended_at=start + timedelta(hours=2),
            **(fields if item == which else {}),
        )
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert not await _unlocked(db_session, alice.id)


async def test_double_feature_stays_locked_when_the_two_plays_overlap(db_session):
    """Two players at once is not a double feature, however small the gap."""
    alice = await _make_viewer(db_session, "alice")
    await seed_achievements(db_session)

    _make_play(
        db_session, user_name="alice", item_id="movie-alpha",
        started_at=EVENING, ended_at=EVENING + timedelta(hours=2),
    )
    # Starts two minutes BEFORE the first one ends.
    _make_play(
        db_session, user_name="alice", item_id="movie-beta",
        started_at=EVENING + timedelta(hours=1, minutes=58),
        ended_at=EVENING + timedelta(hours=4),
    )
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert not await _unlocked(db_session, alice.id)


async def test_double_feature_stays_locked_when_the_same_movie_restarts(db_session):
    """"2 movies" means two different titles, not one played twice."""
    alice = await _make_viewer(db_session, "alice")
    await seed_achievements(db_session)

    _make_play(
        db_session, user_name="alice", item_id="movie-alpha",
        started_at=EVENING, ended_at=EVENING + timedelta(hours=2),
    )
    _make_play(
        db_session, user_name="alice", item_id="movie-alpha",
        started_at=EVENING + timedelta(hours=2, minutes=1),
        ended_at=EVENING + timedelta(hours=4),
    )
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert not await _unlocked(db_session, alice.id)


async def test_double_feature_stays_locked_when_the_break_is_too_long(db_session):
    alice = await _make_viewer(db_session, "alice")
    await seed_achievements(db_session)

    _make_play(
        db_session, user_name="alice", item_id="movie-alpha",
        started_at=EVENING, ended_at=EVENING + timedelta(hours=2),
    )
    _make_play(
        db_session, user_name="alice", item_id="movie-beta",
        started_at=EVENING + timedelta(hours=2, minutes=10),
        ended_at=EVENING + timedelta(hours=4),
    )
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert not await _unlocked(db_session, alice.id)


async def test_double_feature_unlocks_despite_a_play_started_in_between(db_session):
    """A real back-to-back pair counts even with another play in start order.

    The short play starts after the first movie and ends before it, so sorting
    by start time puts it between the two halves of the pair.
    """
    alice = await _make_viewer(db_session, "alice")
    await seed_achievements(db_session)

    _make_play(
        db_session, user_name="alice", item_id="movie-alpha",
        started_at=EVENING, ended_at=EVENING + timedelta(hours=2),
    )
    _make_play(
        db_session, user_name="alice", item_id="movie-gamma",
        started_at=EVENING + timedelta(hours=1),
        ended_at=EVENING + timedelta(hours=1, minutes=30),
    )
    _make_play(
        db_session, user_name="alice", item_id="movie-beta",
        started_at=EVENING + timedelta(hours=2, minutes=1),
        ended_at=EVENING + timedelta(hours=4),
    )
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert await _unlocked(db_session, alice.id)
