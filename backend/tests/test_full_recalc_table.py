"""Rule by rule: whether a trophy its history no longer proves goes, what the screen then says, and what is
enough of a doubt for it to stay."""
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from constants.full_recalc import KeptBecause, TakenBecause
from services.portal.achievement_defs import ACHIEVEMENT_DEFS
from services.portal.full_recalc._careful import Careful, Doubts
from services.portal.full_recalc._judge import (
    Holder,
    InQuestion,
    NotTold,
    Outcome,
    Past,
    Trophy,
    judge,
    settle,
)
from services.portal.full_recalc._outcome import (
    Given,
    Kept,
    PlayerPlan,
    Redated,
    Taken,
    WatchPlan,
)
from services.portal.full_recalc._policy import (
    ENDURANCE,
    NEVER_TAKEN,
    STANDING,
    TAKEN_BECAUSE,
)
from services.portal.trophy_rules import RULES, Need, Others, Player, Title, rule_key
from services.portal.trophy_rules._others import OtherPlay
from services.portal.trophy_rules._play import Break
from tests._trophy_inventory_helpers import a_library
from tests._trophy_rule_helpers import a_play, dropped, player_of

DAY, HOUR, MINUTE = timedelta(days=1), timedelta(hours=1), timedelta(minutes=1)
NOW = datetime(2026, 6, 15, 12, tzinfo=UTC)
UPDATED, WON, PAST_START = NOW - DAY, NOW - 20 * DAY, NOW - 300 * DAY
PAST = Past(updated_at=UPDATED, first_pause=PAST_START, first_reading=UPDATED)
NO_OTHER_DOUBT = Doubts(first_reading=UPDATED)
SECOND = 10_000_000
TROPHIES = {
    d["id"]: Trophy(d["id"], rule_key(d["id"], d["condition_type"]), d["threshold"], d["xp_reward"]) for d in ACHIEVEMENT_DEFS
}
DIRECT = {one.id: one for one in TROPHIES.values() if one.rule not in STANDING}
# Everything there is to count, and nothing in it.
NOTHING = {
    "counters": {key: () for key in RULES if Need.COUNTERS in RULES[key].needs},
    "titles": {"item-1": Title(2026, "fr", NOW - 900 * DAY, None, False, name="Test Movie", tmdb_id=1, genre_ids=(18,), christmas=False)},
}


def holder(plays=(), *trophies: str, won_at: datetime | None = WON, paid: bool = True, **fields) -> Holder:
    """Alice, who holds these trophies, won long ago and paid; ``fields`` of the player, or of the holder."""
    about = {name: fields.pop(name) for name in ("gifts", "won_with", "erased_at") if name in fields}
    player = player_of([*plays], **{"now": NOW, "has_picture": False, **NOTHING, **fields})
    return Holder(1, player, dict.fromkeys(trophies, won_at), {one: TROPHIES[one].xp for one in trophies if paid}, **about)


def outcome_of(trophy_id: str, held: Holder, past: Past = PAST, besides: Doubts = NO_OTHER_DOUBT) -> Outcome | None:
    trophy = TROPHIES[trophy_id]
    found = judge(trophy, held, past)
    return settle(found, held, Careful(held.player, besides)) if isinstance(found, InQuestion) else found


def reason_of(trophy_id: str, plays=(), *, past: Past = PAST, besides: Doubts = NO_OTHER_DOUBT, **fields):
    """Why it goes, or stays; ``None`` when it is proved."""
    outcome = outcome_of(trophy_id, holder(plays, trophy_id, **fields), past, besides)
    return outcome and outcome.reason


def films(count: int, first: int = 1, every: timedelta = DAY, **fields) -> list:
    """Certain in every way."""
    return [a_play(PAST_START + n * every, **{"item_id": f"film-{n}", "session_key": f"play-{n}", "genres": "Drama", "length_ticks": 3600 * SECOND, **fields})
            for n in range(first, first + count)]


