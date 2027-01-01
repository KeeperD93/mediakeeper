"""The trash of the Duplicates page, as every part of the application knows it."""
from typing import Final

__all__ = [
    "STATE_HERE",
    "STATE_LEAVING",
    "STATE_MISSING",
    "STATE_RETURNING",
    "STATE_UNKNOWN",
    "TRASH_FOLDER",
]

#: In each media folder. The media server skips a name that starts with a dot.
TRASH_FOLDER: Final[str] = ".mediakeeper-trash"

# What a file of the trash is at, as the screen names it.
STATE_HERE: Final[str] = "here"
#: Its return, or its deletion, was cut short.
STATE_RETURNING: Final[str] = "returning"
STATE_LEAVING: Final[str] = "leaving"
#: Listed there, but gone by another way.
STATE_MISSING: Final[str] = "missing"
#: Nothing says where it comes from any more.
STATE_UNKNOWN: Final[str] = "unknown"
