"""Members acting at the same moment, each on a connection of their own.

In-memory SQLite has one connection for everyone and takes no row lock: only
PostgreSQL tells whether the locks do their work.
"""
import asyncio
from datetime import UTC, datetime, timedelta
from functools import partial
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import func, select, text, update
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
from models.user import User
from services.portal import emby_link_holders
from services.portal.admin_users_emby import import_selected_emby_users
from services.portal.admin_users_links import link_emby_accounts, sync_emby_links
from services.portal.emby_auth import authenticate_emby_user
from services.portal.gdpr import purge_pending_deletions
from services.portal.mk_events_room import enter_room
from services.portal.requests import create_request
from services.portal.user_import import ensure_user_for_emby_session
from services.portal.xp import grant_xp, locked_profile
from tests._gdpr_erased_helpers import gdpr_on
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


@pytest.fixture
async def aside(db_session) -> list[UserProfile]:
    """Four members linked to an Emby user each, their profiles numbered the other way round."""
    users = [(await make_portal_user(db_session, username=name))[0].id for name in NAMES]
    await db_session.execute(update(UserProfile).values(id=1000 - UserProfile.user_id, source="emby"))
    await db_session.commit()
    db_session.expunge_all()
    return [await db_session.scalar(select(UserProfile).where(UserProfile.user_id == user)) for user in users]


async def _somebody_waits(db) -> None:
    while not await db.scalar(text(
        "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() AND wait_event_type = 'Lock'"
    )):
        await asyncio.sleep(0.01)
        await db.execute(text("SELECT pg_stat_clear_snapshot()"))  # else one transaction sees one answer


async def _recalculates(db_session, members: list[UserProfile], started: asyncio.Event) -> None:
    """A recalculation holds every profile, in the order of the accounts, until it is done. This
    one reaches the last once somebody waits for the first."""
    async with AsyncSession(db_session.bind) as db:
        await locked_profile(db, members[0].user_id)
        started.set()
        await _somebody_waits(db)
        await locked_profile(db, members[-1].user_id)
        await db.commit()


@pytest.mark.parametrize("change", [
    lambda members: partial(link_emby_accounts, links=[(m.id, f"new-{m.user_id}") for m in reversed(members)]),
    lambda members: partial(link_emby_accounts, links=[(members[0].id, members[3].emby_user_id)]),
    lambda _: sync_emby_links,
], ids=["linking several", "taking a link back", "syncing"])
async def test_links_change_in_the_order_of_every_other_writer(db_session, aside, monkeypatch, change):
    """Met by a recalculation in another order, each would wait for the other and PostgreSQL
    would cancel one."""
    await db_session.execute(update(User).where(User.id == aside[3].user_id).values(is_active=False))
    await db_session.commit()
    monkeypatch.setattr("services.portal.admin_users_links.list_emby_users", AsyncMock(return_value=[
        {"Id": emby_id, "Name": f"name-{emby_id}", "Policy": {"IsDisabled": True}}
        for emby_id in [*(m.emby_user_id for m in aside), *(f"new-{m.user_id}" for m in aside)]
    ]))
    started = asyncio.Event()

    async def links():
        await started.wait()
        async with AsyncSession(db_session.bind, expire_on_commit=False) as db:
            return await change(aside)(db, admin_user_id=None)

    async with asyncio.timeout(30):
        _, answer = await asyncio.gather(_recalculates(db_session, aside, started), links())

    assert answer["ok"] is True


async def test_a_recalculation_that_starts_as_the_links_are_locked_cancels_nobody(db_session, aside, monkeypatch):
    """It was not there when the profiles were waited for: they are taken in its order, again."""
    monkeypatch.setattr("services.portal.admin_users_links.list_emby_users", AsyncMock(return_value=[
        {"Id": f"new-{m.user_id}", "Name": f"name-{m.user_id}"} for m in aside
    ]))
    real, started = emby_link_holders.lock_emby_links, asyncio.Event()

    async def locks(db):
        tasks.create_task(_recalculates(db_session, aside, started))
        await started.wait()
        await real(db)

    monkeypatch.setattr(emby_link_holders, "lock_emby_links", locks)
    async with asyncio.timeout(30), asyncio.TaskGroup() as tasks:
        async with AsyncSession(db_session.bind, expire_on_commit=False) as db:
            answer = await link_emby_accounts(
                db, [(m.id, f"new-{m.user_id}") for m in reversed(aside)], admin_user_id=None,
            )

    assert answer["linked"] == len(aside)


async def test_a_purge_erases_in_the_order_of_every_other_writer(db_session, aside):
    """The table gives the accounts back in the order they asked to be erased."""
    await gdpr_on(db_session)
    for member in (aside[3], aside[0]):
        await db_session.execute(
            update(User).where(User.id == member.user_id)
            .values(pending_deletion_at=datetime.now(UTC) - timedelta(hours=1))
        )
        await db_session.commit()
    started = asyncio.Event()

    async def purges():
        await started.wait()
        async with AsyncSession(db_session.bind, expire_on_commit=False) as db:
            return await purge_pending_deletions(db)

    async with asyncio.timeout(30):
        _, purged = await asyncio.gather(_recalculates(db_session, aside, started), purges())

    assert purged == 2


@pytest.mark.parametrize(("account", "change"), [
    ({}, lambda dave: partial(link_emby_accounts, links=[(dave.id, "new")])),
    ({}, lambda _: sync_emby_links),
    # On an administrator's local account the link opens nothing: the import takes it back.
    ({"source": "local", "role": "admin"},
     lambda dave: partial(import_selected_emby_users, emby_user_ids=[dave.emby_user_id])),
], ids=["linking", "syncing", "importing"])
async def test_nobody_waits_to_sign_in_behind_a_change_held_up_by_a_recalculation(
    db_session, aside, monkeypatch, account, change,
):
    alice, dave = aside[0], aside[3]
    for key, value in account.items():
        setattr(dave, key, value)
    await db_session.commit()
    for module in ("admin_users_links", "admin_users_emby"):
        monkeypatch.setattr(f"services.portal.{module}.list_emby_users", AsyncMock(return_value=[
            {"Id": emby_id, "Name": emby_id} for emby_id in ("new", dave.emby_user_id)
        ]))

    async def changes():
        async with AsyncSession(db_session.bind, expire_on_commit=False) as db:
            return await change(dave)(db, admin_user_id=None)

    async with asyncio.timeout(30), AsyncSession(db_session.bind) as recalculation:
        await locked_profile(recalculation, dave.user_id)
        held_up = asyncio.create_task(changes())
        await _somebody_waits(recalculation)
        with media_server(accepted("alice", alice.emby_user_id)):
            async with AsyncSession(db_session.bind, expire_on_commit=False) as db:
                session = await authenticate_emby_user(db, "alice", "any")
        assert (session["user"].username, held_up.done()) == ("alice", False)
        await recalculation.commit()
        assert (await held_up)["ok"] is True


async def test_a_member_s_first_sign_ins_at_once_all_enter_and_link_them_once(db_session):
    erin, _ = await make_portal_user(db_session, username="erin", emby_user_id=None)

    with media_server(accepted("erin", "emby-erin")):
        sessions = await _at_once(
            db_session, lambda db, name: authenticate_emby_user(db, name, "any"), *["erin"] * 4,
        )

    assert [session["user"].id for session in sessions] == [erin.id] * 4
    assert await db_session.scalar(select(func.count()).select_from(AdminAuditLog)) == 1
