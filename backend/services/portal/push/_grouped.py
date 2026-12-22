"""The one message several notifications of a situation leave as, their window over."""
from typing import Final

from services.portal.push._destinations import BELL_PAGE
from services.portal.push._messages import (
    FALLBACK_LANGUAGE,
    message_for,
    seconds_left,
)

# Under the title of the situation, which the first message already carried.
AND_MORE: Final[dict[str, str]] = {
    "fr": "Et {count} autres, à retrouver dans la cloche.",
    "en": "And {count} more, waiting in the bell.",
}


def worth_sending(kind: str, bell_payloads: list[dict]) -> list[dict]:
    """Of these, those that still mean something, the one that will the longest last."""

    def left(payload: dict) -> float:
        seconds = seconds_left(kind, payload)
        return float("inf") if seconds is None else seconds

    return sorted((payload for payload in bell_payloads if left(payload) > 0), key=left)


def and_more(kind: str, language: str, count: int) -> dict[str, str]:
    """How many there are, over the bell that lists them."""
    more = AND_MORE.get(language) or AND_MORE[FALLBACK_LANGUAGE]
    return message_for(kind, language, url=BELL_PAGE) | {"body": more.format(count=count)}