@pytest.mark.parametrize(("plan", "is_empty"), [
    (PlayerPlan(1, 0, 1), True),
    (PlayerPlan(1, 0, 1, kept=(Kept("movie_buff_1", KeptBecause.GIFT),), lower={"movie_buff_2": (8, 2)}), True),
    (PlayerPlan(1, 0, 1, watch=WatchPlan(1, 0, 1, kept=(), deleted=(), inserted=())), True),
    (PlayerPlan(1, 0, 1, watch=WatchPlan(1, 0, 1, kept=(), deleted=(object(),), inserted=())), False),
    (PlayerPlan(1, 0, 1, given=(Given("movie_buff_1", WON, 0, 10),)), False),
    (PlayerPlan(1, 0, 1, taken=(Taken("movie_buff_1", 0, 10, TakenBecause.FILMS, 20),)), False),
    (PlayerPlan(1, 0, 1, redated=(Redated("movie_buff_1", WON, None, 0),)), False),
    (PlayerPlan(1, 0, 1, decorations={"selected_title": None}), False),
])
def test_a_plan_is_empty_when_there_is_nothing_to_write(plan, is_empty):
    assert plan.is_empty is is_empty


def test_every_rule_has_one_line_and_every_trophy_a_rule():
    assert TAKEN_BECAUSE.keys() | NEVER_TAKEN.keys() == RULES.keys()
    assert not TAKEN_BECAUSE.keys() & NEVER_TAKEN.keys()
    assert set(TAKEN_BECAUSE.values()) == set(TakenBecause) - {TakenBecause.MORE_IS_ASKED}


@pytest.mark.parametrize("trophy_id", DIRECT)
def test_a_trophy_nothing_proves_goes_with_its_reason_or_never_does(trophy_id):
    trophy = TROPHIES[trophy_id]
    if Need.INVENTORY in RULES[trophy.rule].needs:
        fields = {"inventory": replace(player_of([]).inventory, libraries=[a_library()], has_aged=True)}
    else:
        fields = {"podiums": [((2026, 4), 11), ((2026, 5), 11)], "others": Others([OtherPlay("z", PAST_START, PAST_START + HOUR)])}
    # A film of long ago, certain in every way, that gives none of them.
    held = holder([a_play(PAST_START.replace(hour=15), genres="Drama", length_ticks=60 * SECOND, ended_at=PAST_START.replace(hour=15, minute=1))],
                  trophy_id, titles={"item-1": NOTHING["titles"]["item-1"]._replace(date_created=PAST_START - 90 * DAY)}, joined_at=NOW - 10 * DAY, libraries={"other": "other"}, **fields)
    if trophy_id in ("secret_first_play",):
        assert outcome_of(trophy_id, held) is None  # nobody who watched anything is without it
        return
    try:
        outcome = outcome_of(trophy_id, held)
    except NotTold:
        assert trophy_id == "secret_total"
        return
    if trophy.rule in NEVER_TAKEN:
        assert outcome == Kept(trophy_id, NEVER_TAKEN[trophy.rule])
    else:
        assert isinstance(outcome, Taken) and (outcome.reason, outcome.asked, outcome.xp) == (TAKEN_BECAUSE[trophy.rule], trophy.threshold, trophy.xp)
        assert outcome.found < trophy.threshold


def test_what_was_found_is_told():
    assert outcome_of("movie_buff_1", holder(films(7), "movie_buff_1")) == Taken("movie_buff_1", 7, 10, TakenBecause.FILMS, 20)
    assert outcome_of("movie_buff_1", holder(films(10), "movie_buff_1")) is None


@pytest.mark.parametrize(("days", "reason"), [(0, TakenBecause.MORE_IS_ASKED), (-1, TakenBecause.LONG_DAYS)])
def test_the_last_tier_of_marathoner_goes_when_it_asks_for_more_than_it_did(days, reason):
    """Whatever it asked for then, and asks for now: how far the player was when it was won tells."""
    last = max((one for one in TROPHIES.values() if one.rule == "marathon_hours"), key=lambda one: one.threshold)
    enough = last.threshold // 2
    long_days = [a_play(PAST_START + n * DAY, watched_by_hour={(PAST_START + n * DAY + h * HOUR).strftime("%Y-%m-%dT%H"): 3600 for h in range(9)},
                        ended_at=PAST_START + n * DAY + 9 * HOUR, length_ticks=60 * SECOND) for n in range(enough + days)]
    held = holder(long_days, last.id, won_with={last.id: enough})
    assert outcome_of(last.id, held) == Taken(last.id, enough + days, last.threshold, reason, last.xp)
    # Nothing kept how far they were: that says nothing of what was asked for.
    assert outcome_of(last.id, replace(held, won_with={last.id: 0})).reason is TakenBecause.LONG_DAYS


