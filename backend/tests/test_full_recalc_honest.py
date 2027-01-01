"""A trophy that was earned is never taken back, whatever happened since; one that was not still goes.

A drawn world (``_full_recalc_worlds``), then one thing that happens in it (``_full_recalc_events``). Whatever
the plan takes back then, it takes back by mistake, but for what is accepted below.
"""
import random

import pytest

from services.portal.achievement_defs import ACHIEVEMENT_DEFS
from services.portal.full_recalc import plan_all
from services.portal.full_recalc._policy import ENDURANCE, NEVER_TAKEN, STANDING
from services.portal.trophy_rules import rule_key
from tests._full_recalc_events import EVENTS
from tests._full_recalc_helpers import DAY, WON, hold
from tests._full_recalc_worlds import a_world, earn_everything, taken_by_mistake

# Trophies that go all the same, and why.
ACCEPTED = {
    # TMDB says now that the film is of another year, or of no collection: nothing keeps what it said then. What counts them goes along.
    "titles_identified_again": {"time_traveler", "secret_classic", "secret_triple", "collector", "veteran"},
}


@pytest.mark.parametrize(("seed", "plays", "in_full"), [(1, 300, True), (2, 150, True), (10, 300, False)], ids=["imported", "told in full", "as they come"])
@pytest.mark.parametrize("event", EVENTS)
async def test_what_was_earned_stays_whatever_happened_since(db_session, event, seed, plays, in_full):
    """Few plays leave a level hanging by a few titles, many leave more trophies to lose."""
    taken = await taken_by_mistake(db_session, event, seed, plays, in_full=in_full)
    accepted = tuple(ACCEPTED.get(event, ()))
    assert [one for one in taken if not (accepted and one[1].startswith(accepted))] == []


JUDGED = {one["id"]: rule for one in ACHIEVEMENT_DEFS if (rule := rule_key(one["id"], one["condition_type"])) not in {*NEVER_TAKEN, *STANDING, *ENDURANCE}}


@pytest.mark.parametrize(("seed", "plays"), [(1, 300), (2, 150)])
async def test_these_worlds_have_everything_to_lose(db_session, seed, plays):
    """Or the test above could pass on players nothing is ever taken from: what nobody earned goes from each of them."""
    rng = random.Random(seed)
    who = await a_world(db_session, "nothing", seed, rng, plays, in_full=True)
    earned = await earn_everything(db_session)
    stolen = {user_id: [one for one in JUDGED if (user_id, one) not in earned and rng.random() < 0.5] for user_id in who.values()}
    for user_id, trophies in stolen.items():
        for trophy_id in trophies:
            await hold(db_session, user_id, trophy_id, WON - rng.randrange(1, 90) * DAY)

    players = (await plan_all(db_session)).players

    assert len(players) == 4
    for player in players:
        gone = {one.achievement_id for one in player.taken}
        assert len(stolen[player.user_id]) > 15 and len(gone.intersection(stolen[player.user_id])) >= 0.8 * len(stolen[player.user_id])
        assert not any((player.user_id, one) in earned for one in gone)
