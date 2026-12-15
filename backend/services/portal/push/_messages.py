"""The text of a pushed message, in the reader's own language.

The server writes it, not the browser: a push arrives when the portal is closed,
so the service worker has no access to the portal's translations. Keep one entry
per language for every type, and the parity test holds the pair together.

A pushed type also says where its notification leads and which of the bell
payload's fields its wording needs, so the sender itself holds no per-type
knowledge.
"""
from typing import Final

from constants.notifications import NOTIF_REQUEST_AVAILABLE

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
}

# The bell types a push follows, each with the page it opens. Only one type is
# wired for now, the rest of the bell's types joining it in their own lot.
_DESTINATIONS: Final[dict[str, str]] = {
    NOTIF_REQUEST_AVAILABLE: "/portal/media/{media_type}/{tmdb_id}",
}


def languages_of(kind: str) -> set[str]:
    """Which languages a pushed type is written in. Used by the parity test."""
    return set(_TEXTS[kind])


def kinds() -> set[str]:
    """Every pushed type that has its own wording."""
    return set(_TEXTS)


def is_pushed(kind: str) -> bool:
    """Whether a bell notification of this type also goes out to the devices."""
    return kind in _DESTINATIONS


def message_for(kind: str, language: str, *, url: str, **fields: str) -> dict[str, str]:
    """The payload the service worker shows for ``kind``, in ``language``."""
    wordings = _TEXTS[kind]
    wording = wordings.get(language) or wordings[FALLBACK_LANGUAGE]
    body = wording["body"].format(**fields) if fields else wording["body"]
    return {"title": wording["title"], "body": body, "url": url}


def payload_for(kind: str, language: str, bell_payload: dict) -> dict[str, str] | None:
    """The payload for a bell notification of ``kind``, or ``None`` when its own
    payload lacks what the wording and the destination need.

    A notification whose media was purged, or written before a field existed,
    stays on the bell rather than going out pointing nowhere.
    """
    destination = _DESTINATIONS.get(kind)
    if destination is None:
        return None
    title = str(bell_payload.get("title") or "").strip()
    media_type = bell_payload.get("media_type")
    tmdb_id = bell_payload.get("tmdb_id")
    if not title or not media_type or not tmdb_id:
        return None
    return message_for(
        kind,
        language,
        url=destination.format(media_type=media_type, tmdb_id=tmdb_id),
        title=title[:TITLE_MAX_CHARS],
    )
