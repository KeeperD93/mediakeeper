"""A member hears about their own progression: a trophy unlocked, a level reached."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from constants.notifications import (
    NOTIF_ACHIEVEMENT_UNLOCKED,
    NOTIF_LEVEL_UP,
    NOTIF_XP_BOOST_STARTED,
)
from models.portal.achievement import UserAchievement
from models.portal.event import MKNotification
from models.portal.request import MediaRequest
from models.portal.xp_boost import XpBoostEvent
from services.portal.achievements import check_all_achievements, seed_achievements
from services.portal.progress_notifications import announce_started_boosts
from services.portal.xp import grant_xp, xp_for_level
from tests._portal_profile_helpers import make_portal_user

# The cheapest real unlock: one request is all "requester_1" asks for.
FIRST_REQUEST_TROPHY = "requester_1"


async def _bell(db_session, user_id: int, kind: str) -> list[MKNotification]:
    rows = await db_session.execute(
        select(MKNotification)
        .where(MKNotification.user_id == user_id, MKNotification.type == kind)
        .order_by(MKNotification.id)
    )
    return list(rows.scalars().all())


async def _player_with_one_request(db_session):
    user, _ = await make_portal_user(db_session, username="alice", display_name="Alice")
    await seed_achievements(db_session)
    db_session.add(
        MediaRequest(
            user_id=user.id, tmdb_id=12345, media_type="movie", title="Test Movie"
        )
    )
    await db_session.commit()
    return user


@pytest.mark.asyncio
async def test_an_unlocked_trophy_lands_on_the_bell(db_session):
    user = await _player_with_one_request(db_session)

    unlocked = await check_all_achievements(db_session, user.id)

    assert FIRST_REQUEST_TROPHY in {u["achievement_id"] for u in unlocked}
    rows = await _bell(db_session, user.id, NOTIF_ACHIEVEMENT_UNLOCKED)
    assert len(rows) == 1
    # The name is a key, read in the reader's language when the bell shows it.
    assert rows[0].payload["name_key"].startswith("portal.achievements.")


@pytest.mark.asyncio
async def test_the_trophy_row_remembers_it_was_told(db_session):
    user = await _player_with_one_request(db_session)

    await check_all_achievements(db_session, user.id)

    row = (
        await db_session.execute(
            select(UserAchievement).where(
                UserAchievement.user_id == user.id,
                UserAchievement.achievement_id == FIRST_REQUEST_TROPHY,
            )
        )
    ).scalar_one()
    assert row.notified is True


@pytest.mark.asyncio
async def test_a_second_pass_does_not_tell_them_twice(db_session):
    user = await _player_with_one_request(db_session)

    await check_all_achievements(db_session, user.id)
    await check_all_achievements(db_session, user.id)

    assert len(await _bell(db_session, user.id, NOTIF_ACHIEVEMENT_UNLOCKED)) == 1


@pytest.mark.asyncio
async def test_a_trophy_the_bell_never_heard_of_is_caught_up(db_session):
    """A run that breaks after an unlock leaves a trophy announced to nobody.

    Reproduced by putting the row back the way such a run would leave it:
    unlocked, not announced, nothing on the bell. The next run must catch it,
    though it grants nothing new of its own.
    """
    user = await _player_with_one_request(db_session)
    await check_all_achievements(db_session, user.id)
    row = (
        await db_session.execute(
            select(UserAchievement).where(
                UserAchievement.user_id == user.id,
                UserAchievement.achievement_id == FIRST_REQUEST_TROPHY,
            )
        )
    ).scalar_one()
    row.notified = False
    for stale in await _bell(db_session, user.id, NOTIF_ACHIEVEMENT_UNLOCKED):
        await db_session.delete(stale)
    await db_session.commit()

    await check_all_achievements(db_session, user.id)

    assert len(await _bell(db_session, user.id, NOTIF_ACHIEVEMENT_UNLOCKED)) == 1


@pytest.mark.asyncio
async def test_a_trophy_still_to_win_says_nothing(db_session):
    user = await _player_with_one_request(db_session)

    await check_all_achievements(db_session, user.id)

    told = {
        row.payload["name_key"]
        for row in await _bell(db_session, user.id, NOTIF_ACHIEVEMENT_UNLOCKED)
    }
    # One request unlocks the first tier alone; the tiers above it are rows in
    # progress, and a row in progress is not an unlock.
    assert len(told) == 1


@pytest.mark.asyncio
async def test_a_new_level_lands_on_the_bell(db_session):
    user, _ = await make_portal_user(db_session, username="alice", display_name="Alice")

    granted = await grant_xp(
        db_session, user.id, "request_created", "probe", xp_override=xp_for_level(2)
    )

    assert granted is not None and granted["leveled_up"] is True
    rows = await _bell(db_session, user.id, NOTIF_LEVEL_UP)
    assert len(rows) == 1
    assert rows[0].payload == {"level": 2}


@pytest.mark.asyncio
async def test_xp_that_changes_no_level_says_nothing(db_session):
    user, _ = await make_portal_user(db_session, username="alice", display_name="Alice")

    granted = await grant_xp(db_session, user.id, "request_created", "probe", xp_override=5)

    assert granted is not None and granted["leveled_up"] is False
    assert await _bell(db_session, user.id, NOTIF_LEVEL_UP) == []


def _boost(**over) -> XpBoostEvent:
    """A boost whose window is open right now, unless the test says otherwise."""
    now = datetime.now(timezone.utc)
    fields = {
        "name": "Test Boost",
        "multiplier": 2.0,
        "starts_at": now - timedelta(hours=1),
        "ends_at": now + timedelta(hours=1),
        "enabled": True,
    }
    return XpBoostEvent(**{**fields, **over})


@pytest.mark.asyncio
async def test_a_boost_that_just_opened_is_announced_to_the_players(db_session):
    alice, _ = await make_portal_user(db_session, username="alice", display_name="Alice")
    bob, _ = await make_portal_user(db_session, username="bob", display_name="Bob")
    db_session.add(_boost())
    await db_session.commit()

    assert await announce_started_boosts(db_session) == 1

    for player in (alice, bob):
        rows = await _bell(db_session, player.id, NOTIF_XP_BOOST_STARTED)
        assert len(rows) == 1
        assert rows[0].payload == {"name": "Test Boost", "multiplier": 2.0}


@pytest.mark.asyncio
async def test_the_next_pass_says_nothing_more(db_session):
    user, _ = await make_portal_user(db_session, username="alice", display_name="Alice")
    db_session.add(_boost())
    await db_session.commit()

    await announce_started_boosts(db_session)
    assert await announce_started_boosts(db_session) == 0

    assert len(await _bell(db_session, user.id, NOTIF_XP_BOOST_STARTED)) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "over",
    [
        {"starts_at": datetime.now(timezone.utc) + timedelta(days=1)},
        {
            "starts_at": datetime.now(timezone.utc) - timedelta(days=2),
            "ends_at": datetime.now(timezone.utc) - timedelta(days=1),
        },
        {"enabled": False},
    ],
    ids=["not-started-yet", "window-already-closed", "switched-off"],
)
async def test_a_boost_nobody_is_in_says_nothing(db_session, over):
    user, _ = await make_portal_user(db_session, username="alice", display_name="Alice")
    db_session.add(_boost(**over))
    await db_session.commit()

    assert await announce_started_boosts(db_session) == 0
    assert await _bell(db_session, user.id, NOTIF_XP_BOOST_STARTED) == []


@pytest.mark.asyncio
async def test_an_account_that_earns_nothing_hears_nothing(db_session):
    # No media server account behind it: it earns no XP, so a boost is no news.
    user, _ = await make_portal_user(
        db_session, username="alice", display_name="Alice", emby_user_id=None
    )
    db_session.add(_boost())
    await db_session.commit()

    await announce_started_boosts(db_session)

    assert await _bell(db_session, user.id, NOTIF_XP_BOOST_STARTED) == []
