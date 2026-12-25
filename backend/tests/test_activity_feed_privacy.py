"""The activity feed any member can ask for says nothing of who keeps to themselves."""
from datetime import UTC, datetime

import pytest

from models.portal.achievement import UserAchievement
from models.portal.request import MediaRequest
from models.portal.social import UserRating
from services.portal.achievement_defs import ACHIEVEMENT_DEFS
from services.portal.achievements import seed_achievements
from tests._portal_profile_helpers import (
    PORTAL_COOKIE,
    make_portal_user,
    portal_token,
)


async def _leave_traces(db, user_id: int) -> None:
    """A request, a trophy and a rating of today."""
    now = datetime.now(UTC)
    db.add_all([
        MediaRequest(user_id=user_id, tmdb_id=user_id, media_type="movie", title="Test Movie", status="pending", created_at=now),
        UserAchievement(user_id=user_id, achievement_id=ACHIEVEMENT_DEFS[0]["id"], progress=1, unlocked=True, unlocked_at=now),
        UserRating(user_id=user_id, tmdb_id=user_id, media_type="movie", rating=4, created_at=now),
    ])
    await db.commit()


async def _seen_by_alice(client) -> set[tuple[int, str]]:
    client.cookies.set(PORTAL_COOKIE, portal_token("alice"))
    response = await client.get("/api/portal/activity")
    assert response.status_code == 200
    return {(line["user_id"], line["type"]) for line in response.json()["items"]}


@pytest.fixture
async def alice(db_session):
    await seed_achievements(db_session)
    return (await make_portal_user(db_session, username="alice"))[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("hidden", [
    {"is_public": False}, {"account_active": False}, {"deleted_at": datetime(2026, 1, 1, tzinfo=UTC)}, {"emby_user_id": None},
], ids=["private", "closed", "deleted", "local"])
async def test_who_is_in_no_ranking_is_in_no_feed(client, db_session, alice, hidden):
    bob, profile = await make_portal_user(db_session, username="bob")
    await _leave_traces(db_session, bob.id)
    assert await _seen_by_alice(client) == {(bob.id, kind) for kind in ("request", "achievement", "rating")}

    for field, value in hidden.items():
        setattr(profile, field, value)
    await db_session.commit()

    assert await _seen_by_alice(client) == set()


@pytest.mark.asyncio
async def test_the_private_ones_take_no_place_in_the_feed(client, db_session, alice):
    """Eleven of them came last: ten lines of each kind are read."""
    carol, _ = await make_portal_user(db_session, username="carol")
    await _leave_traces(db_session, carol.id)
    for number in range(11):
        member, _ = await make_portal_user(db_session, username=f"private-{number}", is_public=False)
        await _leave_traces(db_session, member.id)

    assert await _seen_by_alice(client) == {(carol.id, kind) for kind in ("request", "achievement", "rating")}
