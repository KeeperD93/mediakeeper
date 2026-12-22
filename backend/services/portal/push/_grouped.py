"""The one message several notifications of a situation leave as, their window over."""
from dataclasses import dataclass
from typing import Final

from services.portal.push._destinations import BELL_PAGE
from services.portal.push._messages import (
    FALLBACK_LANGUAGE,
    message_for,
    payload_for,
    seconds_left,
)

# Under the title of the situation, which the first message already carried.
AND_MORE: Final[dict[str, str]] = {
    "fr": "Et {count} autres, à retrouver dans la cloche.",
    "en": "And {count} more, waiting in the bell.",
}


@dataclass(frozen=True, slots=True)
class Grouped:
    """The message, and the one of the lines behind it that means something the longest."""

    message: dict[str, str]
    lasting: dict


def as_one(kind: str, language: str, bell_payloads: list[dict]) -> Grouped | None:
    """How many of these still mean something, over the bell that lists them: one alone
    says what it is, and none says nothing."""

    def left(payload: dict) -> float:
        seconds = seconds_left(kind, payload)
        return float("inf") if seconds is None else seconds

    lines = [payload for payload in bell_payloads if left(payload) > 0]
    if not lines:
        return None
    lasting = max(lines, key=left)
    if len(lines) == 1:
        message = payload_for(kind, language, lasting)
        return Grouped(message, lasting) if message else None
    more = AND_MORE.get(language) or AND_MORE[FALLBACK_LANGUAGE]
    message = message_for(kind, language, url=BELL_PAGE)
    return Grouped(message | {"body": more.format(count=len(lines))}, lasting)