@pytest.mark.parametrize(("fields", "reason"), [
    ({"gifts": {"movie_buff_1"}}, KeptBecause.GIFT),
    ({"paid": False}, KeptBecause.NO_XP_ROW),
    ({"won_at": None}, KeptBecause.UNDATED),
    ({"won_at": UPDATED}, KeptBecause.WON_WITH_THESE_RULES),
    ({"past": Past()}, KeptBecause.WON_WITH_THESE_RULES),
    ({"past": replace(PAST, left=frozenset())}, KeptBecause.ALREADY_RECALCULATED),
    ({"doubts": {Need.PLAYS: WON}}, KeptBecause.PLAYS_LOST),
    ({"doubts": {Need.PLAYS: WON + DAY}}, TakenBecause.FILMS),
    ({"doubts": {Need.OTHERS: WON}}, TakenBecause.FILMS),
    ({"erased_at": WON + DAY}, KeptBecause.PLAYS_ERASED),
    ({"erased_at": WON - DAY}, TakenBecause.FILMS),
])
def test_each_condition_keeps_it_alone(fields, reason):
    past = fields.pop("past", PAST) if isinstance(fields.get("past"), Past) else PAST
    held = holder(films(3), "movie_buff_1", **fields)
    assert outcome_of("movie_buff_1", held, past).reason is reason


def test_a_play_nobody_dated_may_have_come_any_day():
    undated = a_play(None, item_id="film-90", completed_at=None, ended_at=None, length_ticks=60 * SECOND)
    assert reason_of("all_nighter_2", [*films(1), undated]) is KeptBecause.PLAYS_LOST


def _unknown(**fields) -> Title:
    return Title(**{
        "production_year": None, "original_language": None, "date_created": None, "collection_id": None, "removed": False,
        "name": "Test Movie", "asked": False, **fields,
    })


_NO_LENGTH = {"completed_at": None, "ended_at": PAST_START + HOUR, "length_ticks": None, "runtime_ticks": None}
_IMPORTED = {**_NO_LENGTH, "measured": False}
_AT_NOON = datetime(2026, 1, 10, 12, 30, tzinfo=UTC)


