"""What the starter articles say is on the screen, in both languages, and no version of them is forgotten."""
import json
import re
from html import unescape
from pathlib import Path

import pytest

from scripts.known_help_texts import FILE, known_texts, rendered
from services.portal.help_content import HELP_SEED
from services.portal.help_known_texts import FORMER_TITLES, KNOWN_TEXTS

LOCALES = Path(__file__).resolve().parents[2] / "frontend" / "src" / "locales"
# What stands between quotes without being a label: an example, a sentence, a button without a word.
NOT_LABELS = {
    "fr": {"+", "+2 places", "Lola", "lola", "Renard-Bleu-42", "Top x%", "Parce que vous avez regardé…"},
    "en": {"+", "+2 places", "Lola", "lola", "Blue-Fox-42", "Top x%", "Because you watched…"},
}


def _labels(lang: str) -> set[str]:
    def words(node):
        for value in node.values():
            yield from words(value) if isinstance(value, dict) else [value]

    known = words(json.loads((LOCALES / f"{lang}.json").read_text(encoding="utf-8")))
    return {_plain(form) for label in known for form in label.split(" | ")}


def _plain(text: str) -> str:
    """A label without its figures nor its typography, which the articles spell in their own way."""
    text = re.sub(r"\s*\((?:\{\w+\}|\d+)\)", "", text)
    return re.sub(r"\s+", " ", text.replace("’", "'").replace("…", "...")).strip().rstrip(".").casefold()


@pytest.mark.parametrize("lang", ["fr", "en"])
@pytest.mark.parametrize("entry", HELP_SEED, ids=lambda entry: entry["slug"])
def test_every_button_named_is_on_a_screen(entry, lang):
    body = unescape(entry[lang]["body_html"])
    quoted = re.findall(r"«\s*(.+?)\s*»" if lang == "fr" else r"“(.+?)”", body)
    shown = _labels(lang)

    assert [name for name in quoted if name not in NOT_LABELS[lang] and _plain(name) not in shown] == []


def test_the_word_ticket_is_gone():
    texts = " ".join(entry[lang][part] for entry in HELP_SEED for lang in ("fr", "en") for part in ("title", "body_html"))
    assert "ticket" not in texts.casefold()


def test_no_version_of_an_article_is_forgotten():
    """Red after a text was changed: run ``python backend/scripts/known_help_texts.py``."""
    assert known_texts() == {
        slug: {lang: [*prints] for lang, prints in langs.items()} for slug, langs in KNOWN_TEXTS.items()
    }
    assert FILE.read_text(encoding="utf-8") == rendered(known_texts(), FORMER_TITLES)
    assert set(FORMER_TITLES) <= set(KNOWN_TEXTS)
