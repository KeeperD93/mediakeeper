"""What a member shared with everybody leaves with their account, and comes back with it.

Those who had joined keep it: a guest who said yes still finds the evening, a contributor the list they
filled.
"""
from datetime import UTC, datetime, timedelta

import pytest

from models.portal.event import InvitationStatus, MKEvent, MKEventInvitation
from models.portal.social import (
    PRIVACY_COLLABORATIVE,
    PRIVACY_PUBLIC_READONLY,
    UserList,
    UserListContributor,
)
from services.portal.admin_users_actions import set_account_active
from services.portal.admin_users_lifecycle import restore_user, soft_delete_user
from tests._portal_profile_helpers import PORTAL_COOKIE, make_portal_user, portal_token


async def _deactivate(db, profile, user):
    await set_account_active(db, profile, user, active=False, admin_user_id=None)


async def _delete(db, profile, user):
    await soft_delete_user(db, profile, user, admin_user_id=None)


@pytest.fixture
async def people(db_session):
    """Carol publishes, Bob takes part, Alice looks."""
    carol, profile = await make_portal_user(db_session, username="carol")
    bob, _ = await make_portal_user(db_session, username="bob")
    await make_portal_user(db_session, username="alice")
    return carol, profile, bob


def _sign_in(client, name: str) -> None:
    client.cookies.set(PORTAL_COOKIE, portal_token(name))


async def _reads_list(client, name: str, list_id: int) -> list[int]:
    _sign_in(client, name)
    copied = {"new_name": "Mine"}
    answers = [
        await client.get(f"/api/portal/lists/{list_id}"),
        await client.get(f"/api/portal/lists/{list_id}/export"),
        await client.post(f"/api/portal/lists/{list_id}/copy", json=copied),
    ]
    return [answer.status_code for answer in answers]


@pytest.mark.asyncio
@pytest.mark.parametrize("close", [_deactivate, _delete])
@pytest.mark.parametrize("privacy", [PRIVACY_PUBLIC_READONLY, PRIVACY_COLLABORATIVE])
async def test_a_public_list_is_read_by_its_number_no_more(client, db_session, people, close, privacy):
    carol, profile, bob = people
    shared = UserList(user_id=carol.id, name="Test List", privacy=privacy)
    db_session.add(shared)
    await db_session.flush()
    if privacy == PRIVACY_COLLABORATIVE:
        db_session.add(UserListContributor(list_id=shared.id, user_id=bob.id))
    await db_session.commit()
    list_id = shared.id
    assert await _reads_list(client, "alice", list_id) == [200, 200, 200]

    await close(db_session, profile, carol)

    assert await _reads_list(client, "alice", list_id) == [404, 404, 404]
    if privacy == PRIVACY_COLLABORATIVE:
        assert await _reads_list(client, "bob", list_id) == [200, 200, 200]


@pytest.mark.asyncio
async def test_the_list_comes_back_with_the_account(client, db_session, people):
    carol, profile, _ = people
    shared = UserList(user_id=carol.id, name="Test List", privacy=PRIVACY_PUBLIC_READONLY)
    db_session.add(shared)
    await db_session.commit()
    list_id = shared.id
    await _delete(db_session, profile, carol)
    await restore_user(db_session, profile, carol, admin_user_id=None)

    assert await _reads_list(client, "alice", list_id) == [200, 200, 200]


async def _public_evening(db, creator_id: int, guest_id: int) -> int:
    event = MKEvent(
        creator_user_id=creator_id, title="Movie Night", kind="public", status="scheduled", max_participants=10,
        tmdb_ids=[{"tmdb_id": 12345, "media_type": "movie", "title": "Test Movie"}],
        scheduled_at=datetime.now(UTC) + timedelta(days=1),
    )
    db.add(event)
    await db.flush()
    db.add_all(
        MKEventInvitation(event_id=event.id, user_id=who, status=InvitationStatus.ACCEPTED.value, invite_count=1)
        for who in (creator_id, guest_id)
    )
    await db.commit()
    return event.id


async def _evenings(client, name: str) -> list[int]:
    _sign_in(client, name)
    return [one["id"] for one in (await client.get("/api/portal/events/rooms")).json()["items"]]


@pytest.mark.asyncio
@pytest.mark.parametrize("close", [_deactivate, _delete])
async def test_a_public_evening_is_left_to_those_who_said_yes(client, db_session, people, close):
    carol, profile, bob = people
    event_id = await _public_evening(db_session, carol.id, bob.id)
    assert await _evenings(client, "alice") == await _evenings(client, "bob") == [event_id]

    await close(db_session, profile, carol)

    assert await _evenings(client, "bob") == [event_id]
    assert (await client.get(f"/api/portal/events/rooms/{event_id}")).status_code == 200
    assert await _evenings(client, "alice") == []
    assert (await client.get(f"/api/portal/events/rooms/{event_id}")).status_code == 403
    joined = await client.post(f"/api/portal/events/rooms/{event_id}/respond", json={"decision": "accept"})
    assert joined.status_code >= 400


@pytest.mark.asyncio
async def test_the_open_profiles_of_others_do_not_stand_for_a_closed_one(client, db_session, people):
    """Carol waits for an administrator to open her profile: her account alone is in service."""
    carol, profile, bob = people
    shared = UserList(user_id=carol.id, name="Test List", privacy=PRIVACY_PUBLIC_READONLY)
    db_session.add(shared)
    await db_session.flush()
    list_id = shared.id
    await _public_evening(db_session, carol.id, bob.id)
    profile.account_active = False
    await db_session.commit()

    assert await _reads_list(client, "alice", list_id) == [404, 404, 404]
    assert await _evenings(client, "alice") == []