@pytest.mark.parametrize(("trophy_id", "plays", "fields"), [
    # Imported, or followed here, without the length of its title: it may have reached the end.
    ("movie_buff_1", [*films(9), a_play(PAST_START, item_id="x", session_key="js_1", **_IMPORTED)], {}),
    ("movie_buff_1", [*films(9), a_play(PAST_START, item_id="x", **_NO_LENGTH)], {}),
    # Still running.
    ("movie_buff_1", [*films(9), a_play(NOW - HOUR, item_id="x", completed_at=None, length_ticks=3600 * SECOND)], {}),
    ("serial_fan_1", [a_play(PAST_START, item_id=f"e{n}", item_type="Episode", series_name=f"Series {n}", **(_IMPORTED if n else {}),
                             session_key=f"js_{n}") for n in range(5)], {}),
    ("rewatch_king_1", [a_play(PAST_START + n * DAY, item_id="x", session_key=f"js_{n}", **(_IMPORTED if n else {})) for n in range(5)], {}),
    ("secret_nostalgia", [a_play(PAST_START, item_id="x"), a_play(PAST_START + 200 * DAY, item_id="x", session_key="js_1", **{
        **_IMPORTED, "ended_at": PAST_START + 201 * DAY})], {}),
    ("secret_early_bird", [a_play(PAST_START.replace(hour=5), item_id="x", session_key="js_1", **_IMPORTED)], {}),
    # An import that may have been finished that day would forbid it: it may not have been.
    ("secret_indecisive", [*(dropped(_AT_NOON + n * 3 * MINUTE, item_id=f"m{n}", length_ticks=3600 * SECOND) for n in range(10)), a_play(
        _AT_NOON - 8 * HOUR, item_id="x", session_key="js_1", **{**_IMPORTED, "ended_at": _AT_NOON - 7 * HOUR})], {}),
    # A title without a genre may bring one more.
    ("eclectic_1", [*(films(1, n, genres=f"Genre {n}")[0] for n in range(4)), *films(1, 9, genres=None)], {}),
    ("secret_butterfly", films(1, 9, genres=None), {}),
    ("master_of_genre_1", films(1, 9, genres=None), {}),
    # One nobody knows may be of any year, language, collection or age.
    ("time_traveler_1", films(3), {"titles": {f"film-{n}": _unknown(production_year=1950 + 10 * n if n < 3 else None) for n in range(1, 4)}}),
    ("secret_classic", films(1), {"titles": {"film-1": _unknown()}}),
    ("secret_triple", films(1), {"titles": {"film-1": _unknown()}}),
    ("secret_late", films(1), {"titles": {"film-1": _unknown()}}),
    # Added again after it was watched: its first date is lost.
    ("secret_late", films(1), {"titles": {"film-1": _unknown(date_created=NOW)}}),
    ("secret_pilot", films(1), {"titles": {}, "others": Others([OtherPlay("z", PAST_START, PAST_START + HOUR)])}),
    ("secret_pilot", films(1), {
        "titles": {"film-1": _unknown(date_created=PAST_START)},
        "others": Others([OtherPlay("z", PAST_START - DAY, PAST_START), OtherPlay(
            "film-1", PAST_START, PAST_START + HOUR, PAST_START + HOUR, may_have_ended=True)]),
    }),
    # The languages of a play of before were those of the file.
    ("secret_bilingual", [a_play(PAST_START + n * DAY, audio_language=language, file_name=None) for n, language in enumerate(("fre", "eng"))], {}),
    # An import does not say the picture was in 4K.
    ("secret_4k", [*films(49, resolution="4K"), a_play(PAST_START, item_id="x", session_key="js_1", resolution=None)], {}),
    # A film of an unknown kind, on the day.
    ("secret_halloween", [a_play(datetime(2025, 10, 31, 20, tzinfo=UTC), item_id="film-1", genres="Drama")], {"titles": {"film-1": _unknown()}}),
])
def test_a_doubt_keeps_it(trophy_id, plays, fields):
    assert reason_of(trophy_id, plays, **fields) is KeptBecause.MAY_HAVE_COUNTED


@pytest.mark.parametrize(("trophy_id", "plays", "fields"), [
    ("time_traveler_1", films(3), {"titles": {f"film-{n}": _unknown(production_year=2020) for n in range(1, 4)}}),
    # Two episodes of a series nobody knows are of one year.
    ("time_traveler_1", [a_play(PAST_START, item_id=f"e{n}", item_type="Episode", series_name="Test Series") for n in range(9)], {}),
    ("secret_halloween", [a_play(datetime(2025, 10, 30, 20, tzinfo=UTC), item_id="film-1", genres="Drama")], {"titles": {"film-1": _unknown()}}),
    ("secret_4k", [*films(48, resolution="4K"), a_play(PAST_START, item_id="x", session_key="js_1", resolution=None)], {}),
    ("movie_buff_1", [*films(8), a_play(PAST_START, item_id="x", session_key="js_1", **_IMPORTED)], {}),
])
def test_a_doubt_that_would_not_be_enough_keeps_nothing(trophy_id, plays, fields):
    assert isinstance(reason_of(trophy_id, plays, **fields), TakenBecause)


def test_a_title_left_out_of_the_statistics_since_still_counts():
    plays = films(12)
    left_out = frozenset(play.session_key for play in plays[:5])
    held = holder(plays[5:], "movie_buff_1")
    question = judge(TROPHIES["movie_buff_1"], held, PAST)
    assert question == InQuestion(TROPHIES["movie_buff_1"], 7, WON)
    assert settle(question, held, Careful(player_of(plays, now=NOW), Doubts(left_out=left_out))) == Kept("movie_buff_1", KeptBecause.MAY_HAVE_COUNTED)


