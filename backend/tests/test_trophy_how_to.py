"""« How to earn it » in the catalogue of the administrator: one text per rule, in both languages, with the
numbers of the rule and none written by hand."""
import json
import re

import pytest

from services.portal import achievements_validation as av
from services.portal.achievement_defs import ACHIEVEMENT_DEFS
from services.portal.trophy_how_to import FINISHED_MEANS, VALUES, how_to
from services.portal.trophy_rules import RULES, rule_key

_PLACEHOLDER = re.compile(r"\{(\w+)\}")
# Names, and the way an hour is written: not numbers a rule could change.
_NO_NUMBER = re.compile(r"\b4K\b|vendredi 13\b|Friday the 13th\b|(?<=\}):00\b")
_THRESHOLD = "threshold"


@pytest.fixture(params=["fr", "en"])
def page(request) -> dict:
    path = av._LOCALE_FR if request.param == "fr" else av._LOCALE_EN
    return json.loads(path.read_text(encoding="utf-8"))["portal"]["admin"]["debug"]


@pytest.fixture
def texts(page) -> dict[str, str]:
    return page["howTo"]


def _thresholds(rule: str) -> set[int]:
    return {d["threshold"] for d in ACHIEVEMENT_DEFS if rule_key(d["id"], d["condition_type"]) == rule}


def test_every_rule_has_its_text_and_every_text_its_rule(texts):
    assert RULES.keys() - texts.keys() == set(), "rules without a text"
    assert texts.keys() - RULES.keys() == set(), "texts of no rule"


def test_a_text_puts_in_every_number_of_its_rule_and_no_other(texts):
    asked = {rule: set(_PLACEHOLDER.findall(text)) - {_THRESHOLD} for rule, text in texts.items()}
    assert asked == {rule: set(VALUES.get(rule, {})) for rule in RULES}


def test_a_text_tells_the_threshold_wherever_it_is_more_than_one(texts):
    masters = {rule for rule in RULES if rule.startswith("meta_master_")}  # theirs is worked out later
    for rule, text in texts.items():
        several = text.split(" | ")[-1]
        if rule in masters or _thresholds(rule) != {1}:
            assert _THRESHOLD in _PLACEHOLDER.findall(several), rule
        else:
            assert _THRESHOLD not in _PLACEHOLDER.findall(text), rule


def test_the_first_tier_that_takes_one_has_a_text_of_its_own(texts):
    """« Finish 1 different movies » would read badly, and « 1 months in a row » mean nothing."""
    for rule, text in texts.items():
        forms = text.split(" | ")
        assert len(forms) <= 2, rule
        if 1 in (thresholds := _thresholds(rule)) and thresholds != {1}:
            assert len(forms) == 2, rule
            assert _THRESHOLD not in _PLACEHOLDER.findall(forms[0]), rule


def test_what_finished_means_is_told_in_the_numbers_of_the_collector(page):
    text = page["howToFinished"]
    assert set(_PLACEHOLDER.findall(text)) == set(FINISHED_MEANS)
    assert not re.search(r"\d", text)


def test_no_number_is_written_by_hand(texts):
    for rule, text in texts.items():
        assert not re.search(r"\d", _NO_NUMBER.sub("", text)), f"{rule}: {text}"


def test_the_values_are_those_of_the_rules():
    assert VALUES.keys() <= RULES.keys()
    assert VALUES["secret_halloween"] == {"day": "10-31"}
    assert VALUES["secret_christmas"] == {"day": "12-25"}
    assert VALUES["secret_countdown"] == {"from": "23:59", "to": "00:01"}
    assert VALUES["secret_pipi"] == {"from": 2, "to": 5}
    assert VALUES["secret_allnight"] == {"minutes": 5, "from": 22, "to": 6, "breaks": 40}
    assert VALUES["season_binge"] == {"episodes": 3, "days": 14, "hours": 24}
    assert VALUES["leaderboard_top10"] == {"players": 2, "position": 10}


def test_a_trophy_is_told_by_the_rule_that_judges_it():
    by_id = {d["id"]: d for d in ACHIEVEMENT_DEFS}
    assert how_to(by_id["secret_night_owl"]) == how_to(by_id["all_nighter_1"]) == {
        "rule": "night_watch", "values": {"to": 5},
    }
    assert how_to(by_id["meta_master_watching"]) == {"rule": "meta_master_watching", "values": {}}
    assert how_to({"id": "test_trophy", "condition_type": "test_condition_without_a_rule"}) == {"rule": None, "values": {}}
