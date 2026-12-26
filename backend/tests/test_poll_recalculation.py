"""What the polls gave, through a recalculation of everything: they came with the rules of today."""
from constants.xp_actions import POLL_ANSWERED_XP_ACTION
from models.portal.achievement import Achievement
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
