"""A second recalculation takes back what the first could not judge, and nothing else: what went with the first,
a gain without its play, a former ranking, was what kept the rest."""
from datetime import UTC, datetime

import pytest
from sqlalchemy import func, select

from constants.full_recalc import LAST_TRACES, KeptBecause
from models.portal.audit import AdminAuditLog
from services.portal.admin_debug import admin_lock_achievement
from services.portal.admin_users_constants import (
    ACTION_DEBUG_FULL_RECALC,
    ACTION_DEBUG_FULL_RECALC_PLAYER,
)
from services.portal.full_recalc import _plan, plan_all
from services.portal.full_recalc._journal import Review, load_review
from tests._full_recalc_apply_helpers import (
    a_past_to_put_right,
    apply,
    copy_of,
    is_awaited,
    journal,
    planned_here,
    with_backups,
)
from tests._full_recalc_helpers import (
    DAY,
    UPDATED,
    WON,
    earn,
    hold,
    plan_of,
    said_of,
    write,
)
from tests._trophy_inventory_helpers import as_known_for_long, held_episode, shelve


@pytest.fixture
async def players(db_session, monkeypatch) -> dict[str, int]:
    planned_here(monkeypatch, db_session)
    with_backups(monkeypatch)
    return await a_past_to_put_right(db_session)


async def _libraries_known(db) -> None:
    await as_known_for_long(db)
    await shelve(db, held_episode(1, series="On The Shelf", tmdb_id=99))


async def test_what_could_not_be_judged_goes_the_next_time_and_nothing_else(db_session, players):
    bob = players["bob"]
    await apply(db_session)
    # Won by mistake as well, and proved then by what is gone since.
    await hold(db_session, bob, "movie_buff_2", WON)
    await _libraries_known(db_session)

    plan = await plan_of(db_session, bob, as_of=datetime.now(UTC))
    assert [one.achievement_id for one in plan.taken] == ["season_binge_1"]
    assert said_of(plan, "movie_buff_2").reason is KeptBecause.ALREADY_RECALCULATED

    applied = await apply(db_session)
    assert (applied["taken"], applied["is_lifted"]) == (1, False)
    assert (await load_review(db_session)).left_of(bob) == frozenset()
    # The last one alone can be undone: Alice had nothing in it.
    assert await copy_of(db_session, bob) and await copy_of(db_session, players["alice"]) is None
    assert all(one.is_empty for one in (await plan_all(db_session)).players)


async def test_a_trophy_given_since_keeps_its_day(db_session, players):
    """Proved from before the update, and given by a check after the recalculation: what is found later is news."""
    alice = players["alice"]
    await apply(db_session)
    await admin_lock_achievement(db_session, alice, "movie_buff_1")
    await hold(db_session, alice, "movie_buff_1", UPDATED + 2 * DAY, paid=False)
    assert (await plan_of(db_session, alice, as_of=datetime.now(UTC))).is_empty


async def test_what_still_cannot_be_judged_is_left_to_the_next_one(db_session, players):
    await apply(db_session)
    await apply(db_session)
    await _libraries_known(db_session)
    assert [one.achievement_id for one in (await plan_of(db_session, players["bob"])).taken] == ["season_binge_1"]


@pytest.mark.parametrize("lost", [True, False])
async def test_a_play_lost_before_the_first_one_still_tells_the_second(db_session, players, lost):
    """Its row of XP went with the first one: the journal alone has it."""
    bob = players["bob"]
    if lost:
        await earn(db_session, bob, "watch_episode", "gone:2026-03-01", 20, datetime(2026, 3, 1, 21, tzinfo=UTC))
        await db_session.commit()
    await apply(db_session)
    kept = [line.payload.get(LAST_TRACES) for line in await journal(db_session, ACTION_DEBUG_FULL_RECALC_PLAYER) if line.target_user_id == bob]
    assert kept == [[{"action": "watch_episode", "reference": "gone:2026-03-01", "created_at": "2026-03-01T21:00:00+00:00"}] if lost else None]
    await _libraries_known(db_session)

    said = said_of(await plan_of(db_session, bob), "season_binge_1")

    assert said.reason == (KeptBecause.PLAYS_LOST if lost else "whole_on_the_day")


async def test_somebody_whose_plan_broke_is_recalculated_the_next_time_alone(db_session, players, monkeypatch):
    alice, bob = players["alice"], players["bob"]
    await hold(db_session, bob, "movie_buff_2", WON)
    real, broken = _plan.plan_player, [bob]

    async def breaks(db, ctx, user_id):
        if user_id in broken:
            raise RuntimeError("Test rule broken")
        return await real(db, ctx, user_id)

    monkeypatch.setattr(_plan, "plan_player", breaks)
    applied = await apply(db_session)
    assert (applied["players"], applied["broken"], applied["is_lifted"]) == (1, 1, False) and await is_awaited(db_session)

    broken.clear()
    await hold(db_session, alice, "movie_buff_2", WON)  # what the first one had left her, had it been there
    plans = {one.user_id: one for one in (await plan_all(db_session)).players}
    assert [one.achievement_id for one in plans[bob].taken] == ["movie_buff_2"] and plans[alice].is_empty

    assert (await apply(db_session))["is_lifted"] and not await is_awaited(db_session)
    assert (await load_review(db_session)).left_of(bob) == {"season_binge_1"}


async def test_one_that_was_not_written_leaves_everything_to_do(db_session, players):
    db_session.add(AdminAuditLog(action=ACTION_DEBUG_FULL_RECALC, payload={"as_of": UPDATED.isoformat(), "error": "apply_failed"}))
    await db_session.commit()
    assert await load_review(db_session) == Review()
    assert (await plan_of(db_session, players["alice"])).taken


async def test_what_is_left_is_known_from_the_day_of_the_update(db_session, players):
    """The mark is gone: what was won after it was won by these rules."""
    bob = players["bob"]
    await hold(db_session, bob, "completionist_1", UPDATED + DAY)
    await apply(db_session)
    await _libraries_known(db_session)
    plan = await plan_of(db_session, bob)
    assert [one.achievement_id for one in plan.taken] == ["season_binge_1"]
    assert said_of(plan, "completionist_1").reason in (KeptBecause.WON_WITH_THESE_RULES, KeptBecause.ALREADY_RECALCULATED)


async def test_a_member_nobody_can_tell_anything_of_has_one_line(db_session, players):
    await write(db_session, await plan_all(db_session))
    assert await db_session.scalar(select(func.count()).where(AdminAuditLog.target_user_id == players["bob"])) == 1
