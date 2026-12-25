"""The correction judges the last trophies on what the installation asks for, without what it has nothing of."""
import pytest

from constants.achievements import LACKING_KEY
from models.portal.achievement import UserAchievement
from services.portal.achievements import seed_achievements
from services.portal.achievements_required import ULTIMATE, required_trophies
from services.portal.zone_correction import simulate_zone_correction
from services.settings import set_setting
from tests._zone_correction_helpers import (
    DAWN_UTC_ONLY,
    EARLY,
    at,
    freeze,
    hold,
    play,
    player,
    save_zone,
)

BINGE = "absolute_binge_1"


@pytest.mark.parametrize(("wrong", "taken"), [
    (BINGE, {BINGE}), (EARLY, {EARLY, ULTIMATE, "meta_master_dedication"}),
], ids=["cannot be earned here", "asked for here"])
async def test_a_trophy_taken_back_takes_the_last_ones_only_where_it_is_asked_for(db_session, monkeypatch, wrong, taken):
    """No library holds a series: Alice has all the rest, one of them thanks to the UTC clock alone."""
    freeze(monkeypatch)
    await seed_achievements(db_session)
    await save_zone(db_session)
    await set_setting(db_session, LACKING_KEY, '["series"]')
    alice = await player(db_session, "alice")
    if wrong == BINGE:  # Ten episodes of one UTC day, that are of two days in Paris.
        for number, hour in enumerate((*range(9, 18), 23), start=1):
            play(
                db_session, "alice", at(2026, 1, 5, hour, 30), item_id=f"episode-{number}", item_type="Episode",
                series_name="Test Series", season_number=1, episode_number=number,
            )
    else:
        play(db_session, "alice", DAWN_UTC_ONLY)
    await hold(db_session, alice, wrong)
    db_session.add_all([
        UserAchievement(user_id=alice, achievement_id=trophy, progress=1, unlocked=True, unlocked_at=at(2026, 3, 1))
        for trophy in required_trophies(True, frozenset({"series"})) - {wrong}
    ])
    await db_session.commit()

    summary = await simulate_zone_correction(db_session)
    assert {removal["achievement_id"] for removal in summary["removals"]} == taken
