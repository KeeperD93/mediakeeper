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


def test_public_name_keeps_a_staff_pseudo():
    assert public_display_name("Bob", False, 99, "fr", role="admin", login="bob_signin") == "Bob"


@pytest.mark.parametrize("stored", ["bob_signin", " BOB_SIGNIN "])
def test_public_name_never_shows_a_staff_login(stored):
    out = public_display_name(stored, False, 99, "en", role="admin", login="bob_signin")
    assert out == generate_pseudo(99, "en")


def test_public_name_keeps_a_member_name_equal_to_its_login():
    out = public_display_name("bob_signin", False, 99, "fr", role="viewer", login="bob_signin")
    assert out == "bob_signin"


def test_public_name_falls_back_while_the_pseudo_is_unset():
    assert public_display_name("Bob", True, 99, "fr", role="admin") == generate_pseudo(99, "fr")
