"""``organizer_*`` — "Hold evenings someone attended".

The count used to be every row of ``mk_events`` whose creator was the player:
a cancelled evening, a private one nobody was invited to, and one whose room
never opened all pushed the trophy forward. These tests pin both ends of the
promise: what must no longer count, and what must still count.
"""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from core.security import hash_password
from models.portal.achievement import UserAchievement
from models.portal.event import EventStatus, MKEvent, MKEventInvitation
from models.portal.profile import UserProfile
from models.user import User
from services.portal.achievements import check_all_achievements, seed_achievements

pytestmark = pytest.mark.asyncio

EVENING = datetime(2026, 3, 14, 20, 0, tzinfo=timezone.utc)


async def _member(db, username: str) -> User:
    user = User(
        username=username,
        hashed_password=hash_password("MemberPassword123!"),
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


async def _evening(
    db,
    *,
    host: User,
    status: str = EventStatus.SCHEDULED.value,
    guest: User | None = None,
    guest_sat: bool = False,
    host_sat: bool = False,
) -> MKEvent:
    event = MKEvent(
        creator_user_id=host.id,
        title="Test Movie night",
        kind="private",
        tmdb_ids=[{"tmdb_id": 12345, "media_type": "movie", "title": "Test Movie"}],
        scheduled_at=EVENING,
        status=status,
    )
    db.add(event)
    await db.commit()
    await db.refresh(event)
    if host_sat:
        db.add(MKEventInvitation(
            event_id=event.id, user_id=host.id, status="accepted", seat_index=0,
        ))
    if guest is not None:
        db.add(MKEventInvitation(
            event_id=event.id,
            user_id=guest.id,
            status="accepted",
            seat_index=1 if guest_sat else None,
        ))
    await db.commit()
    return event


async def _counted(db, user_id: int) -> int:
    """How far the first tier of the trophy reads the player's evenings."""
    row = (await db.execute(
        select(UserAchievement).where(
            UserAchievement.user_id == user_id,
            UserAchievement.achievement_id == "organizer_1",
        )
    )).scalar_one_or_none()
    return row.progress if row else 0


async def test_an_evening_someone_attended_counts(db_session):
    await seed_achievements(db_session)
    host = await _member(db_session, "alice")
    guest = await _member(db_session, "bob")
    await _evening(db_session, host=host, guest=guest, guest_sat=True)

    await check_all_achievements(db_session, host.id)

    assert await _counted(db_session, host.id) == 1


@pytest.mark.parametrize(
    ("case", "kwargs"),
    [
        ("cancelled, even though someone sat", {
            "status": EventStatus.CANCELLED.value, "guest_sat": True,
        }),
        ("nobody ever took a seat", {"guest_sat": False}),
        ("only the host sat", {"guest": None, "host_sat": True}),
    ],
)
async def test_an_evening_that_did_not_happen_never_counts(db_session, case, kwargs):
    await seed_achievements(db_session)
    host = await _member(db_session, "alice")
    guest = await _member(db_session, "bob") if kwargs.get("guest", True) is not None else None
    kwargs.pop("guest", None)
    await _evening(db_session, host=host, guest=guest, **kwargs)

    await check_all_achievements(db_session, host.id)

    assert await _counted(db_session, host.id) == 0, case


async def test_each_attended_evening_counts_once(db_session):
    await seed_achievements(db_session)
    host = await _member(db_session, "alice")
    guest = await _member(db_session, "bob")
    await _evening(db_session, host=host, guest=guest, guest_sat=True)
    other = await _evening(db_session, host=host, guest=guest, guest_sat=True)
    other.scheduled_at = EVENING + timedelta(days=1)
    db_session.add(other)
    await db_session.commit()

    await check_all_achievements(db_session, host.id)

    assert await _counted(db_session, host.id) == 2
