"""What the polls gave, through a recalculation of everything: they came with the rules of today."""
from datetime import UTC, datetime

from constants.xp_actions import POLL_ANSWERED_XP_ACTION
from models.portal.achievement import Achievement
from tests._full_recalc_apply_helpers import (
    a_past_to_put_right,
    apply,
    everything,
    ledger_of,
    planned_here,
    trophy_of,
    undo,
    with_backups,
)
from tests._full_recalc_helpers import HOUR, UPDATED, earn, hold, plan_of, two_players


async def test_a_trophy_won_by_a_poll_on_the_day_of_the_update_keeps_its_day_and_its_bonus(db_session):
    """What a poll pays only names its day: from its first hour, it seems to come before the update."""
    alice = (await two_players(db_session))["alice"]
    trophy, bonus = await db_session.get(Achievement, "voter_1"), 20
    await earn(db_session, alice, POLL_ANSWERED_XP_ACTION, "one", 120, UPDATED.replace(hour=0))
    await hold(db_session, alice, trophy.id, UPDATED + 2 * HOUR, xp=trophy.xp_reward + bonus)

    plan = await plan_of(db_session, alice)

    assert (plan.redated, plan.taken) == ((), ())
    assert plan.xp_after == plan.xp


async def test_applied_then_undone_it_leaves_what_the_polls_paid(db_session, monkeypatch):
    planned_here(monkeypatch, db_session)
    with_backups(monkeypatch)
    alice = (await a_past_to_put_right(db_session))["alice"]
    await earn(db_session, alice, POLL_ANSWERED_XP_ACTION, "one", 100, datetime.now(UTC))
    await hold(db_session, alice, "voter_1", datetime.now(UTC))

    async def of_the_polls() -> tuple:
        paid = {row: said for row, said in (await ledger_of(db_session, alice)).items() if row[0] == POLL_ANSWERED_XP_ACTION or row[1].endswith("voter_1")}
        trophy = await trophy_of(db_session, alice, "voter_1")
        return paid, trophy.unlocked, trophy.unlocked_at

    before, theirs = await everything(db_session), await of_the_polls()
    applied = await apply(db_session)
    assert applied["taken"] and len(theirs[0]) == 3
    assert await of_the_polls() == theirs
    await undo(db_session, applied)
    assert await everything(db_session) == before
