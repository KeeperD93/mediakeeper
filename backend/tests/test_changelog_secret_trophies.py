"""A secret trophy may be named in a changelog, never explained: members read these pages."""
import json
import re
from pathlib import Path

import pytest

from services.portal.achievement_defs import SECRET_DEFS

BACKEND = Path(__file__).resolve().parents[1]
LOCALES = BACKEND.parent / "frontend" / "src" / "locales"
_ARTICLE = re.compile(r"^(?:Le |La |L'|The )")

# What a line that names a secret may say, and nothing else.
NEUTRAL = {
    "fr": ("un problème qui touchait leur obtention a été résolu", "un problème qui touchait son obtention a été résolu"),
    "en": ("a problem that affected earning them has been fixed", "a problem that affected earning it has been fixed"),
}
# Neither line tells how the trophy is earned: one says it is hidden, the other that 100 % leaves it out.
SAID_ALREADY = {
    "fr": ("- Trophée « La Totale » — caché", "- Trophées — le 100 % redevient atteignable"),
    "en": ('- "The Whole Thing" trophy — hidden', "- Trophies — 100 % is reachable again"),
}


def _names(lang: str) -> list[str]:
    texts = json.loads((LOCALES / f"{lang}.json").read_text(encoding="utf-8"))["portal"]["achievements"]
    return [_ARTICLE.sub("", texts[trophy["name_key"].rsplit(".", 1)[-1]]) for trophy in SECRET_DEFS]


def _telling(lines: list[str], lang: str) -> list[str]:
    named = re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, _names(lang))) + r")(?!\w)")
    return [
        line for line in lines
        if named.search(line)
        and not any(phrase in line for phrase in NEUTRAL[lang])
        and not line.startswith(SAID_ALREADY[lang])
    ]


@pytest.mark.parametrize(("name", "lang"), [
    ("CHANGELOG_FR.md", "fr"), ("CHANGELOG_PORTAL_FR.md", "fr"),
    ("CHANGELOG_EN.md", "en"), ("CHANGELOG_PORTAL_EN.md", "en"),
])
def test_no_changelog_line_explains_a_secret_trophy(name, lang):
    lines = (BACKEND / name).read_text(encoding="utf-8").splitlines()
    assert _telling(lines, lang) == []


@pytest.mark.parametrize(("line", "lang"), [
    ("- Trophée « Le Classique » — films d'avant 1980.", "fr"),
    ("- Portail — Globe-Trotter et Le Puriste : une lecture d'avant compte.", "fr"),
    ('- "The Classic" trophy — movies from before 1980.', "en"),
])
def test_a_line_that_explains_one_is_seen(line, lang):
    assert _telling([line], lang) == [line]
