"""The progress on screen when a version has moved a threshold, before and after the next check."""
from datetime import UTC, datetime

import pytest

from core.security import create_access_token
from models.portal.achievement import UserAchievement
from services.portal.achievements import (
    get_achievements_for_profile,
    seed_achievements,
)
from tests._portal_profile_helpers import make_portal_user


async def _alice(db, **progress: tuple[int, bool]) -> tuple[int, int]:
    await seed_achievements(db)
    user, profile = await make_portal_user(db, username="alice")
    db.add_all([
        UserAchievement(
            user_id=user.id, achievement_id=trophy, progress=value, unlocked=unlocked,
            unlocked_at=datetime(2026, 1, 1, tzinfo=UTC) if unlocked else None,
        ) for trophy, (value, unlocked) in progress.items()
    ])
    await db.commit()
    return user.id, profile.id


@pytest.mark.asyncio
async def test_what_is_earned_is_whole_whatever_it_asks_for_since(db_session):
    """Earned at 160 requests when 150 were enough: 500 are asked for today."""
    alice, _ = await _alice(db_session, requester_5=(160, True), requester_4=(160, False))
    items = {item["id"]: item for item in (await get_achievements_for_profile(db_session, alice))["items"]}
    assert [(items[trophy]["progress"], items[trophy]["threshold"]) for trophy in ("requester_5", "requester_4")] == [(500, 500), (160, 250)]


@pytest.mark.asyncio
async def test_more_than_asked_for_waits_for_the_next_check(client, db_session, admin_user):
    """Twenty-two of the twenty-five asked for yesterday: twenty are enough today, and nothing is left to do."""
    alice, profile = await _alice(db_session, weekend_warrior_2=(22, False), movie_buff_1=(1, False))
    payload = await get_achievements_for_profile(db_session, alice)
    warrior = next(item for item in payload["items"] if item["id"] == "weekend_warrior_2")
    assert (warrior["progress"], warrior["threshold"], warrior["status"]) == (20, 20, "progress")
    assert payload["next_achievement"]["id"] == "movie_buff_1"

    client.cookies.set("mk_token", create_access_token({"sub": admin_user.username, "scope": "admin"}))
    drawer = (await client.get(f"/api/portal/admin/users/{profile}/trophies")).json()["in_progress"]
    assert {trophy["id"]: (trophy["progress"], trophy["threshold"]) for trophy in drawer} == {
        "weekend_warrior_2": (20, 20), "movie_buff_1": (1, 10),
    }
