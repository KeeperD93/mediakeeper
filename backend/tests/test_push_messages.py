"""The wording of a pushed message: both languages, every type, no gap.

The server writes these texts instead of the browser, so nothing in the frontend
parity check covers them. This test is what holds the pair together.
"""
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs

import pytest

from constants import notifications as kinds_of
from constants.notifications import (
    NOTIF_ACCESS_ENDING,
    NOTIF_ACCOUNT_EXPIRED,
    NOTIF_DUPLICATE_FOUND,
    NOTIF_EVENT_INVITATION,
    NOTIF_EVENT_ROOM_OPEN,
    NOTIF_FAVORITE_GENRE_ADDED,
    NOTIF_HEALTH_PROBLEM,
    NOTIF_LIST_COPIED,
    NOTIF_LIST_ITEM_AVAILABLE,
    NOTIF_NEW_DEVICE,
    NOTIF_REPORT_HANDLED,
    NOTIF_REQUEST_AVAILABLE,
    NOTIF_STREAK_AT_RISK,
    NOTIF_XP_BOOST_STARTED,
    SITUATIONS,
)
from services.portal.mk_events_utils import ROOM_OPEN_BEFORE_MIN
from services.portal.push import TEST, message_for
from services.portal.push._destinations import DESTINATIONS, EXPIRES_AT
from services.portal.push._messages import (
    FALLBACK_LANGUAGE,
    TITLE_MAX_CHARS,
    is_pushed,
    kinds,
    languages_of,
    payload_for,
    seconds_left,
)
from services.portal.push._wordings import OTHERWISE, TEXTS, WITHOUT_TITLE

EXPECTED_LANGUAGES = {"fr", "en"}
FRONT = Path(__file__).resolve().parents[2] / "frontend/src"

