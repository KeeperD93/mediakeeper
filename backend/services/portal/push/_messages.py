"""The text of a pushed message, in the reader's own language.

The server writes it, not the browser: a push arrives when the portal is closed,
so the service worker has no access to the portal's translations. Keep one entry
per language for every type, and the parity test holds the pair together.

A pushed type also says where its notification leads and, for one that expires,
which field tells when. The fields it cannot go without are the ones its wording
and its destination name, so the sender itself holds no per-type knowledge.
"""
from datetime import UTC, datetime
from string import Formatter
from typing import Final

from constants.notifications import NOTIF_EVENT_ROOM_OPEN, NOTIF_REQUEST_AVAILABLE
from core.datetimes import assume_utc

TEST: Final[str] = "test"

# A reader whose language is neither of these gets the English wording, as the
# rest of the project does when it has nothing in their own.
FALLBACK_LANGUAGE: Final[str] = "en"

# What a title may weigh in a notification: two lines on a phone. Past it the
# device would cut mid-word, and a very long one could overflow the payload.
TITLE_MAX_CHARS: Final[int] = 120

_TEXTS: Final[dict[str, dict[str, dict[str, str]]]] = {
    TEST: {
        "fr": {
            "title": "MediaKeeper",
            "body": "Les notifications fonctionnent sur cet appareil.",
        },
        "en": {
            "title": "MediaKeeper",
            "body": "Notifications are working on this device.",
        },
    },
    NOTIF_REQUEST_AVAILABLE: {
        "fr": {
            "title": "Votre demande est disponible",
            "body": "{title} est maintenant disponible.",
        },
        "en": {
            "title": "Your request is available",
            "body": "{title} is now available.",
        },
    },
    # "Less than": still true on a phone that takes the message ten minutes late.
    NOTIF_EVENT_ROOM_OPEN: {
        "fr": {
            "title": "La salle est ouverte",
            "body": "{title} commence dans moins de 15 minutes.",
        },
        "en": {
            "title": "The room is open",
            "body": "{title} starts in less than 15 minutes.",
        },
    },
}

# The bell types a push follows, each with the page it opens. The rest of the
# bell's types join them in their own lot.
_DESTINATIONS: Final[dict[str, str]] = {
    NOTIF_REQUEST_AVAILABLE: "/portal/media/{media_type}/{tmdb_id}",
    NOTIF_EVENT_ROOM_OPEN: "/portal/rooms/{event_id}",
}

# The types that mean nothing past a moment, each with the field of the bell
# payload that holds that moment.
_EXPIRES_AT: Final[dict[str, str]] = {NOTIF_EVENT_ROOM_OPEN: "scheduled_at"}


def languages_of(kind: str) -> set[str]:
    """Which languages a pushed type is written in. Used by the parity test."""
    return set(_TEXTS[kind])


def kinds() -> set[str]:
    """Every pushed type that has its own wording."""
    return set(_TEXTS)


def is_pushed(kind: str) -> bool:
    """Whether a bell notification of this type also goes out to the devices."""
    return kind in _DESTINATIONS


def _wording(kind: str, language: str) -> dict[str, str]:
    wordings = _TEXTS[kind]
    return wordings.get(language) or wordings[FALLBACK_LANGUAGE]


def message_for(kind: str, language: str, *, url: str, **fields: str) -> dict[str, str]:
    """The payload the service worker shows for ``kind``, in ``language``."""
    wording = _wording(kind, language)
    body = wording["body"].format(**fields) if fields else wording["body"]
    return {"title": wording["title"], "body": body, "url": url}


def _fields_in(template: str) -> set[str]:
    return {name for _text, name, _spec, _conversion in Formatter().parse(template) if name}


def payload_for(kind: str, language: str, bell_payload: dict) -> dict[str, str] | None:
    """The payload for a bell notification of ``kind``, or ``None`` when its own
    payload lacks what the wording and the destination need.

    A notification whose media was purged, or written before a field existed,
    stays on the bell rather than going out pointing nowhere.
    """
    destination = _DESTINATIONS.get(kind)
    if destination is None:
        return None
    needed = _fields_in(destination) | _fields_in(_wording(kind, language)["body"])
    fields = {name: str(bell_payload.get(name) or "").strip() for name in needed}
    if not all(fields.values()):
        return None
    if "title" in fields:
        fields["title"] = fields["title"][:TITLE_MAX_CHARS]
    return message_for(kind, language, url=destination.format(**fields), **fields)


def seconds_left(kind: str, bell_payload: dict) -> int | None:
    """How long this message still means something, ``None`` when it always does."""
    field = _EXPIRES_AT.get(kind)
    if field is None:
        return None
    moment = assume_utc(datetime.fromisoformat(bell_payload[field]))
    return int((moment - datetime.now(UTC)).total_seconds())
