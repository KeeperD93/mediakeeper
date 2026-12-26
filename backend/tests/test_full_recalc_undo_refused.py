"""When a recalculation cannot be undone, or not entirely; which one is, when there were several."""
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, update

from constants.full_recalc import (
    NOTHING_TO_UNDO,
    PORTAL_OPEN,
    RECALC_AWAITED_KEY,
    UNDO_FAILED,
)
from core.errors import CodedError
from models.portal.full_recalc_undo import FullRecalcUndo
from services.portal.admin_users_constants import (
    ACTION_DEBUG_FULL_RECALC_UNDONE,
)
from services.portal.full_recalc import (
    _plan,
    _undo,
    load_undoable,
)
from services.portal.full_recalc._journal import Review, load_review
from services.portal.recalc_lock import outside_recalculation, recalculation
from services.settings import get_setting
from tests._full_recalc_apply_helpers import (
    a_past_to_put_right,
    apply,
    closed_portal,
    everything,
    is_awaited,
    journal,
    planned_here,
    trophy_of,
    undo,
    with_backups,
)
from tests._full_recalc_helpers import UPDATED, erase_account
from tests._trophy_inventory_helpers import as_known_for_long, held_episode, shelve


@pytest.fixture
async def players(db_session, monkeypatch) -> dict[str, int]:
    planned_here(monkeypatch, db_session)
    with_backups(monkeypatch)
    return await a_past_to_put_right(db_session)


async def test_the_only_member_it_changed_deleted_since(db_session, players):
    applied = await apply(db_session)
    await erase_account(db_session, players["alice"])
    with pytest.raises(CodedError) as refused:  # their copy left with them
        await undo(db_session, applied)
    assert refused.value.code == NOTHING_TO_UNDO


@pytest.mark.parametrize("why_not", ["the portal is open", "it is too old", "it is another one", "nothing was applied"])
async def test_when_it_cannot_be_undone(db_session, players, why_not):
    applied = {"as_of": datetime.now(UTC).isoformat()} if why_not == "nothing was applied" else await apply(db_session)
    if why_not == "the portal is open":
        await closed_portal(db_session, False)
    elif why_not == "it is too old":
        await db_session.execute(update(FullRecalcUndo).values(written_at=datetime.now(UTC) - timedelta(days=30, minutes=1)))
        await db_session.commit()
    elif why_not == "it is another one":
        applied = {"as_of": (datetime.fromisoformat(applied["as_of"]) - timedelta(minutes=5)).isoformat()}
    before = await everything(db_session)
    async with outside_recalculation(db_session):  # at once, whatever else is not over
        with pytest.raises(CodedError) as refused:
            await undo(db_session, applied)
    assert refused.value.code == (PORTAL_OPEN if why_not == "the portal is open" else NOTHING_TO_UNDO)
    assert await everything(db_session) == before


async def test_the_portal_reopened_while_it_waits_its_turn(db_session, players, monkeypatch):
    applied = await apply(db_session)

    @asynccontextmanager
    async def at_last(db):
        await closed_portal(db, False)
        async with recalculation(db) as alone:
            yield alone

    monkeypatch.setattr(_undo, "recalculation", at_last)
    with pytest.raises(CodedError) as refused:
        await undo(db_session, applied)
    assert refused.value.code == PORTAL_OPEN and await load_undoable(db_session)


async def test_a_mark_the_second_one_lifted_comes_back_with_the_first_undone(db_session, players, monkeypatch):
    """The plan of Bob broke the first time, and the second one found nothing of his to write."""
    real, broken = _plan.plan_player, [players["bob"]]

    async def breaks(db, ctx, user_id):
        if user_id in broken:
            raise RuntimeError("Test rule broken")
        return await real(db, ctx, user_id)

    monkeypatch.setattr(_plan, "plan_player", breaks)
    first = await apply(db_session)
    broken.clear()
    second = await apply(db_session)
    assert (first["is_lifted"], second["is_lifted"], second["players"]) == (False, True, 0)
    assert (await undo(db_session, first))["is_awaited"] and await is_awaited(db_session)


async def test_a_member_who_leaves_while_it_is_undone(db_session, players, monkeypatch):
    applied, real = await apply(db_session), _undo._give_back

    async def gone(db, user_id, *args):
        await db.execute(delete(FullRecalcUndo).where(FullRecalcUndo.user_id == user_id))
        return await real(db, user_id, *args)

    monkeypatch.setattr(_undo, "_give_back", gone)
    undone = await undo(db_session, applied)
    assert (undone["players"], undone["gone"], undone["is_awaited"]) == (0, 1, True)


STAGES = ("write_states", "remove_as_written", "add_rows", "move_xp", "take_off_what_is_gone", "set_setting", "note_undone")


@pytest.mark.parametrize("stage", STAGES)
async def test_cut_at_any_stage_everything_stays_recalculated(db_session, players, monkeypatch, stage):
    applied = await apply(db_session)
    before, real, reached = await everything(db_session), getattr(_undo, stage), []

    async def cut(*args, **kwargs):
        await real(*args, **kwargs)
        reached.append(stage)
        raise RuntimeError("Test table full")

    monkeypatch.setattr(_undo, stage, cut)
    with pytest.raises(CodedError) as refused:
        await undo(db_session, applied)
    assert (refused.value.code, reached) == (UNDO_FAILED, [stage])
    assert await everything(db_session) == before and not await is_awaited(db_session)
    (told,) = await journal(db_session, ACTION_DEBUG_FULL_RECALC_UNDONE)
    assert told.payload["error"] == UNDO_FAILED
    # Not undone: the next one still finds nothing to do.
    review = await load_review(db_session)
    assert (review.left_of(players["alice"]), review.left_of(players["bob"])) == (frozenset(), {"season_binge_1"})

    monkeypatch.undo()
    assert (await undo(db_session, applied))["players"] == 1


async def test_the_last_one_alone_is_undone_and_the_first_one_stands(db_session, players):
    """The second one took what the first could not judge."""
    first = await apply(db_session)
    await as_known_for_long(db_session)
    await shelve(db_session, held_episode(1, series="On The Shelf", tmdb_id=99))
    second = await apply(db_session)
    assert (second["taken"], second["is_lifted"]) == (1, False)

    undone = await undo(db_session, second)

    assert (await trophy_of(db_session, players["bob"], "season_binge_1")).unlocked and undone["is_awaited"] is False
    assert (await load_review(db_session)).left_of(players["bob"]) == {"season_binge_1"}
    assert (await load_review(db_session)).left_of(players["alice"]) == frozenset()
    with pytest.raises(CodedError):
        await undo(db_session, first)


async def test_one_that_found_nothing_since_does_not_stand_in_the_way(db_session, players):
    first = await apply(db_session)
    assert (await apply(db_session))["players"] == 0
    assert (await undo(db_session, first))["is_awaited"]
    assert await get_setting(db_session, RECALC_AWAITED_KEY) == UPDATED.isoformat()
    assert await load_review(db_session) == Review()