# A bell payload as the requests flow writes it, with what a wording needs.
BELL_PAYLOAD = {
    "tmdb_id": 12345,
    "media_type": "movie",
    "title": "Test Movie",
    "request_id": 7,
}
SHOW_PAYLOAD = BELL_PAYLOAD | {"media_type": "tv"}
# The same for an event whose room has just opened.
ROOM_PAYLOAD = {
    "event_id": 3,
    "title": "Test Movie night",
    "scheduled_at": "2026-01-01T21:00:00+00:00",
}
INVITATION = ROOM_PAYLOAD | {"kind": "private", "from": "Bob"}
TICKET = {"ticket_id": 9, "title": "Test Movie", "tmdb_id": 12345, "media_type": "movie"}
ENDING = {"ends_at": "2026-01-31T12:00:00+00:00"}
# Every pushed type, with its bell payload as whoever writes it hands it over;
# under its second name, a payload that calls for the second wording.
PAYLOADS = {
    kinds_of.NOTIF_REQUEST_APPROVED: BELL_PAYLOAD,
    NOTIF_REQUEST_AVAILABLE: BELL_PAYLOAD,
    kinds_of.NOTIF_REQUEST_REJECTED: BELL_PAYLOAD | {"reason": "Test reason"},
    kinds_of.NOTIF_TICKET_CREATED: TICKET | {"issue_type": "audio", "requester_id": 3},
    kinds_of.NOTIF_TICKET_ANSWERED: TICKET,
    kinds_of.NOTIF_TICKET_REPLIED: TICKET,
    kinds_of.NOTIF_TICKET_RESOLVED: TICKET | {"status": "resolved"},
    NOTIF_EVENT_INVITATION: INVITATION,
    kinds_of.NOTIF_EVENT_ACCEPTED: {"event_id": 3, "title": "Test Movie night", "from": "Bob"},
    kinds_of.NOTIF_EVENT_DECLINED: {"event_id": 3, "title": "Test Movie night", "from": "Bob"},
    kinds_of.NOTIF_EVENT_MODIFIED: ROOM_PAYLOAD,
    kinds_of.NOTIF_EVENT_CANCELLED: {"event_id": 3, "title": "Test Movie night"},
    kinds_of.NOTIF_EVENT_REMOVED: {"event_id": 3, "title": "Test Movie night"},
    NOTIF_EVENT_ROOM_OPEN: ROOM_PAYLOAD,
    kinds_of.NOTIF_LIST_CONTRIBUTOR_ADDED: {"list_id": 5, "by_user_id": 3},
    kinds_of.NOTIF_LIST_TITLE_ADDED: {"list_id": 5, "title": "Test Movie list", "first": 8, "count": 1},
    kinds_of.NOTIF_LIST_TITLE_ADDED + OTHERWISE: {"list_id": 5, "title": "Test Movie list", "first": 8, "count": 4},
    kinds_of.NOTIF_REQUEST_SEASON_AVAILABLE: BELL_PAYLOAD | {"media_type": "tv", "season": 2},
    NOTIF_LIST_ITEM_AVAILABLE: BELL_PAYLOAD,
    NOTIF_LIST_ITEM_AVAILABLE + OTHERWISE: {"count": 4},
    NOTIF_FAVORITE_GENRE_ADDED: {"count": 1},
    NOTIF_FAVORITE_GENRE_ADDED + OTHERWISE: {"count": 4},
    kinds_of.NOTIF_FOLLOWED_SERIES: SHOW_PAYLOAD | {"count": 1},
    kinds_of.NOTIF_FOLLOWED_SERIES + OTHERWISE: SHOW_PAYLOAD | {"count": 4},
    kinds_of.NOTIF_AWAITED_FILM: BELL_PAYLOAD,
    kinds_of.NOTIF_AWAITED_FILM + OTHERWISE: BELL_PAYLOAD | {"in_library": True},
    kinds_of.NOTIF_ACHIEVEMENT_UNLOCKED: {"name_key": "portal.achievements.requester"},
    kinds_of.NOTIF_LEVEL_UP: {"level": 12},
    NOTIF_XP_BOOST_STARTED: {"name": "Test Boost", "multiplier": 2.0, **ENDING},
    kinds_of.NOTIF_LEADERBOARD_TOP3: {"rank": 2},
    kinds_of.NOTIF_LEADERBOARD_MONTH: {"rank": 7, "xp": 1240},
    kinds_of.NOTIF_YEAR_IN_REVIEW: {"year": 2026},
    NOTIF_STREAK_AT_RISK: {"days": 12, "until": "2026-01-02T00:00:00+01:00"},
    NOTIF_NEW_DEVICE: {"device": "Firefox · Linux"},
    kinds_of.NOTIF_SIGN_IN_REFUSED: {},
    kinds_of.NOTIF_PASSWORD_CHANGED: {},
    kinds_of.NOTIF_DISPLAY_NAME_RESET: {},
    NOTIF_ACCESS_ENDING: {"days_left": 7, "milestone": 7, **ENDING},
    NOTIF_ACCESS_ENDING + OTHERWISE: {"days_left": 0, "milestone": 1, **ENDING},
    kinds_of.NOTIF_MAINTENANCE_STARTED: {},
    kinds_of.NOTIF_NEWS_PUBLISHED: {"news_id": 4, "title": "Test news"},
    kinds_of.NOTIF_NEWS_PUBLISHED + OTHERWISE: {"count": 4},
    kinds_of.NOTIF_PORTAL_VERSION: {"version": "1.2.3"},
    kinds_of.NOTIF_POLL_OPENED: {"poll_id": 7, "title": "Which movie?", **ENDING},
    kinds_of.NOTIF_POLL_REMINDER: {"poll_id": 7, "title": "Which movie?", **ENDING},
    kinds_of.NOTIF_POLL_RESULT: {"poll_id": 7, "title": "Which movie?"},
    kinds_of.NOTIF_ADMIN_MESSAGE: {"title": "Test subject", "body": "Test text"},
    kinds_of.NOTIF_CHAT_MENTION: {"from": "Alice"},
    kinds_of.NOTIF_CHAT_MESSAGE_REPORTED: {"reporter_name": "Alice", "excerpt": "Test words"},
    NOTIF_REPORT_HANDLED: {"title": "Test report"},
    kinds_of.NOTIF_NEW_REQUEST: BELL_PAYLOAD,
    NOTIF_HEALTH_PROBLEM: {"count": 1, "title": "Test Show"},
    NOTIF_HEALTH_PROBLEM + OTHERWISE: {"count": 4, "title": ""},
}


def _sent(way: str, language: str) -> dict[str, str]:
    message = payload_for(way.removesuffix(OTHERWISE), language, PAYLOADS[way])
    assert message is not None, way
    return message


