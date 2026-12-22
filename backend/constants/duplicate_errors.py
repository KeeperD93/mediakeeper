"""Why the Duplicates screen keeps a copy, as codes its own messages translate."""
from typing import Final

__all__ = [
    "COPY_NOT_VERIFIED",
    "DIFFERENT_VERSION",
    "KEPT_ELSEWHERE",
    "NOT_FOUND",
    "NO_OTHER_COPY",
    "PATH_NOT_ALLOWED",
]

NO_OTHER_COPY: Final[str] = "no_other_copy"
#: The version that stays cannot be read.
COPY_NOT_VERIFIED: Final[str] = "copy_not_verified"
#: Another episode or another length than the version that stays.
DIFFERENT_VERSION: Final[str] = "different_version"
#: The same request keeps this file for another title.
KEPT_ELSEWHERE: Final[str] = "kept_elsewhere"
NOT_FOUND: Final[str] = "not_found"
PATH_NOT_ALLOWED: Final[str] = "path_not_allowed"
