"""The wording of a pushed message: both languages, every type, no gap.

The server writes these texts instead of the browser, so nothing in the frontend
parity check covers them. This test is what holds the pair together.
"""
from datetime import UTC, datetime, timedelta

import pytest

from constants.notifications import NOTIF_EVENT_ROOM_OPEN, NOTIF_REQUEST_AVAILABLE
from services.portal.mk_events_utils import ROOM_OPEN_BEFORE_MIN
from services.portal.push import TEST, message_for
from services.portal.push._messages import (
    FALLBACK_LANGUAGE,
    TITLE_MAX_CHARS,
    is_pushed,
    kinds,
    languages_of,
    payload_for,
    seconds_left,
)

EXPECTED_LANGUAGES = {"fr", "en"}

# A bell payload as the requests flow writes it, with what a wording needs.
BELL_PAYLOAD = {
    "tmdb_id": 12345,
    "media_type": "movie",
    "title": "Test Movie",
    "request_id": 7,
}
# The same for an event whose room has just opened.
ROOM_PAYLOAD = {
    "event_id": 3,
    "title": "Test Movie night",
    "scheduled_at": "2026-01-01T21:00:00+00:00",
}
PAYLOADS = {NOTIF_REQUEST_AVAILABLE: BELL_PAYLOAD, NOTIF_EVENT_ROOM_OPEN: ROOM_PAYLOAD}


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


def test_a_pushed_type_never_leaves_a_placeholder_in_what_it_sends():
    """Whatever a wording needs, the final message holds no ``{field}`` left."""
    for kind in kinds():
        for language in EXPECTED_LANGUAGES:
            message = (
                payload_for(kind, language, PAYLOADS[kind])
                if is_pushed(kind)
                else message_for(kind, language, url="/x")
            )
            assert message is not None, (kind, language)
            assert "{" not in message["title"] + message["body"], (kind, language)


def test_the_available_request_points_at_the_media_page_and_names_it():
    message = payload_for(NOTIF_REQUEST_AVAILABLE, "fr", BELL_PAYLOAD)
    assert message["url"] == "/portal/media/movie/12345"
    assert "Test Movie" in message["body"]


def test_the_open_room_points_at_the_room():
    message = payload_for(NOTIF_EVENT_ROOM_OPEN, "fr", ROOM_PAYLOAD)
    assert message == {
        "title": "La salle est ouverte",
        "body": "Test Movie night commence dans moins de 15 minutes.",
        "url": "/portal/rooms/3",
    }


@pytest.mark.parametrize(
    ("kind", "missing"),
    [
        (NOTIF_REQUEST_AVAILABLE, "title"),
        (NOTIF_REQUEST_AVAILABLE, "media_type"),
        (NOTIF_REQUEST_AVAILABLE, "tmdb_id"),
        (NOTIF_EVENT_ROOM_OPEN, "title"),
        (NOTIF_EVENT_ROOM_OPEN, "event_id"),
    ],
)
def test_a_payload_missing_what_the_wording_needs_sends_nothing(kind, missing):
    """Rather than a notification naming nothing and leading nowhere."""
    payload = {k: v for k, v in PAYLOADS[kind].items() if k != missing}
    assert payload_for(kind, "fr", payload) is None


@pytest.mark.parametrize("language", sorted(EXPECTED_LANGUAGES))
def test_the_open_room_says_how_early_a_room_really_opens(language):
    body = payload_for(NOTIF_EVENT_ROOM_OPEN, language, ROOM_PAYLOAD)["body"]
    assert f" {ROOM_OPEN_BEFORE_MIN} minutes" in body


@pytest.mark.parametrize("zone", [UTC, None], ids=["PostgreSQL", "SQLite"])
def test_a_reminder_lasts_until_the_start_and_no_longer(zone):
    start = (datetime.now(UTC) + timedelta(minutes=10)).replace(tzinfo=zone)
    left = seconds_left(NOTIF_EVENT_ROOM_OPEN, ROOM_PAYLOAD | {"scheduled_at": start.isoformat()})
    assert 590 <= left <= 600
    assert seconds_left(NOTIF_EVENT_ROOM_OPEN, ROOM_PAYLOAD) < 0
    assert seconds_left(NOTIF_REQUEST_AVAILABLE, BELL_PAYLOAD) is None


def test_a_very_long_title_is_cut_before_it_is_sent():
    long_title = {**BELL_PAYLOAD, "title": "A" * 400}
    message = payload_for(NOTIF_REQUEST_AVAILABLE, "en", long_title)
    assert "A" * TITLE_MAX_CHARS in message["body"]
    assert "A" * (TITLE_MAX_CHARS + 1) not in message["body"]


def test_a_type_the_bell_knows_but_no_device_does_is_not_pushed():
    assert is_pushed(NOTIF_REQUEST_AVAILABLE)
    assert not is_pushed("ticket_replied")
    # The test wording is sent by the button, never followed from the bell.
    assert not is_pushed(TEST)
