"""The one cleaner of names of the media manager, for files and folders alike.

It used to rely on ``re.sub(r'\\s*X\\s*', ...)``, polynomial on a long run of spaces. ``str.split`` and
``str.join`` do the same in linear time: these tests pin both what it gives and how long it takes.
"""
from __future__ import annotations

import time

from services.media_manager.naming import (
    build_episode_name,
    build_movie_name,
    sanitize_filename,
)


def test_sanitize_name_basic_colon():
    assert sanitize_filename("Hello: World") == "Hello - World"


def test_sanitize_name_no_special_chars():
    assert sanitize_filename("plain title") == "plain title"


def test_sanitize_name_strips_forbidden_os_chars():
    assert sanitize_filename('a<b>c"d|e?f*g') == "abcdefg"


def test_sanitize_name_replaces_slashes_with_space():
    assert sanitize_filename("foo/bar\\baz") == "foo bar baz"


def test_sanitize_name_keeps_commas():
    assert sanitize_filename("Foo, Bar, Baz") == "Foo, Bar, Baz"


def test_sanitize_name_keeps_brackets_and_parens():
    # Used by the marks of a quality or of a year.
    assert sanitize_filename("Title (2026) [1080p]") == "Title (2026) [1080p]"


def test_sanitize_name_collapses_multi_spaces():
    assert sanitize_filename("Big   Title  with   spaces") == "Big Title with spaces"


def test_sanitize_name_multiple_colons():
    assert sanitize_filename("A : B : C") == "A - B - C"


def test_sanitize_name_strips_leading_trailing():
    assert sanitize_filename("  Leading and trailing  ") == "Leading and trailing"


def test_sanitize_name_leaves_no_space_before_the_extension():
    assert sanitize_filename("Qui est-ce ?.mkv") == "Qui est-ce.mkv"
    # Only where a sign was taken out, and before an extension.
    assert sanitize_filename("What ? Vol. 2") == "What Vol. 2"
    assert sanitize_filename("Odd .mkv") == "Odd .mkv"


def test_sanitize_name_empty_input():
    assert sanitize_filename("") == ""


def test_sanitize_name_whitespace_only():
    assert sanitize_filename("   ") == ""


def test_sanitize_name_real_world_movie_title():
    # Regression anchor — actual movie title format the admin renamer hits.
    assert sanitize_filename("Sample Saga: Part IV - A New Test") == "Sample Saga - Part IV - A New Test"


def test_sanitize_name_redos_guard_pathological_spaces():
    """Polynomial-degree regex on pathological whitespace input must
    complete in well under 1s thanks to the ``split``/``join`` rewrite.
    Empirical measurement on the old code: 6.4s on 100k spaces."""
    pathological = " " * 100_000
    start = time.monotonic()
    result = sanitize_filename(pathological)
    elapsed = time.monotonic() - start
    assert elapsed < 1.0, f"ReDoS guard failed: {elapsed:.2f}s"
    assert result == ""


# ─────────────────────────── build_* helpers (regression anchor) ──────────────────


def test_build_movie_name_with_year_quality_ext():
    # ``sanitize_filename`` is invoked at the end — make sure the public
    # contract is preserved for the most common admin call site.
    assert build_movie_name("Sample Movie", "2020", "1080p", ".mkv") == "Sample Movie (2020) [1080p].mkv"


def test_build_movie_name_with_colon_in_title():
    assert build_movie_name("Sample Saga: A New Test", "1980") == "Sample Saga - A New Test (1980)"


def test_build_episode_name_basic():
    assert build_episode_name("Sample Show", 1, 1, "Pilot", ".mkv") == "Sample Show - S01E01 - Pilot.mkv"


def test_build_episode_name_with_colon_in_episode_title():
    assert build_episode_name("Demo", 1, 1, "Foo: Bar", "") == "Demo - S01E01 - Foo - Bar"
