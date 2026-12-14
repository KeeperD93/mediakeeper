"""The text of a pushed message, in the reader's own language.

The server writes it, not the browser: a push arrives when the portal is closed,
so the service worker has no access to the portal's translations. Keep one entry
per language for every type, and the parity test holds the pair together.
"""
from typing import Final

TEST: Final[str] = "test"

# A reader whose language is neither of these gets the English wording, as the
# rest of the project does when it has nothing in their own.
FALLBACK_LANGUAGE: Final[str] = "en"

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
}


def languages_of(kind: str) -> set[str]:
    """Which languages a pushed type is written in. Used by the parity test."""
    return set(_TEXTS[kind])


def kinds() -> set[str]:
    """Every pushed type that has its own wording."""
    return set(_TEXTS)


def message_for(kind: str, language: str, *, url: str) -> dict[str, str]:
    """The payload the service worker shows for ``kind``, in ``language``."""
    wordings = _TEXTS[kind]
    wording = wordings.get(language) or wordings[FALLBACK_LANGUAGE]
    return {"title": wording["title"], "body": wording["body"], "url": url}
