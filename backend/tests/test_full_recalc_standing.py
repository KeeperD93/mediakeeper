"""The trophies earned by holding others, or by the level, on what a recalculation leaves of the rest."""
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from constants.full_recalc import KeptBecause, TakenBecause
from services.portal.achievements_required import (
    ULTIMATE,
    asked_by,
    master_thresholds,
    required_of,
    trophies_of,
)
from services.portal.full_recalc._judge import Holder, Past, below_what_stays
from services.portal.full_recalc._outcome import Given, Kept, Redated, Taken
from services.portal.full_recalc._policy import STANDING
from services.portal.full_recalc._standing import Before, standing
from services.portal.trophy_rules import Need, Player
from services.portal.xp import level_floor_xp
from tests.test_full_recalc_table import TROPHIES

NOW = datetime(2026, 6, 15, 12, tzinfo=UTC)
DAY = timedelta(days=1)
UPDATED, WON = NOW - DAY, NOW - 20 * DAY
PAST = Past(updated_at=UPDATED)
ALL = [one for one in TROPHIES.values() if one.rule in STANDING]
OTHERS = [one for one in TROPHIES.values() if one.rule not in STANDING]
SOMEBODY_ELSE = frozenset({1, 2})


def _asks(owned) -> frozenset[str]:
    return required_of(1, SOMEBODY_ELSE, frozenset(), frozenset(owned))


def after(left: dict, *held: str, xp: int = 0, won_at: datetime | None = WON, gifts=(), paid: bool = True, gains=(), won_with=(), lost=()) -> dict:
    """What becomes of the standing trophies ``held`` with ``left`` of the others, by trophy. ``lost``: those that go, by date."""
    holder = Holder(
        1, Player(NOW, UTC), dict.fromkeys(held, won_at) | dict.fromkeys(left, WON) | dict(lost), {one: TROPHIES[one].xp for one in held if paid},
        gifts=frozenset(gifts), won_with=dict(won_with),
    )
    outcomes = standing(ALL, holder, PAST, Before(held=left, xp=xp, gains=gains, asks=_asks), NOW)
    assert len({one.achievement_id for one in outcomes}) == len(outcomes)
    return {one.achievement_id: one for one in outcomes}


def some(count: int) -> dict:
    return {one.id: WON - n * DAY for n, one in enumerate(OTHERS[:count])}


def test_collector_goes_with_the_trophies_it_counted():
    assert after(some(5), "collector_1") == {}
    assert after(some(4), "collector_1") == {"collector_1": Taken("collector_1", 4, 5, TakenBecause.TROPHIES_LEFT, 20)}


def test_tiers_do_not_hold_each_other_up():
    """Fourteen others and the first tier make fifteen: the second is theirs, the third is not."""
    assert after(some(14), "collector_1", "collector_2") == {}
    lost = after(some(13), "collector_1", "collector_2", "collector_3")
    assert {one: (what.found, what.asked) for one, what in lost.items()} == {"collector_2": (14, 15), "collector_3": (14, 30)}


def test_one_that_stays_counts_for_the_others():
    """Given by hand, or left by an admin: whatever counts it counts it."""
    held = ("collector_1", "veteran_5")
    assert set(after(some(4), *held)) == {"collector_1", "veteran_5"}
    # Four and itself would make five: it proves nothing of its own.
    assert after(some(4), "collector_1", gifts={"collector_1"}) == {"collector_1": Kept("collector_1", KeptBecause.GIFT)}
    kept = after(some(4), *held, gifts={"veteran_5"})
    assert kept == {"veteran_5": Kept("veteran_5", KeptBecause.GIFT)}


def test_the_tiers_under_one_that_stays_are_kept_and_count():
    """The third left by an admin: one trophy, the two others and the level make four, of the five the first asks for."""
    held = ("collector_1", "collector_2", "collector_3")
    short = level_floor_xp(5) - TROPHIES["collector_1"].xp - TROPHIES["collector_2"].xp - TROPHIES["collector_3"].xp
    kept = after(some(1), *held, "veteran_1", gifts={"collector_3"}, xp=short)
    below = {one: Kept(one, KeptBecause.A_HIGHER_TIER_STAYS) for one in ("collector_1", "collector_2")}
    assert kept == {**below, "collector_3": Kept("collector_3", KeptBecause.GIFT)}  # and the level their points make stays
    # Twelve and those three make fifteen: the second is theirs. One that is not held is given to nobody.
    assert set(after(some(12), *held, "veteran_1", gifts={"collector_3"}, xp=short)) == {"collector_3"}
    assert "collector_2" not in after(some(3), "collector_1", "collector_3", gifts={"collector_3"})
    assert after(some(1), *held, gifts={"collector_1", "collector_3"})["collector_1"].reason is KeptBecause.GIFT
    assert isinstance(after(some(3), *held, gifts={"collector_1"})["collector_2"], Taken)


