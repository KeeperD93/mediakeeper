"""Why the Duplicates screen keeps a copy, as codes its own messages translate."""
from typing import Final

__all__ = [
    "COPY_CHANGED",
    "COPY_NOT_VERIFIED",
    "COPY_RECENT",
    "DIFFERENT_VERSION",
    "ITEM_BUSY",
    "KEPT_ELSEWHERE",
    "LANGUAGE_LOST",
    "NOT_FOUND",
    "NO_OTHER_COPY",
    "PATH_NOT_ALLOWED",
    "RULES_CHANGED",
    "SAME_FILE",
]

NO_OTHER_COPY: Final[str] = "no_other_copy"
#: The version that stays cannot be read, or its volume does not answer.
COPY_NOT_VERIFIED: Final[str] = "copy_not_verified"
#: The version that stays no longer has the size shown.
COPY_CHANGED: Final[str] = "copy_changed"
#: The version that stays was written to a moment ago: it may not be whole yet.
COPY_RECENT: Final[str] = "copy_recent"
#: Another episode or another length than the version that stays.
DIFFERENT_VERSION: Final[str] = "different_version"
#: A move, a rename or a track removal works on the copy or on a version that stays.
ITEM_BUSY: Final[str] = "item_busy"
#: The same request keeps this file for another title.
KEPT_ELSEWHERE: Final[str] = "kept_elsewhere"
#: Spoken in this copy alone, and the user was not told so.
LANGUAGE_LOST: Final[str] = "language_lost"
NOT_FOUND: Final[str] = "not_found"
PATH_NOT_ALLOWED: Final[str] = "path_not_allowed"
#: Another administrator saved other rules since the page was opened.
RULES_CHANGED: Final[str] = "rules_changed"
#: The version that stays went out of sight with the copy: one film, seen by two ways.
SAME_FILE: Final[str] = "same_file"
