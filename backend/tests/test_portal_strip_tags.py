"""Sanity + ReDoS guard tests for ``services.portal.strip_tags_and_trim``.

The helper is used 22 times across the portal (chat, news, lists,
tickets, events, social, profiles…) to clean user-supplied strings
before they hit the database. CodeQL flagged its internal regex
``<[^>]+>`` as polynomial-degree (CodeQL #142, py/polynomial-redos)
because unmatched ``<`` repetitions trigger O(n²) backtracking.

The fix in ``services.portal.__init__`` bounds the input before the
regex runs (defense in depth — independent of upstream Pydantic
``max_length`` guards). These tests pin the fix in place so a future
refactor cannot silently regress it.
"""
from __future__ import annotations

import time

import pytest

from services.portal import strip_tags_and_trim


def test_strips_naked_html_tags():
    assert strip_tags_and_trim("<b>hello</b>") == "hello"


def test_preserves_plain_text():
    assert strip_tags_and_trim("hello world") == "hello world"


def test_returns_empty_on_empty_input():
    assert strip_tags_and_trim("") == ""


def test_returns_empty_on_none_input():
    assert strip_tags_and_trim(None) == ""


def test_respects_max_len_on_plain_text():
    assert strip_tags_and_trim("a" * 100, max_len=10) == "a" * 10


def test_strips_then_clamps():
    # 20 ``a`` after tag strip, max_len=5 ⇒ output is 5 ``a``.
    assert strip_tags_and_trim("<i>" + "a" * 20 + "</i>", max_len=5) == "a" * 5


def test_redos_guard_under_pathological_input():
    """The rewritten regex ``</?[A-Za-z!][^<>]*>`` must process pathological ``<``
    repetitions in O(n) — the forbidden ``<`` inside the character class
    prevents the engine from backtracking across unmatched ``<`` runs.

    Pre-fix scenario (``<[^>]+>``): 100k chars of ``<`` would spin the
    engine on O(n²) ≈ 10^10 ops, blocking the worker for seconds.
    Post-fix: linear scan returns in well under 1s.
    """
    pathological = "<" * 100_000
    start = time.monotonic()
    result = strip_tags_and_trim(pathological, max_len=2000)
    elapsed = time.monotonic() - start
    assert elapsed < 1.0, f"ReDoS guard failed: {elapsed:.2f}s"
    # No closing ``>`` anywhere → regex matches nothing → output is the
    # truncated raw text.
    assert result == "<" * 2000


@pytest.mark.parametrize("text", [
    "I <3 films over 2 h, but > 3 h no",
    "a < b > c",
    "3<4 and 5>4",
    "-> <- <>",
])
def test_signs_that_open_no_tag_are_kept(text):
    assert strip_tags_and_trim(text) == text


@pytest.mark.parametrize("text", [
    "x<br>y", "x<br/>y", "x</p>y", '<a href="https://example.com/?a=1">xy</a>', "x<!-- note -->y", "<!DOCTYPE html>xy", "<B>x</B>y",
])
def test_every_kind_of_tag_goes(text):
    assert strip_tags_and_trim(text) == "xy"


@pytest.mark.parametrize("many", ["<a" * 50_000, "</" * 50_000, "<!" * 50_000, "<a" + " " * 100_000])
def test_tags_that_never_close_take_no_longer(many):
    start = time.monotonic()
    strip_tags_and_trim(many)
    assert time.monotonic() - start < 1.0
