"""The limits and the names the screens of the polls spell for themselves vs those the server holds."""
import json
import re
from pathlib import Path
from typing import get_args

import pytest

from constants import polls

_SRC = Path(__file__).resolve().parents[2] / "frontend/src"
_CONSTANTS = (_SRC / "constants/polls.ts").read_text(encoding="utf-8")
_REFUSALS = {value for name, value in vars(polls).items() if name.startswith("POLL_") and isinstance(value, str)}


def _numbers(name: str) -> list[int]:
    found = re.search(rf"\b{name}(?:: readonly number\[\])? = (?:Object\.freeze\(\[(.+?)\]\)|(\d+))", _CONSTANTS)
    assert found, f"{name} missing from the poll constants"
    return [int(number) for number in (found[1] or found[2]).split(",")]


@pytest.mark.parametrize(("name", "held"), [
    ("POLL_HOURS", list(get_args(polls.PollHours))),
    ("POLL_RESULT_DAYS", list(polls.RESULT_DAYS)),
    ("POLL_QUESTION_MAX", [polls.QUESTION_MAX_CHARS]),
    ("POLL_DESCRIPTION_MAX", [polls.DESCRIPTION_MAX_CHARS]),
    ("POLL_OPTION_MAX", [polls.OPTION_MAX_CHARS]),
    ("POLL_ANSWER_MAX", [polls.ANSWER_MAX_CHARS]),
    ("POLL_MIN_OPTIONS", [polls.MIN_OPTIONS]),
    ("POLL_MAX_OPTIONS", [polls.MAX_OPTIONS]),
    ("POLL_MAX_OPEN", [polls.MAX_OPEN_POLLS]),
    ("POLL_ANSWERS_PER_PAGE", [polls.ANSWERS_PER_PAGE]),
])
def test_the_form_offers_what_the_server_takes(name, held):
    assert _numbers(name) == held


def _values(name: str) -> set[str]:
    block = re.search(rf"\b{name} = Object\.freeze\(\{{(.+?)\}} as const\)", _CONSTANTS, re.S)
    assert block, f"{name} missing from the poll constants"
    return set(re.findall(r"'(\w+)'", block[1]))


def test_the_names_are_those_of_the_server():
    assert _values("POLL_AUDIENCE") == set(polls.POLL_AUDIENCES)
    assert _values("POLL_REFUSAL") <= _REFUSALS


@pytest.mark.parametrize("language", ["fr", "en"])
def test_every_refusal_has_its_words(language):
    texts = json.loads((_SRC / f"locales/{language}.json").read_text(encoding="utf-8"))
    assert set(texts["portal"]["polls"]["refused"]) == _REFUSALS
