"""The reactions, the refusals and the gap between two openings: as the screens spell them vs the server."""
import json
import re
from pathlib import Path

import pytest

from constants import news_activity

_SRC = Path(__file__).resolve().parents[2] / "frontend/src"
_CONSTANTS = (_SRC / "constants/newsActivity.ts").read_text(encoding="utf-8")
_REFUSALS = {value for name, value in vars(news_activity).items() if name.startswith("NEWS_") and isinstance(value, str)}


def _block(name: str) -> str:
    found = re.search(rf"\b{name} = Object\.freeze\(\{{(.+?)\}} as const\)", _CONSTANTS, re.S)
    assert found, f"{name} missing from the constants of the news"
    return found[1]


def test_the_screens_draw_the_smileys_the_server_takes():
    assert re.findall(r"(\w+): '", _block("NEWS_REACTION_SMILEY")) == list(news_activity.NEWS_REACTIONS)


def test_an_opening_the_server_would_not_count_is_not_sent():
    found = re.search(r"\bNEWS_OPENING_GAP_MS = ([\d_]+)", _CONSTANTS)
    assert found and int(found[1]) == news_activity.NEWS_OPENING_GAP_SECONDS * 1000


@pytest.mark.parametrize("language", ["fr", "en"])
def test_every_smiley_and_every_refusal_has_its_words(language):
    assert set(re.findall(r"'(\w+)'", _block("NEWS_REFUSAL"))) == _REFUSALS
    words = json.loads((_SRC / f"locales/{language}.json").read_text(encoding="utf-8"))["portal"]["news"]["reactions"]
    assert set(words["names"]) == set(news_activity.NEWS_REACTIONS)
    assert set(words["refused"]) == _REFUSALS
