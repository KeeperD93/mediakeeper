"""The text of a pushed message, in the reader's own language.

The server writes it, not the browser: a push arrives when the portal is closed,
so the service worker has no access to the portal's translations. The wordings
themselves are in :mod:`._wordings`, one entry per language for every type, and
the parity test holds the pair together.

A pushed type also says where its notification leads and, for one that expires,
which field tells when (:mod:`._destinations`). The fields it cannot go without are
the ones its wording and its destination name, so the sender itself holds no
per-type knowledge.
"""
from datetime import UTC, datetime
from string import Formatter
from typing import Final

from core.datetimes import assume_utc
from services.portal.push._destinations import DESTINATIONS, EXPIRES_AT, LASTS
from services.portal.push._wordings import (
    OTHERWISE,
    SECOND_WAY,
    TEST,
    TEXTS,
    WITHOUT_TITLE,
)

__all__ = [
    "FALLBACK_LANGUAGE",
    "TEST",
    "TITLE_MAX_CHARS",
    "is_pushed",
    "kinds",
    "languages_of",
    "message_for",
    "payload_for",
    "seconds_left",
]

# A reader whose language is neither of these gets the English wording, as the
# rest of the project does when it has nothing in their own.
FALLBACK_LANGUAGE: Final[str] = "en"

# What a title may weigh in a notification: two lines on a phone. Past it the
# device would cut mid-word, and a very long one could overflow the payload.
TITLE_MAX_CHARS: Final[int] = 120


def languages_of(kind: str) -> set[str]:
    """Which languages a pushed type is written in. Used by the parity test."""
    return set(TEXTS[kind])


def kinds() -> set[str]:
    """Every wording there is, a type worded two ways counting twice."""
    return set(TEXTS)


def is_pushed(kind: str) -> bool:
    """Whether a bell notification of this type also goes out to the devices."""
    return kind in DESTINATIONS


def _wording(kind: str, language: str) -> tuple[str, str]:
    wordings = TEXTS[kind]
    return wordings.get(language) or wordings[FALLBACK_LANGUAGE]


def message_for(kind: str, language: str, *, url: str) -> dict[str, str]:
    """The payload the service worker shows for ``kind``, in ``language``."""
    title, body = _wording(kind, language)
    return {"title": title, "body": body, "url": url}


def _fields_in(template: str) -> set[str]:
    return {name for _text, name, _spec, _conversion in Formatter().parse(template) if name}


def _shown(value: object) -> str:
    """A field as it reads: nothing for a missing one, and « 2 » for 2.0."""
    if value is None:
        return ""
    return f"{value:g}" if isinstance(value, float) else str(value).strip()


def payload_for(
    kind: str, language: str, bell_payload: dict, *, secret_title: bool = False,
) -> dict[str, str] | None:
    """The payload for a bell notification of ``kind``, or ``None`` when its own
    payload lacks what the wording and the destination need. ``secret_title`` leaves
    out the title of the film, the series or the event it is about.

    A notification whose media was purged, or written before a field existed,
    stays on the bell rather than going out pointing nowhere.
    """
    if not is_pushed(kind):
        return None
    way = kind + OTHERWISE if kind in SECOND_WAY and SECOND_WAY[kind](bell_payload) else kind
    destination = DESTINATIONS.get(way, DESTINATIONS[kind])
    title, body = _wording(way, language)
    if secret_title and way in WITHOUT_TITLE:
        neutral = WITHOUT_TITLE[way]
        body = neutral.get(language) or neutral[FALLBACK_LANGUAGE]
    needed = _fields_in(destination) | _fields_in(body)
    fields = {name: _shown(bell_payload.get(name)) for name in needed}
    if not all(fields.values()):
        return None
    if "title" in fields:
        fields["title"] = fields["title"][:TITLE_MAX_CHARS]
    return {
        "title": title, "body": body.format(**fields), "url": destination.format(**fields),
    }


def seconds_left(kind: str, bell_payload: dict) -> int | None:
    """How long this message still means something, ``None`` when it always does."""
    field = EXPIRES_AT.get(kind)
    if field is None:
        return LASTS.get(kind)
    moment = assume_utc(datetime.fromisoformat(bell_payload[field]))
    return int((moment - datetime.now(UTC)).total_seconds())