@pytest.mark.parametrize("kind", ["poll_opened", "poll_reminder", "poll_result"])
def test_what_is_said_of_a_poll_opens_the_window_on_it(kind):
    assert _sent(kind, "en")["url"] == "/portal?open=digest&digest=7"


def test_every_wording_is_covered_here_and_belongs_to_a_situation():
    assert kinds() - {TEST} == set(PAYLOADS)
    # No choice about an event being edited, nor a person put on a list: no screen does either yet.
    no_line = {kinds_of.NOTIF_EVENT_MODIFIED, kinds_of.NOTIF_LIST_CONTRIBUTOR_ADDED}
    assert {way.removesuffix(OTHERWISE) for way in PAYLOADS} - set(SITUATIONS) == no_line
    assert set(DESTINATIONS) <= set(PAYLOADS)
    assert set(EXPIRES_AT) <= set(PAYLOADS)


def test_every_pushed_type_is_written_in_both_languages():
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


@pytest.mark.parametrize("way", sorted(PAYLOADS))
def test_what_the_bell_holds_is_enough_to_write_the_message(way):
    for language in EXPECTED_LANGUAGES:
        message = _sent(way, language)
        # Its own wording, not the other way of saying it.
        assert message["title"] == message_for(way, language, url="/x")["title"]
        assert "{" not in message["title"] + message["body"] + message["url"]


@pytest.mark.parametrize(
    ("way", "body"),
    [
        (NOTIF_LIST_ITEM_AVAILABLE, "Test Movie est dans la bibliothèque."),
        (NOTIF_LIST_ITEM_AVAILABLE + OTHERWISE, "4 titres sont dans la bibliothèque."),
        (kinds_of.NOTIF_FOLLOWED_SERIES, "Test Movie : un nouvel épisode est dans la bibliothèque."),
        (kinds_of.NOTIF_FOLLOWED_SERIES + OTHERWISE, "Test Movie : 4 nouveaux épisodes sont dans la bibliothèque."),
        (kinds_of.NOTIF_AWAITED_FILM, "Test Movie est sorti."),
        (kinds_of.NOTIF_AWAITED_FILM + OTHERWISE, "Test Movie est dans la bibliothèque."),
        (NOTIF_XP_BOOST_STARTED, "Test Boost : votre XP est multipliée par 2."),
        (NOTIF_ACCESS_ENDING, "Il vous reste 7 jours d'accès au portail."),
        (NOTIF_ACCESS_ENDING + OTHERWISE, "Il prend fin dans moins de deux jours."),
        (NOTIF_HEALTH_PROBLEM, "Un fichier de la bibliothèque a un nouveau problème."),
    ],
)
def test_the_figures_pick_the_wording_and_read_as_figures(way, body):
    assert _sent(way, "fr")["body"] == body


@pytest.mark.parametrize("language", sorted(EXPECTED_LANGUAGES))
def test_a_locked_screen_shows_neither_the_device_nor_what_is_behind_a_report(language):
    assert "Firefox" not in str(_sent(NOTIF_NEW_DEVICE, language))
    # What a member asks for is theirs, not for whoever sees an administrator's phone.
    assert "Test Movie" not in str(_sent(kinds_of.NOTIF_NEW_REQUEST, language))
    assert "Test report" not in str(_sent(NOTIF_REPORT_HANDLED, language))
    assert "Test Movie" not in str(_sent(kinds_of.NOTIF_TICKET_CREATED, language))
    assert "Test Movie" not in str(_sent(kinds_of.NOTIF_TICKET_ANSWERED, language))
    reported = str(_sent(kinds_of.NOTIF_CHAT_MESSAGE_REPORTED, language))
    assert "Test words" not in reported and "Alice" not in reported
    assert "Test reason" not in str(_sent(kinds_of.NOTIF_REQUEST_REJECTED, language))
    assert "Test text" not in str(_sent(kinds_of.NOTIF_ADMIN_MESSAGE, language))
    assert "Test Show" not in str(_sent(NOTIF_HEALTH_PROBLEM, language))


