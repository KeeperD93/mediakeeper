"""The "Trophy unlocked!" window: what it still owes a member, and to whom."""
import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from models.portal.achievement import UserAchievement
from models.portal.request import MediaRequest
from models.portal.xp_boost import XpBoostEvent
from models.portal.xp_ledger import XpLedger
from services.portal.achievement_defs import ACHIEVEMENT_DEFS
from services.portal.achievements import check_all_achievements, seed_achievements
from services.portal.admin_debug import admin_lock_achievement
from services.portal.unlock_window import mark_shown
from tests._portal_profile_helpers import PORTAL_COOKIE, make_portal_user, portal_token
from tests._postgres_database import needs_postgres
from tests._unlock_window_helpers import COUNT, SHOWN, UNLOCKS, due, owe, waiting

DEFS = {trophy["id"]: trophy for trophy in ACHIEVEMENT_DEFS}


@pytest.fixture
async def alice(client, db_session) -> int:
    """Alice, signed in, on an instance that knows every trophy."""
    await seed_achievements(db_session)
    user, _ = await make_portal_user(db_session, username="alice")
    client.cookies.set(PORTAL_COOKIE, portal_token(user.username))
    return user.id


async def test_a_trophy_just_won_waits_for_the_window(client, db_session, alice):
    await owe(db_session, alice, "requester_1")

    await check_all_achievements(db_session, alice)

    assert await waiting(client) == [
        {
            "id": "requester_1",
            "name_key": DEFS["requester_1"]["name_key"],
            "icon": DEFS["requester_1"]["icon"],
            # Given without any: only what was paid is told.
            "xp": 0,
        },
    ]
    # The bell's own call says there is something to show, so no page asks for it on top.
    assert (await client.get(COUNT)).json() == {"unread": 1, "unlocks": 1}


@pytest.mark.parametrize("bonus", [1, 2], ids=["no bonus", "double XP"])
async def test_the_window_tells_the_xp_the_trophy_really_paid(client, db_session, alice, bonus):
    now = datetime.now(UTC)
    window = {"starts_at": now - timedelta(hours=1), "ends_at": now + timedelta(hours=1)}
    bob, _ = await make_portal_user(db_session, username="bob")
    db_session.add_all([
        XpBoostEvent(name="Test Bonus", multiplier=bonus, enabled=True, **window),
        *(MediaRequest(user_id=who, tmdb_id=12345, media_type="movie", title="Test Movie") for who in (alice, bob.id)),
    ])
    await db_session.commit()

    for who in (alice, bob.id):
        await check_all_achievements(db_session, who)
    # Same trophy, another amount: the window reads the member's own.
    await db_session.execute(update(XpLedger).where(XpLedger.user_id == bob.id).values(xp=1))
    await db_session.commit()

    paid = bonus * DEFS["requester_1"]["xp_reward"]
    assert [(trophy["id"], trophy["xp"]) for trophy in await waiting(client)] == [("requester_1", paid)]


async def test_a_trophy_taken_back_then_won_again_tells_no_xp(client, db_session, alice):
    db_session.add(MediaRequest(user_id=alice, tmdb_id=12345, media_type="movie", title="Test Movie"))
    await check_all_achievements(db_session, alice)
    await db_session.execute(update(XpLedger).values(created_at=datetime.now(UTC) - timedelta(days=2)))
    await admin_lock_achievement(db_session, alice, "requester_1")
    db_session.expire_all()

    await check_all_achievements(db_session, alice)

    # The ledger pays a trophy once: this second win gave nothing.
    assert [(trophy["id"], trophy["xp"]) for trophy in await waiting(client)] == [("requester_1", 0)]


async def test_a_secret_won_gives_its_name_to_its_winner(client, db_session, alice):
    await owe(db_session, alice, "secret_night_owl")
    await check_all_achievements(db_session, alice)

    assert [trophy["name_key"] for trophy in await waiting(client)] == [DEFS["secret_night_owl"]["name_key"]]


async def test_the_rarest_come_first(client, db_session, alice):
    await owe(db_session, alice, "movie_buff_1", "movie_buff_3", "movie_buff_2")
    await check_all_achievements(db_session, alice)

    assert [trophy["id"] for trophy in await waiting(client)] == ["movie_buff_3", "movie_buff_2", "movie_buff_1"]


async def test_trophies_from_before_the_window_are_not_waiting(client, db_session, alice):
    await owe(db_session, alice, "movie_buff_1", notified=True)
    await check_all_achievements(db_session, alice)

    assert await waiting(client) == []
    assert (await client.get(COUNT)).json() == {"unread": 0, "unlocks": 0}


