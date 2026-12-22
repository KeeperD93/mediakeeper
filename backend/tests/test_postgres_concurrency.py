"""Members acting at the same moment, each on a connection of their own.

In-memory SQLite has one connection for everyone and takes no row lock: only
PostgreSQL tells whether the locks do their work.
"""
import asyncio
from datetime import UTC, datetime, timedelta
from functools import partial
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.portal.audit import AdminAuditLog
from models.portal.event import (
    EventStatus,
    InvitationStatus,
    MKEvent,
    MKEventInvitation,
)
from models.portal.profile import UserProfile
from models.portal.request import MediaRequest
from models.portal.xp_ledger import XpLedger
from services.portal.admin_users_emby import import_selected_emby_users
from services.portal.admin_users_links import link_emby_accounts
from services.portal.emby_auth import authenticate_emby_user
from services.portal.mk_events_room import enter_room
from services.portal.requests import create_request
from services.portal.user_import import ensure_user_for_emby_session
from services.portal.xp import grant_xp
from tests._portal_profile_helpers import make_portal_user
from tests._postgres_database import needs_postgres
from tests._signin_media_server_helpers import accepted, media_server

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


async def test_an_emby_user_several_administrators_link_at_once_opens_one_account(db_session, members, monkeypatch):
    for module in ("admin_users_links", "admin_users_emby"):
        monkeypatch.setattr(
            f"services.portal.{module}.list_emby_users", AsyncMock(return_value=[{"Id": "emby-erin", "Name": "erin"}]),
        )
    profiles = (await db_session.scalars(select(UserProfile.id))).all()

    await _at_once(
        db_session, lambda db, change: change(db),
        partial(import_selected_emby_users, emby_user_ids=["emby-erin"], admin_user_id=None),
        partial(ensure_user_for_emby_session, emby_username="erin", emby_user_id="emby-erin"),
        *(partial(link_emby_accounts, links=[(profile, "emby-erin")], admin_user_id=None) for profile in profiles),
    )

    holders = select(func.count()).select_from(UserProfile).where(UserProfile.emby_user_id == "emby-erin")
    assert await db_session.scalar(holders) == 1


async def test_a_member_s_first_sign_ins_at_once_all_enter_and_link_them_once(db_session):
    erin, _ = await make_portal_user(db_session, username="erin", emby_user_id=None)

    with media_server(accepted("erin", "emby-erin")):
        sessions = await _at_once(
            db_session, lambda db, name: authenticate_emby_user(db, name, "any"), *["erin"] * 4,
        )

    assert [session["user"].id for session in sessions] == [erin.id] * 4
    assert await db_session.scalar(select(func.count()).select_from(AdminAuditLog)) == 1