def _days(count: int) -> list:
    return [a_play(PAST_START + n * DAY, watched_seconds=3600, watched_by_hour={(PAST_START + n * DAY).strftime("%Y-%m-%dT%H"): 3600}, length_ticks=60 * SECOND)
            for n in range(count)]


@pytest.mark.parametrize(("days", "reason"), [(60, KeptBecause.MAY_HAVE_COUNTED), (59, TakenBecause.RUN_OF_DAYS)])
def test_a_long_run_of_days_is_found_without_any_time_zone(days, reason):
    """The rule itself only reads the run in progress then."""
    assert reason_of("regular_4", _days(days)) is reason


def test_the_longest_run_is_what_the_screen_tells_of():
    """Five days in a row, long ago: none in progress."""
    gone = outcome_of("regular_2", holder(_days(5), "regular_2"))
    assert gone == Taken("regular_2", 5, 7, TakenBecause.RUN_OF_DAYS, TROPHIES["regular_2"].xp, today=0)
    assert gone.progress == 0
    films_seen = outcome_of("movie_buff_1", holder(films(3), "movie_buff_1"))
    assert (films_seen.found, films_seen.progress) == (3, 3)


@pytest.mark.parametrize(("won_at", "reason"), [
    (datetime(2025, 12, 25, 16, tzinfo=UTC), TakenBecause.CONDITION_NOT_MET), (datetime(2025, 12, 24, 23, 30, tzinfo=UTC), TakenBecause.CONDITION_NOT_MET),
    (datetime(2025, 12, 24, 16, tzinfo=UTC), TakenBecause.NOT_ON_CHRISTMAS_DAY),
])
def test_a_film_of_christmas_begun_on_the_day_is_not_told_of_another(won_at, reason):
    """It was the day, on the clock of the instance: it had to be watched to the end."""
    begun = dropped(won_at - 20 * MINUTE, item_id="film-1", item_name="A Test Christmas", length_ticks=3600 * SECOND)
    assert reason_of("secret_christmas", [begun], won_at=won_at, zone=ZoneInfo("Europe/Paris")) is reason


def test_a_run_of_days_watched_past_midnight_stays():
    """One evening in two, an hour before midnight and one after: a day each."""
    evenings = [(PAST_START + 2 * n * DAY).replace(hour=23) for n in range(4)]
    plays = [a_play(at, watched_by_hour={(at + h * HOUR).strftime("%Y-%m-%dT%H"): 3600 for h in range(2)}, length_ticks=60 * SECOND) for at in evenings]
    assert reason_of("regular_2", plays) is KeptBecause.MAY_HAVE_COUNTED
    assert reason_of("regular_2", plays[:3]) is TakenBecause.RUN_OF_DAYS


def test_a_run_counted_on_the_days_a_play_started_stays():
    """A minute each evening: the days watched ask for five."""
    assert reason_of("regular_2", films(7)) is KeptBecause.MAY_HAVE_COUNTED


def test_what_a_ranking_gave_is_never_taken_back():
    """The King went to the most hours, that nothing adds up any more; a rival private for a while moves Competitor."""
    second = [((2025, month), 2) for month in range(1, 13)]
    assert reason_of("secret_king", podiums=second) is KeptBecause.WON_OTHERWISE
    for trophy_id in ("competitor_4", "competitor_5", "competitor_6"):
        assert reason_of(trophy_id, podiums=second) is KeptBecause.RANKING_CHANGED_SINCE
        assert reason_of(trophy_id, podiums=[(month, 1) for month, _ in second]) is None


@pytest.mark.parametrize(("evenings", "reason"), [(1, KeptBecause.MAY_HAVE_COUNTED), (0, TakenBecause.EVENINGS)])
def test_an_evening_a_guest_may_have_come_to_counts(evenings, reason):
    counters = NOTHING["counters"] | {"events_created": (WON,) * 4}
    assert reason_of("organizer_2", counters=counters, besides=Doubts(evenings=evenings)) is reason


def test_an_evening_does_not_rest_on_what_was_watched():
    assert reason_of("organizer_1", erased_at=WON + DAY, past=replace(PAST, erased_at=WON + DAY)) is TakenBecause.EVENINGS


