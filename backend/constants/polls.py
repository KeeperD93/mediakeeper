"""Polls: who they ask, and how much they hold."""
from typing import Final

AUDIENCE_EVERYONE: Final = "everyone"
AUDIENCE_STAFF: Final = "staff"
AUDIENCE_ADMINS: Final = "admins"
AUDIENCE_MODERATORS: Final = "moderators"
POLL_AUDIENCES: Final[tuple[str, ...]] = (AUDIENCE_EVERYONE, AUDIENCE_STAFF, AUDIENCE_ADMINS, AUDIENCE_MODERATORS)

QUESTION_MAX_CHARS: Final[int] = 200
DESCRIPTION_MAX_CHARS: Final[int] = 1000
