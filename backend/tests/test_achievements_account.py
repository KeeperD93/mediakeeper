"""Trophies of what a member does beside watching: requests, tickets, chat, picture, events, lists."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest
from sqlalchemy import select

from models.portal.chat import ChatMessage, ChatRoom
from models.portal.event import EventStatus, MKEvent, MKEventInvitation
from models.portal.request import MediaRequest
from models.portal.social import (
    PRIVACY_PRIVATE,
    PRIVACY_PUBLIC_READONLY,
    UserList,
)
from models.portal.ticket import Ticket
from services.portal import lists as lists_svc
from services.portal import lists_items as lists_items_svc
from services.portal.achievements import (
    check_all_achievements,
    seed_achievements,
)
from tests._trophy_viewer_helpers import ach_unlocked, make_user_and_profile


async def _seed_chat_room(db) -> ChatRoom:
    room = ChatRoom(type="lobby", name="lobby")
    db.add(room)
    await db.commit()
    await db.refresh(room)
    return room


@pytest.mark.asyncio
async def test_request_created_unlocks_requester_bronze(db_session):
    user, _ = await make_user_and_profile(db_session)
    await seed_achievements(db_session)

    db_session.add(MediaRequest(
        user_id=user.id,
        tmdb_id=1234,
        media_type="movie",
        title="Movie X",
        status="pending",
    ))
    await db_session.commit()

    await check_all_achievements(db_session, user.id)

    assert await ach_unlocked(db_session, user.id, "requester_1")


@pytest.mark.asyncio
async def test_served_request_still_counts_for_ambassador(db_session):
    """A request that became ``available`` stays accepted for Ambassador."""
    user, _ = await make_user_and_profile(db_session)
    await seed_achievements(db_session)

    db_session.add(MediaRequest(
        user_id=user.id,
        tmdb_id=4321,
        media_type="movie",
        title="Movie Y",
        status="available",
    ))
    await db_session.commit()

    await check_all_achievements(db_session, user.id)

    assert await ach_unlocked(db_session, user.id, "ambassador_1")


@pytest.mark.asyncio
async def test_archived_request_still_counts_for_request_trophies(db_session):
    """Archiving only hides a request from the lists: Requester and
    Ambassador keep counting it."""
    user, _ = await make_user_and_profile(db_session)
    await seed_achievements(db_session)

    db_session.add(MediaRequest(
        user_id=user.id,
        tmdb_id=5555,
        media_type="movie",
        title="Movie Z",
        status="available",
        archived_at=datetime.now(timezone.utc),
    ))
    await db_session.commit()

    await check_all_achievements(db_session, user.id)

    assert await ach_unlocked(db_session, user.id, "requester_1")
    assert await ach_unlocked(db_session, user.id, "ambassador_1")


# ── 4. Reporter family ──────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_ticket_created_unlocks_reporter_bronze(db_session):
    user, _ = await make_user_and_profile(db_session)
    await seed_achievements(db_session)

    db_session.add(Ticket(
        user_id=user.id,
        media_title="Movie Y",
        media_type="movie",
        issue_type="audio",
        description="No 5.1 mix on this release.",
    ))
    await db_session.commit()

    await check_all_achievements(db_session, user.id)

    assert await ach_unlocked(db_session, user.id, "reporter_1")


# ── 5. Chatty family ────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_fifty_chat_messages_unlock_chatty_bronze(db_session):
    user, _ = await make_user_and_profile(db_session)
    room = await _seed_chat_room(db_session)
    await seed_achievements(db_session)

    db_session.add_all([
        ChatMessage(room_id=room.id, user_id=user.id, content=f"msg {i}")
        for i in range(50)
    ])
    await db_session.commit()

    await check_all_achievements(db_session, user.id)

    assert await ach_unlocked(db_session, user.id, "chatty_1")


@pytest.mark.asyncio
async def test_a_deleted_message_does_not_count_for_chatty(db_session):
    """Whoever deleted it: nothing keeps who did."""
    user, _ = await make_user_and_profile(db_session)
    room = await _seed_chat_room(db_session)
    await seed_achievements(db_session)
    messages = [ChatMessage(room_id=room.id, user_id=user.id, content=f"msg {i}", deleted=i == 0) for i in range(50)]
    db_session.add_all(messages)
    await db_session.commit()

    await check_all_achievements(db_session, user.id)
    assert not await ach_unlocked(db_session, user.id, "chatty_1")

    db_session.add(ChatMessage(room_id=room.id, user_id=user.id, content="one more"))
    await db_session.commit()
    await check_all_achievements(db_session, user.id)
    assert await ach_unlocked(db_session, user.id, "chatty_1")


# ── 6. Photogenic family ────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_avatar_set_unlocks_photogenic(db_session):
    user, profile = await make_user_and_profile(db_session)
    await seed_achievements(db_session)

    profile.avatar_custom_path = "avatars/1/portrait.webp"
    db_session.add(profile)
    await db_session.commit()

    await check_all_achievements(db_session, user.id)

    assert await ach_unlocked(db_session, user.id, "photogenic_1")


# ── 7. Organizer family ─────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_an_attended_event_unlocks_organizer_bronze(db_session):
    user, _ = await make_user_and_profile(db_session)
    guest, _ = await make_user_and_profile(db_session, "guest")
    await seed_achievements(db_session)

    event = MKEvent(
        creator_user_id=user.id,
        title="Movie Night",
        kind="public",
        tmdb_ids=[{"tmdb_id": 1, "media_type": "movie", "title": "Solo"}],
        scheduled_at=datetime(2026, 6, 1, 20, 0, tzinfo=timezone.utc),
        status=EventStatus.SCHEDULED.value,
    )
    db_session.add(event)
    await db_session.commit()
    await db_session.refresh(event)
    # The trophy counts evenings that happened: someone other than the host has to
    # have taken a seat in the room (see the organizer rule tests).
    db_session.add(MKEventInvitation(
        event_id=event.id, user_id=guest.id, status="accepted", seat_index=1,
    ))
    await db_session.commit()

    await check_all_achievements(db_session, user.id)

    assert await ach_unlocked(db_session, user.id, "organizer_1")


# ── 8. Curator unlocks on first public list ─────────────────────────────


@pytest.mark.asyncio
async def test_first_public_list_unlocks_curator_bronze(db_session):
    user, _ = await make_user_and_profile(db_session)
    await seed_achievements(db_session)

    result = await lists_svc.create_list(
        db_session, user.id,
        {"name": "Best of 2025", "privacy": PRIVACY_PUBLIC_READONLY},
    )

    assert result.get("success") is True
    assert await ach_unlocked(db_session, user.id, "curator_1")


# ── 9. Curator does NOT unlock for private lists ────────────────────────


@pytest.mark.asyncio
async def test_private_list_does_not_unlock_curator(db_session):
    user, _ = await make_user_and_profile(db_session)
    await seed_achievements(db_session)

    await lists_svc.create_list(
        db_session, user.id,
        {"name": "My private notes", "privacy": PRIVACY_PRIVATE},
    )

    assert not await ach_unlocked(db_session, user.id, "curator_1")


# ── 10. Librarian counts max items, not the sum across lists ────────────


@pytest.mark.asyncio
async def test_librarian_tracks_peak_per_list_not_total(db_session):
    user, _ = await make_user_and_profile(db_session)
    await seed_achievements(db_session)

    # Two lists with 6 items each: total is 12 (≥ librarian_1 threshold of 10)
    # but the *max per list* is only 6, so librarian_1 must stay locked.
    for name in ("Watchlist A", "Watchlist B"):
        created = await lists_svc.create_list(
            db_session, user.id, {"name": name, "privacy": PRIVACY_PRIVATE},
        )
        await lists_items_svc.add_items(
            db_session, created["id"], user.id,
            [
                {"tmdb_id": i, "media_type": "movie", "title": f"M{i}"}
                for i in range(1, 7)
            ],
        )

    await check_all_achievements(db_session, user.id)

    assert not await ach_unlocked(db_session, user.id, "librarian_1")

    # Push one of the lists to ten items: librarian_1 must now unlock.
    big_list = (await db_session.execute(select(UserList))).scalars().first()
    await lists_items_svc.add_items(
        db_session, big_list.id, user.id,
        [{"tmdb_id": i, "media_type": "movie", "title": f"X{i}"} for i in range(7, 13)],
    )

    assert await ach_unlocked(db_session, user.id, "librarian_1")