@pytest.mark.parametrize(("won_at", "first_pause", "reason"), [
    (WON, WON + DAY, KeptBecause.BEFORE_PAUSES_WERE_KEPT), (WON, None, KeptBecause.BEFORE_PAUSES_WERE_KEPT), (WON, WON - DAY, TakenBecause.CONDITION_NOT_MET),
])
def test_pauses_were_not_always_kept(won_at, first_pause, reason):
    breaks = [Break("film-1", WON, WON + 3 * MINUTE, 180)] * 4
    assert reason_of("secret_pipi", breaks=breaks, won_at=won_at, past=replace(PAST, first_pause=first_pause)) is reason


class TestEndurance:
    """Counted before the time watched was measured: gone, then back to whoever has earned them since. Won after, kept."""

    MEASURED = datetime(2026, 4, 1, 1, tzinfo=UTC)

    def _alone_at_night(self, **fields) -> dict:
        play = a_play(self.MEASURED, item_id="film-1", ended_at=self.MEASURED + HOUR, completed_at=self.MEASURED + HOUR, **fields)
        return {"plays": [play], "others": Others([OtherPlay("z", self.MEASURED - 9 * DAY, self.MEASURED - 8 * DAY)])}

    def test_neither_a_doubt_nor_a_missing_row_holds_one_back(self):
        for fields in ({"paid": False}, {"doubts": {Need.PLAYS: WON - DAY}}, {"erased_at": WON + DAY}):
            assert reason_of("secret_ghost", films(1), **fields) is TakenBecause.BEFORE_THE_MEASURE
        assert reason_of("secret_ghost", films(1), gifts={"secret_ghost"}) is KeptBecause.GIFT

    @pytest.mark.parametrize(("fields", "reason"), [
        ({}, KeptBecause.WON_SINCE_THE_MEASURE), ({"won_at": MEASURED}, KeptBecause.WON_SINCE_THE_MEASURE),
        ({"won_at": MEASURED - MINUTE}, TakenBecause.BEFORE_THE_MEASURE),
        ({"paid": False}, KeptBecause.WON_SINCE_THE_MEASURE), ({"won_at": None}, KeptBecause.UNDATED),
        ({"won_at": UPDATED}, KeptBecause.WON_WITH_THESE_RULES),
    ])
    @pytest.mark.parametrize("trophy_id", sorted(ENDURANCE))
    def test_one_won_since_the_measure_stays(self, trophy_id, fields, reason):
        """Nothing was lost, nothing is in doubt, and nothing proves it: its time was right, that is enough."""
        assert reason_of(trophy_id, films(1), past=replace(PAST, first_measure=self.MEASURED), **fields) is reason

    def test_one_won_since_the_measure_does_not_move(self):
        night, past = self._alone_at_night(), replace(PAST, first_measure=self.MEASURED)
        assert outcome_of("secret_ghost", holder(night["plays"], "secret_ghost", won_at=self.MEASURED + 2 * HOUR, others=night["others"]), past) is None

    def test_one_won_before_it_comes_back_on_its_true_day(self):
        night = self._alone_at_night()
        held = holder(night["plays"], "secret_ghost", won_at=self.MEASURED - 30 * DAY, others=night["others"])
        assert outcome_of("secret_ghost", held) == Redated("secret_ghost", self.MEASURED - 30 * DAY, self.MEASURED + HOUR, 0)
        # Once, whatever is imported since.
        assert outcome_of("secret_ghost", held, replace(PAST, left=frozenset(), imported_at=NOW)) is None

    def test_it_is_given_without_a_date_when_the_day_is_not_certain(self):
        night = self._alone_at_night()
        doubts = {Need.OTHERS: self.MEASURED - DAY}
        assert outcome_of("secret_ghost", holder(night["plays"], others=night["others"], doubts=doubts)) == Given("secret_ghost", None, 40, 1)