async def test_a_trophy_is_shown_by_the_first_page_that_says_so(client, db_session, alice):
    await owe(db_session, alice, "movie_buff_1", "movie_buff_2")
    await check_all_achievements(db_session, alice)

    first = await client.post(SHOWN, json={"achievement_ids": ["movie_buff_1"]})
    second = await client.post(SHOWN, json={"achievement_ids": ["movie_buff_1", "movie_buff_2"]})

    assert first.json() == {"shown": ["movie_buff_1"]}
    assert second.json() == {"shown": ["movie_buff_2"]}
    assert await waiting(client) == []
    # The bell keeps both: they are two different marks.
    assert (await client.get(COUNT)).json() == {"unread": 2, "unlocks": 0}


async def test_a_member_marks_their_own_trophies_only(client, db_session, alice):
    bob, _ = await make_portal_user(db_session, username="bob")
    await owe(db_session, bob.id, "movie_buff_1")
    await check_all_achievements(db_session, bob.id)

    answer = await client.post(SHOWN, json={"achievement_ids": ["movie_buff_1"]})

    # The same answer as for a trophy that does not exist: nothing of Bob's is told.
    assert (answer.status_code, answer.json()) == (200, {"shown": []})
    assert await waiting(client) == []
    assert await due(db_session, bob.id) == {"movie_buff_1"}


@pytest.mark.parametrize("body", [
    {},
    {"achievement_ids": []},
    {"achievement_ids": [""]},
    {"achievement_ids": ["x" * 51]},
    {"achievement_ids": ["movie_buff_1\u0000"]},
    {"achievement_ids": ["movie_buff_1"] * (len(ACHIEVEMENT_DEFS) + 1)},
    {"achievement_ids": "movie_buff_1"},
    {"achievement_ids": ["movie_buff_1"], "user_id": 1},
], ids=[
    "nothing", "no trophy", "empty name", "name too long", "null character", "more than there are", "not a list",
    "somebody else",
])
async def test_a_body_that_names_no_trophy_is_refused(client, alice, body):
    assert (await client.post(SHOWN, json=body)).status_code == 422


async def test_every_trophy_there_is_fits_in_one_call(client, alice):
    answer = await client.post(SHOWN, json={"achievement_ids": list(DEFS)})
    assert (answer.status_code, answer.json()) == (200, {"shown": []})


async def test_a_visitor_reads_and_marks_nothing(client):
    assert (await client.get(UNLOCKS)).status_code == 401
    assert (await client.post(SHOWN, json={"achievement_ids": ["movie_buff_1"]})).status_code == 401


async def test_a_trophy_taken_back_no_longer_waits_until_it_is_won_again(client, db_session, alice):
    await owe(db_session, alice, "movie_buff_1")
    await check_all_achievements(db_session, alice)
    taken_back = update(UserAchievement).where(UserAchievement.user_id == alice)

    # As the correction of the trophies leaves it.
    await db_session.execute(taken_back.values(unlocked=False, unlocked_at=None, notified=False))
    await db_session.commit()
    assert await waiting(client) == []

    await owe(db_session, alice, "movie_buff_1")
    await check_all_achievements(db_session, alice)
    assert [trophy["id"] for trophy in await waiting(client)] == ["movie_buff_1"]


async def test_a_row_written_without_the_mark_owes_nothing(db_session, alice):
    """What the version before this one writes, after a step back and forth."""
    row = {"user_id": alice, "achievement_id": "movie_buff_1", "progress": 10, "unlocked": True, "notified": True}
    await db_session.execute(UserAchievement.__table__.insert().values(row))
    await db_session.commit()

    assert (await db_session.scalars(select(UserAchievement.window_due))).all() == [False]


@needs_postgres
async def test_two_devices_at_once_share_the_trophies(db_session, alice):
    trophies = [trophy for trophy in DEFS if trophy.startswith("movie_buff_")]
    await owe(db_session, alice, *trophies)
    await check_all_achievements(db_session, alice)

    async def device(order):
        async with AsyncSession(db_session.bind, expire_on_commit=False) as session:
            return await mark_shown(session, alice, order)

    async with asyncio.timeout(30):
        shown = await asyncio.gather(*(device(order) for order in (trophies, trophies[::-1]) * 4))

    assert sorted(trophy for one in shown for trophy in one) == sorted(trophies)
