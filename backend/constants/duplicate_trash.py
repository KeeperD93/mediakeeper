"""The trash of the Duplicates page and of the media manager, as every part of the application knows it."""
from typing import Final

__all__ = [
    "DELETED",
    "RESTORED",
    "STATE_HERE",
    "STATE_LEAVING",
    "STATE_MISSING",
    "STATE_RETURNING",
    "STATE_UNKNOWN",
    "TASK_HELD",
    "TASK_KEY",
    "TASK_OFF",
    "TASK_SLOW",
    "TRASHED",
    "TRASH_DAYS_DEFAULT",
    "TRASH_DAYS_MAX",
    "TRASH_DAYS_SETTING",
    "TRASH_FOLDER",
    "TRASH_ON_SETTING",
]

#: In each media folder. The media server skips a name that starts with a dot.
TRASH_FOLDER: Final[str] = ".mediakeeper-trash"

TRASH_ON_SETTING: Final[str] = "duplicates.trash_on"
TRASH_DAYS_SETTING: Final[str] = "duplicates.trash_days"
TRASH_DAYS_DEFAULT: Final[int] = 30
TRASH_DAYS_MAX: Final[int] = 365

# What the history says became of a file. Only the last one gave its place back.
TRASHED: Final[str] = "trashed"
RESTORED: Final[str] = "restored"
DELETED: Final[str] = "deleted"

#: The daily task, and what keeps it from counting the days one by one.
TASK_KEY: Final[str] = "duplicates_trash"
TASK_OFF: Final[str] = "off"
TASK_HELD: Final[str] = "held"
TASK_SLOW: Final[str] = "slow"

# What a file of the trash is at, as the screen names it.
STATE_HERE: Final[str] = "here"
#: Its return, or its deletion, was cut short.
STATE_RETURNING: Final[str] = "returning"
STATE_LEAVING: Final[str] = "leaving"
#: Listed there, but gone by another way.
STATE_MISSING: Final[str] = "missing"
#: Nothing says where it comes from any more.
STATE_UNKNOWN: Final[str] = "unknown"