def test_the_highest_tier_that_stays_tells_whatever_the_order():
    third_first = [TROPHIES[f"collector_{tier}"] for tier in (3, 2, 1)]
    assert below_what_stays(third_first, {"collector_3", "collector_2"}) == {"collector_2", "collector_1"}


def test_veteran_follows_the_level_once_the_xp_is_made_again():
    fifth = level_floor_xp(5)
    assert after({}, "veteran_1", xp=fifth) == {}
    assert after({}, "veteran_1", xp=fifth - 1) == {"veteran_1": Taken("veteran_1", 4, 5, TakenBecause.LEVEL, 20)}
    given = after({}, xp=fifth, gains=[(WON, fifth - 10), (WON + DAY, 10)])
    assert given == {"veteran_1": Given("veteran_1", WON + DAY, 20, 5)}


@pytest.mark.parametrize(("fields", "reason"), [
    ({"doubts": {Need.PLAYS: WON - DAY}}, KeptBecause.PLAYS_LOST), ({"doubts": {Need.PLAYS: WON + DAY}}, TakenBecause.LEVEL),
    ({"doubts": {Need.OTHERS: WON - DAY}}, TakenBecause.LEVEL),
    ({"erased_at": WON + DAY}, KeptBecause.PLAYS_ERASED), ({"erased_at": WON - DAY}, TakenBecause.LEVEL),
    # Ten points short of the level, that titles left out since had brought, or part of them. Collector goes, and what it
    # had brought makes up for nothing.
    ({"left_out": 10}, KeptBecause.MAY_HAVE_COUNTED), ({"left_out": 9}, TakenBecause.LEVEL),
])
def test_a_level_made_of_plays_that_are_gone_stays(fields, reason):
    """It was reached: what is missing is the XP of what was erased, or left out, since."""
    left_out, player = fields.pop("left_out", 0), Player(NOW, UTC, doubts=fields.pop("doubts", {}))
    holder = Holder(1, player, {"veteran_1": WON, "collector_1": WON}, {"veteran_1": 20, "collector_1": 20}, **fields)
    before = Before(held={}, xp=level_floor_xp(5) - 10, gains=(), asks=_asks, left_out=left_out)
    found = {one.achievement_id: one.reason for one in standing(ALL, holder, PAST, before, NOW)}
    assert found == {"veteran_1": reason, "collector_1": TakenBecause.TROPHIES_LEFT}


def test_a_level_left_out_titles_made_counts_what_stays_with_it():
    """The fifth trophy is the level itself: Collector then stays, and its points make the next one."""
    points = TROPHIES["veteran_1"].xp + TROPHIES["collector_1"].xp
    holder = Holder(1, Player(NOW, UTC), dict.fromkeys(("veteran_1", "veteran_2", "collector_1"), WON) | some(4), {"veteran_1": 20, "collector_1": 20})
    held = dict(some(4))
    for left_out, kept in ((level_floor_xp(15) - points, {"veteran_1", "veteran_2"}), (level_floor_xp(15) - points - 1, {"veteran_1"})):
        outcomes = standing(ALL, replace(holder, paid=holder.paid | {"veteran_2": 0}), PAST, Before(held=held, xp=0, gains=(), asks=_asks, left_out=left_out), NOW)
        assert {one.achievement_id for one in outcomes if isinstance(one, Kept)} == kept


def test_what_a_standing_trophy_brings_can_give_another():
    """Collector pays the points that were missing to the level."""
    short = level_floor_xp(5) - TROPHIES["collector_1"].xp
    assert after(some(4), xp=short) == {}
    given = after(some(5), xp=short)
    assert set(given) == {"collector_1", "veteran_1"}
    # Nothing says when the XP of before the ledger came: no day either.
    assert given["veteran_1"] == Given("veteran_1", None, 20, 5) and given["collector_1"].at == WON


