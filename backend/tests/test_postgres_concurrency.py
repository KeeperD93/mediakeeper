"""Members acting at the same moment, each on a connection of their own.

In-memory SQLite has one connection for everyone and takes no row lock: only
PostgreSQL tells whether the locks do their work.
"""
import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.portal.event import (
    EventStatus,
    InvitationStatus,
    MKEvent,
    MKEventInvitation,
)
from models.portal.profile import UserProfile
from models.portal.request import MediaRequest
from models.portal.xp_ledger import XpLedger
from services.portal.mk_events_room import enter_room
from services.portal.requests import create_request
from services.portal.xp import grant_xp
from tests._portal_profile_helpers import make_portal_user
from tests._postgres_database import needs_postgres

pytestmark = needs_postgres

NAMES = ("alice", "bob", "carol", "dave")


@pytest.fixture
async def members(db_session) -> list[int]:
    return [(await make_portal_user(db_session, username=name))[0].id for name in NAMES]


async def _at_once(db_session, act, *each) -> list:
    """``act`` once per item, all started together, each in a session of its own."""
    async def alone(item):
        async with AsyncSession(db_session.bind, expire_on_commit=False) as session:
            return await act(session, item)

    async with asyncio.timeout(30):
        return await asyncio.gather(*map(alone, each))


async def test_members_asking_for_the_same_title_make_one_request(db_session, members):
    movie = {"tmdb_id": 12345, "media_type": "movie", "title": "Test Movie"}

    answers = await _at_once(
        db_session, lambda db, member: create_request(db, member, movie, is_admin=True), *members,
    )

    assert sorted(answer.get("error", "made") for answer in answers) == ["already_requested"] * 3 + ["made"]
    assert await db_session.scalar(select(func.count()).select_from(MediaRequest)) == 1


async def test_members_entering_a_room_together_never_share_a_seat(db_session, members):
    event = MKEvent(
        creator_user_id=members[0], title="Movie Night", kind="private",
        tmdb_ids=[{"tmdb_id": 12345, "media_type": "movie", "title": "Test Movie"}],
        scheduled_at=datetime.now(UTC) + timedelta(minutes=5),
        status=EventStatus.SCHEDULED.value, max_participants=len(members),
    )
    db_session.add(event)
    await db_session.flush()
    db_session.add_all(
        MKEventInvitation(
            event_id=event.id, user_id=member, status=InvitationStatus.ACCEPTED.value, invite_count=1,
        )
        for member in members
    )
    await db_session.commit()

    entries = await _at_once(db_session, lambda db, member: enter_room(db, event.id, member), *members)

    assert sorted(entry["seat_index"] for entry in entries) == [0, 1, 2, 3]


async def test_xp_earned_several_times_at_once_all_counts(db_session, members):
    alice = members[0]

    await _at_once(
        db_session, lambda db, n: grant_xp(db, alice, "achievement_unlocked", f"ach:test-{n}", xp_override=20),
        *range(4),
    )

    stored = await db_session.scalar(select(UserProfile.xp).where(UserProfile.user_id == alice))
    written = await db_session.scalar(select(func.sum(XpLedger.xp)).where(XpLedger.user_id == alice))
    assert stored == written == 80