class TestDates:
    """What the check that followed the update gave bears its day, and the bonus of the moment."""

    ENOUGH = films(10)

    def test_given_on_the_day_it_was_earned_without_any_bonus(self):
        assert outcome_of("movie_buff_1", holder(self.ENOUGH)) == Given("movie_buff_1", self.ENOUGH[-1].completed_at, 20, 10)

    def test_nothing_is_paid_again_when_its_row_was_left_behind(self):
        held = replace(holder(self.ENOUGH), paid={"movie_buff_1": 20})
        assert outcome_of("movie_buff_1", held) == Given("movie_buff_1", self.ENOUGH[-1].completed_at, 0, 10)

    def test_won_since_the_update_it_goes_back_to_its_day_and_its_worth(self):
        held = replace(holder(self.ENOUGH, "movie_buff_1", won_at=UPDATED + HOUR), paid={"movie_buff_1": 40})
        assert outcome_of("movie_buff_1", held) == Redated("movie_buff_1", UPDATED + HOUR, self.ENOUGH[-1].completed_at, -20)

    def test_really_won_since_the_update_it_does_not_move(self):
        late = [*films(9), a_play(UPDATED + HOUR, item_id="film-99", session_key="late")]
        held = replace(holder(late, "movie_buff_1", won_at=UPDATED + 2 * HOUR), paid={"movie_buff_1": 40})
        assert outcome_of("movie_buff_1", held) is None

    def test_a_day_that_nothing_says_is_not_erased(self):
        assert outcome_of("photogenic_1", holder([], "photogenic_1", won_at=UPDATED + HOUR, has_picture=True)) is None

    def test_after_an_import_only_what_was_given_since_goes_back_to_its_day(self):
        """Recalculated already, or never updated at all."""
        for past in (replace(PAST, left=frozenset()), Past()):
            imported = replace(past, imported_at=UPDATED + HOUR)
            late, before = (holder(self.ENOUGH, "movie_buff_1", won_at=won_at) for won_at in (UPDATED + 2 * HOUR, UPDATED + MINUTE))
            assert outcome_of("movie_buff_1", late, imported) == Redated("movie_buff_1", UPDATED + 2 * HOUR, self.ENOUGH[-1].completed_at, 0)
            assert outcome_of("movie_buff_1", before, imported) is None
            assert outcome_of("movie_buff_1", late, past) is None

    def test_a_gift_keeps_its_day(self):
        assert outcome_of("movie_buff_1", holder(self.ENOUGH, "movie_buff_1", won_at=UPDATED + HOUR, gifts={"movie_buff_1"})) is None


def test_a_trophy_of_the_hour_won_before_the_first_time_zone_is_judged_again():
    """The clock was that of Greenwich, even with these rules."""
    past = replace(PAST, zone_saved_at=UPDATED + 3 * HOUR)
    assert reason_of("all_nighter_1", films(1), won_at=UPDATED + HOUR, past=past) is TakenBecause.NIGHTS
    assert reason_of("all_nighter_1", films(1), won_at=UPDATED + 4 * HOUR, past=past) is KeptBecause.WON_WITH_THESE_RULES
    assert reason_of("movie_buff_1", films(1), won_at=UPDATED + HOUR, past=past) is KeptBecause.WON_WITH_THESE_RULES


@pytest.mark.parametrize(("won_at", "reason"), [
    (WON - 9 * DAY, TakenBecause.NIGHTS), (WON - 8 * DAY, KeptBecause.WON_ON_ANOTHER_CLOCK), (WON - MINUTE, KeptBecause.WON_ON_ANOTHER_CLOCK),
    (WON, TakenBecause.NIGHTS),
])
def test_a_trophy_of_the_hour_won_in_a_zone_left_since_stays(won_at, reason):
    """But one of before the first zone, on the clock of nobody, and one that no clock tells."""
    past = replace(PAST, zone_saved_at=WON - 8 * DAY, zone="Asia/Tokyo", zones_left=((WON, "Europe/Paris"), (NOW, "Asia/Tokyo")))
    assert reason_of("all_nighter_1", films(1), won_at=won_at, past=past) is reason
    assert reason_of("movie_buff_1", films(1), won_at=won_at, past=past) is TakenBecause.FILMS


def test_the_days_given_are_those_of_the_player():
    """No date of the test itself leaks in."""
    assert date(2026, 6, 15) == Player(NOW, UTC).on_clock(NOW).date()