@pytest.mark.parametrize("missing", [0, 1])
def test_a_master_asks_for_all_of_its_category(missing):
    master = "meta_master_community"
    required = _asks(())
    asked = [one for one in trophies_of("community") if one in required]
    left = dict.fromkeys(asked[missing:], WON)
    outcome = after(left, master, won_with={master: 1}, lost={asked[0]: WON}).get(master)
    threshold = master_thresholds(required)[master]
    assert threshold == len(asked)
    assert outcome == (Taken(master, threshold - 1, threshold, TakenBecause.TROPHIES_LEFT, 2000) if missing else None)


@pytest.mark.parametrize(("lost_at", "stays"), [("never held", True), (WON + DAY, True), (WON, False), (WON - DAY, False), (None, False)])
@pytest.mark.parametrize("master", ["meta_master_community", "secret_ultimate_collector"])
def test_what_is_made_of_others_stays_when_it_misses_what_it_did_not_ask_for(master, lost_at, stays):
    """Nobody else played then, or no series was there, or the trophy itself: what was not held was not asked for."""
    asked = asked_by(master, _asks(()))
    missing = "organizer_1"
    assert missing in asked
    lost = {} if lost_at == "never held" else {missing: lost_at}
    standing_too = [one for one in asked if TROPHIES[one].rule in STANDING]
    left = after(dict.fromkeys(asked - {missing, *standing_too}, WON), master, *standing_too, xp=level_floor_xp(50), lost=lost)
    assert left[master] == (
        Kept(master, KeptBecause.MORE_IS_ASKED) if stays
        else Taken(master, 0 if master == ULTIMATE else len(asked) - 1, 1 if master == ULTIMATE else len(asked), TakenBecause.TROPHIES_LEFT, TROPHIES[master].xp)
    )


def test_the_ultimate_collector_asks_for_everything_masters_included():
    everything = {one.id: WON for one in OTHERS}
    given = after(everything, xp=level_floor_xp(50), gains=[(WON, level_floor_xp(50))])
    assert {one.id for one in ALL} == set(given) and all(isinstance(one, Given) for one in given.values())
    without = {one: at for one, at in everything.items() if one != "movie_buff_5"}
    left = after(without, "secret_ultimate_collector", "meta_master_watching", xp=level_floor_xp(50), lost={"movie_buff_5": WON})
    assert {one for one, what in left.items() if isinstance(what, Taken)} == {"secret_ultimate_collector", "meta_master_watching"}


def test_a_master_with_nothing_left_to_ask_for_stays():
    """The media server holds no series any more, say: it was won when there were some."""
    required = _asks(()) - {*trophies_of("community"), "meta_master_community"}
    holder = Holder(1, Player(NOW, UTC), {"meta_master_community": WON}, {"meta_master_community": 2000})
    outcomes = standing(ALL, holder, PAST, Before(held={}, xp=0, gains=(), asks=lambda owned: required), NOW)
    assert Kept("meta_master_community", KeptBecause.MORE_IS_ASKED) in outcomes


def test_the_bonus_a_collector_loses_makes_no_level():
    """Given since the update at three times its worth, it goes back to twenty points: ten short of the level."""
    holder = Holder(1, Player(NOW, UTC), {"collector_1": UPDATED + timedelta(hours=1)} | dict.fromkeys(some(5), WON), {"collector_1": 60})
    outcomes = standing(ALL, holder, PAST, Before(held=some(5), xp=level_floor_xp(5) - 30, gains=(), asks=_asks), NOW)
    assert [(one.achievement_id, one.xp_moves) for one in outcomes] == [("collector_1", -40)]


def test_one_given_since_the_update_goes_back_to_its_day():
    given = after(some(5), "collector_1", won_at=UPDATED + timedelta(hours=1))
    assert given == {"collector_1": Redated("collector_1", UPDATED + timedelta(hours=1), WON, 0)}


@pytest.mark.parametrize(("fields", "reason"), [
    ({"won_at": None}, KeptBecause.UNDATED), ({"paid": False}, KeptBecause.NO_XP_ROW), ({"won_at": UPDATED}, KeptBecause.WON_WITH_THESE_RULES),
])
def test_what_holds_the_others_back_holds_these_too(fields, reason):
    assert after({}, "collector_1", **fields) == {"collector_1": Kept("collector_1", reason)}
