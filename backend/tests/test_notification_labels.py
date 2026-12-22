"""The settings screen names every family and every situation the server lists.

The catalogue lives here and its words in the front: a line added on one side alone
would read as a raw key, or never be shown.
"""
import json
from pathlib import Path

import pytest

from constants.notifications import FAMILY_ORDER, SITUATIONS

LOCALES = Path(__file__).resolve().parents[2] / "frontend/src/locales"


@pytest.mark.parametrize("language", ["fr", "en"])
def test_every_line_of_the_catalogue_has_its_words(language):
    locale = json.loads((LOCALES / f"{language}.json").read_text(encoding="utf-8"))
    words = locale["portal"]["notificationChoices"]

    assert list(words["families"]) == list(FAMILY_ORDER)
    assert set(words["situations"]) == set(SITUATIONS)
    # Two lines of one name could not be told apart.
    assert len(set(words["situations"].values())) == len(SITUATIONS)
    assert all(text.strip() for text in words["situations"].values())
