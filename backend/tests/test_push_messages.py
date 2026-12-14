"""The wording of a pushed message: both languages, every type, no gap.

The server writes these texts instead of the browser, so nothing in the frontend
parity check covers them. This test is what holds the pair together.
"""
import pytest

from services.portal.push import TEST, message_for
from services.portal.push._messages import FALLBACK_LANGUAGE, kinds, languages_of

EXPECTED_LANGUAGES = {"fr", "en"}


def test_every_pushed_type_is_written_in_both_languages():
    assert kinds()
    for kind in kinds():
        assert languages_of(kind) == EXPECTED_LANGUAGES, kind


@pytest.mark.parametrize("language", sorted(EXPECTED_LANGUAGES))
def test_every_wording_carries_a_title_and_a_body(language):
    for kind in kinds():
        message = message_for(kind, language, url="/portal")
        assert message["title"].strip()
        assert message["body"].strip()
        assert message["url"] == "/portal"


def test_the_two_languages_say_different_things_in_the_body():
    """A body identical across languages means one was left untranslated."""
    for kind in kinds():
        bodies = {message_for(kind, lang, url="/x")["body"] for lang in EXPECTED_LANGUAGES}
        assert len(bodies) == len(EXPECTED_LANGUAGES), kind


def test_a_reader_of_another_language_gets_the_fallback():
    assert message_for(TEST, "de", url="/x") == message_for(TEST, FALLBACK_LANGUAGE, url="/x")


def test_the_wording_never_carries_a_raw_placeholder():
    for kind in kinds():
        for language in EXPECTED_LANGUAGES:
            message = message_for(kind, language, url="/x")
            assert "{" not in message["title"] + message["body"], (kind, language)
