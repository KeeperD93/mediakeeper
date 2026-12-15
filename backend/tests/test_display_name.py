"""Anonymous display-name helper — privacy boundary for user-facing surfaces."""
import pytest

from constants.staff_badge import STAFF_BADGE_ADMIN
from services.portal._display_name import (
    public_display_name,
    resolve_display_name,
    staff_badge,
)
from services.portal._pseudo_words import generate_pseudo


def test_resolve_returns_provided_pseudo_fr():
    assert resolve_display_name("Alice", 1, "fr") == "Alice"


def test_resolve_returns_provided_pseudo_strips_whitespace():
    assert resolve_display_name("  Alice  ", 1, "fr") == "Alice"


def test_resolve_generates_fr_pseudo_when_username_missing():
    out = resolve_display_name(None, 1, "fr")
    assert out == generate_pseudo(1, "fr")
    assert " " not in out  # hyphen-joined word-word-number, never raw login


def test_resolve_generates_en_pseudo_for_en_us_locale():
    assert resolve_display_name(None, 1, "en-US") == generate_pseudo(1, "en")


def test_resolve_empty_string_treated_as_missing():
    assert resolve_display_name("", 1, "fr") == generate_pseudo(1, "fr")


def test_resolve_whitespace_only_treated_as_missing():
    assert resolve_display_name("   ", 1, "fr") == generate_pseudo(1, "fr")


def test_staff_badge_marks_admins_only():
    assert staff_badge("admin") == STAFF_BADGE_ADMIN
    for role in ("viewer", "moderator", None):
        assert staff_badge(role) is None


@pytest.mark.parametrize("stored", ["Bob", "bob_signin", " BOB_SIGNIN "])
def test_public_name_keeps_a_name_its_owner_picked(stored):
    """A picked name is shown verbatim, the sign-in name included: the profile of
    an account that never picked one carries the flag instead."""
    assert public_display_name(stored, False, 99, "fr") == stored.strip()


@pytest.mark.parametrize("stored", ["Bob", "bob_signin", None])
def test_public_name_falls_back_while_the_name_is_owed(stored):
    assert public_display_name(stored, True, 99, "fr") == generate_pseudo(99, "fr")


def test_public_name_follows_the_viewer_language_for_the_fallback_only():
    assert public_display_name("Bob", True, 99, "en") == generate_pseudo(99, "en")
    assert public_display_name("Bob", False, 99, "en") == "Bob"
