"""What the plan adds up: the XP that makes a level, the days that date it, whom the ranking shows."""
from datetime import UTC, datetime

import pytest
from sqlalchemy import update

from constants.full_recalc import TakenBecause
from models.playback_stats import PlaybackCompletion, PlaybackSession
from models.portal.achievement import UserAchievement
from models.portal.audit import AdminAuditLog
from models.portal.profile import UserProfile
from services.portal import full_recalc
from services.portal.admin_users_constants import ACTION_DEBUG_WATCH_XP_RECALC_PLAYER
from services.portal.full_recalc import plan_all
from services.portal.xp import ACHIEVEMENT_XP_ACTION, level_floor_xp
from tests._full_recalc_helpers import (
    DAY,
    HOUR,
    NOW,
    UPDATED,
    WON,
    earn,
    hold,
    plan_of,
    said_of,
    two_players,
    user_of,
)
from tests._portal_profile_helpers import make_portal_user
from tests._trophy_loss_helpers import watch

LONG_AGO = datetime(2026, 1, 1, tzinfo=UTC)


@pytest.fixture
async def players(db_session) -> dict[str, int]:
    return await two_players(db_session)


def _film(key: str, started_at: datetime, **fields) -> PlaybackSession:
    return PlaybackSession(**{
        "session_key": key, "user_id": "emby-alice", "user_name": "alice", "item_id": f"film-{key}", "item_name": "Test Movie", "item_type": "Movie",
        "started_at": started_at, "last_seen_at": started_at + HOUR, "ended_at": started_at + HOUR, "completed_at": started_at + HOUR, "is_active": False, **fields,
    })


async def test_a_level_goes_with_what_the_trophies_that_go_had_brought(db_session, players):
    """The five hundred points of a Collector it does not deserve were what made it."""
    alice = players["alice"]
    await earn(db_session, alice, "daily_login", "2026-01-01", level_floor_xp(5) - 100, LONG_AGO)
    await hold(db_session, alice, "collector_1", WON, xp=500)
    await hold(db_session, alice, "veteran_1", WON)
    plan = await plan_of(db_session, alice)
    assert {one.achievement_id: one.reason for one in plan.taken} == {"collector_1": TakenBecause.TROPHIES_LEFT, "veteran_1": TakenBecause.LEVEL}


async def test_an_exploit_that_loses_its_date_still_makes_a_level(db_session, players):
    """Two members on one account of the media server: Ghost comes back without a day, and its points count from today."""
    alice, night = players["alice"], datetime(2026, 5, 1, 2, tzinfo=UTC)
    await watch(db_session, await user_of(db_session, "bob"), -50)
    await db_session.execute(update(PlaybackSession).values(measured=False))
    db_session.add(_film("night", night, measured=True, watched_seconds=3600))
    await make_portal_user(db_session, username="carol", emby_user_id="emby-bob")
    await hold(db_session, alice, "secret_ghost", night - 9 * DAY)
    short = level_floor_xp(5) - (await plan_of(db_session, alice)).total_xp
    await earn(db_session, alice, "daily_login", "2026-01-01", short, LONG_AGO)
    await db_session.commit()
    plan = await plan_of(db_session, alice)
    assert said_of(plan, "secret_ghost").at is None and said_of(plan, "veteran_1").at == NOW


async def test_a_collector_is_dated_by_the_true_days_of_what_it_counts(db_session, players):
    """The check that followed the update gave three of them the day of that check."""
    alice = players["alice"]
    await watch(db_session, await user_of(db_session, "alice"), *range(10))
    db_session.add(_film("dawn", datetime(2026, 3, 25, 5, 30, tzinfo=UTC)))
    for trophy_id in ("movie_buff_1", "secret_first_play", "secret_gourmet"):
        await hold(db_session, alice, trophy_id, UPDATED + HOUR)
    plan = await plan_of(db_session, alice)
    counted = [one.at for one in (*plan.given, *plan.redated) if not one.achievement_id.startswith(("collector", "veteran"))]
    assert all(counted) and len(counted) >= 5 and len(plan.redated) == 3
    assert said_of(plan, "collector_1").at == sorted(counted)[4]


@pytest.mark.parametrize("how", ["kept", "inserted"])
async def test_a_title_still_due_ranks_its_player(db_session, players, how):
    """Paid by the rule of today already, or paid at last."""
    await earn(db_session, players["alice"], "daily_login", "2026-03-10", 10, datetime(2026, 3, 10, 13, tzinfo=UTC))
    await watch(db_session, await user_of(db_session, "bob"), 0, reference="{item}:c{id}" if how == "kept" else "{item}:{day}")
    await db_session.execute(update(PlaybackCompletion).values(exclusive_seconds=3600))
    await db_session.commit()
    async with full_recalc._context.one_state(db_session):
        ctx = await full_recalc._context.build_context(db_session, NOW)
    assert ctx.ranked == {players["alice"], players["bob"]}


async def test_a_trophy_held_and_proved_is_not_told_to_go_down(db_session, players):
    await watch(db_session, await user_of(db_session, "alice"), *range(10))
    await hold(db_session, players["alice"], "movie_buff_1", WON)
    await db_session.execute(update(UserAchievement).values(progress=57))  # films only begun counted, once
    await db_session.commit()
    assert (await plan_of(db_session, players["alice"])).lower == {}


async def test_the_journal_of_somebody_erased_is_still_read(db_session, players):
    """What it had copied of them is gone, « undo » included."""
    db_session.add(AdminAuditLog(target_user_id=999, action=ACTION_DEBUG_WATCH_XP_RECALC_PLAYER, payload={"xp": [10, 0]}))
    await db_session.commit()
    assert (await plan_all(db_session, NOW)).failed == ()


async def test_the_points_of_a_trophy_there_is_no_more_stay(db_session, players):
    """Its row outlives it: nothing judges it, and nothing breaks on it."""
    await earn(db_session, players["alice"], ACHIEVEMENT_XP_ACTION, "ach:retired_1", 50, WON)
    await db_session.commit()
    assert (await plan_of(db_session, players["alice"])).xp_after == 50


async def test_the_xp_of_a_player_never_falls_below_nothing(db_session, players):
    """The ledger holds more than the profile: what goes is more than there was."""
    alice = players["alice"]
    await hold(db_session, alice, "movie_buff_5", WON)
    await db_session.execute(update(UserProfile).where(UserProfile.user_id == alice).values(xp=10))
    await db_session.commit()
    plan = await plan_of(db_session, alice)
    assert plan.total_xp < 0 and (plan.xp_after, plan.level_after) == (0, 1)