def test_every_title_but_the_administration_s_own_can_be_left_out():
    from_the_administration = {
        kinds_of.NOTIF_NEWS_PUBLISHED, kinds_of.NOTIF_ADMIN_MESSAGE, kinds_of.NOTIF_POLL_OPENED,
        kinds_of.NOTIF_POLL_REMINDER, kinds_of.NOTIF_POLL_RESULT,
    }
    naming = {way for way, words in TEXTS.items() if "{title}" in words["fr"][1]}

    assert set(WITHOUT_TITLE) == naming - from_the_administration
    for words in WITHOUT_TITLE.values():
        assert set(words) == EXPECTED_LANGUAGES
        assert words["fr"] != words["en"]


@pytest.mark.parametrize("language", sorted(EXPECTED_LANGUAGES))
@pytest.mark.parametrize("kind", sorted(WITHOUT_TITLE))
def test_a_secret_title_is_left_out_and_the_rest_stays(kind, language):
    said = _sent(kind, language)
    unsaid = payload_for(kind.removesuffix(OTHERWISE), language, PAYLOADS[kind], secret_title=True)

    assert "Test Movie" in said["body"]
    assert "Test Movie" not in str(unsaid) and "{" not in unsaid["body"]
    assert (unsaid["title"], unsaid["url"]) == (said["title"], said["url"])


def test_a_secret_title_still_says_who_invites():
    message = payload_for(NOTIF_EVENT_INVITATION, "fr", INVITATION, secret_title=True)
    assert message["body"] == "Bob vous invite."


def test_every_message_opens_a_page_the_front_has():
    """An address the router does not know would open on the « not found » page."""
    routes = [
        prefix + path
        for prefix, name in (("/portal/", "portal"), ("/", "admin"))
        for path in re.findall(
            r"^    path: '([^']*)'",
            (FRONT / f"router/routes/{name}.js").read_text(encoding="utf-8"),
            re.M,
        )
    ]
    pages = [re.compile(re.sub(r":[^/]+", "[^/]+", route.rstrip("/"))) for route in routes]
    overlays = re.search(
        r"PORTAL_OVERLAY = Object\.freeze\(\{(.+?)\}",
        (FRONT / "constants/portal.ts").read_text(encoding="utf-8"),
        re.S,
    ).group(1)

    for way in PAYLOADS:
        address = _sent(way, "fr")["url"]
        path, _, query = address.partition("#")[0].partition("?")
        assert any(page.fullmatch(path) for page in pages), address
        asked = parse_qs(query)
        if "open" in asked:
            assert f"'{asked['open'][0]}'" in overlays, address
        elif asked:
            # The one page that reads its address for something else than a window to open.
            assert (path, [*asked]) == ("/portal/wrapped", ["year"])
            assert "route.query.year" in (FRONT / "views/portal/PortalWrapped.vue").read_text(encoding="utf-8")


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


def test_an_invitation_opens_its_event_over_the_portal():
    message = payload_for(NOTIF_EVENT_INVITATION, "fr", INVITATION)
    assert message == {
        "title": "Invitation à une soirée ciné",
        "body": "Bob vous invite : Test Movie night",
        # The window finds which event under its own name.
        "url": "/portal?open=event&event=3",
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
    assert seconds_left(NOTIF_REQUEST_AVAILABLE, BELL_PAYLOAD) is None


@pytest.mark.parametrize("kind", sorted(EXPIRES_AT))
def test_what_expires_carries_the_moment_it_does(kind):
    assert seconds_left(kind, PAYLOADS[kind]) < 0


def test_a_maintenance_is_not_told_the_next_morning():
    assert seconds_left(kinds_of.NOTIF_MAINTENANCE_STARTED, {}) == 2 * 3600


def test_a_very_long_title_is_cut_before_it_is_sent():
    long_title = {**BELL_PAYLOAD, "title": "A" * 400}
    message = payload_for(NOTIF_REQUEST_AVAILABLE, "en", long_title)
    assert "A" * TITLE_MAX_CHARS in message["body"]
    assert "A" * (TITLE_MAX_CHARS + 1) not in message["body"]


def test_everything_goes_to_the_phones_but_what_can_wait_for_the_bell():
    assert {kind for kind in SITUATIONS if not is_pushed(kind)} == {
        NOTIF_LIST_COPIED, NOTIF_DUPLICATE_FOUND, NOTIF_ACCOUNT_EXPIRED,
    }
    # The test wording is sent by the button, never followed from the bell.
    assert not is_pushed(TEST)
