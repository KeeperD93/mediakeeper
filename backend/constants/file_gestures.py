"""The gestures of the file manager: their kinds, how they ended, and what stopped one of their lines."""
from enum import StrEnum
from typing import Final


class Kind(StrEnum):
    RENAME = "rename"
    MOVE = "move"
    # Files taken out of their folders, to the one above.
    EXTRACT = "extract"
    # For good.
    DELETE = "delete"
    # To the trash, from where it can come back.
    TRASH = "trash"
    UNDO = "undo"


class Origin(StrEnum):
    PERSON = "person"
    AUTOMATIC = "automatic"


class Status(StrEnum):
    ASKED = "asked"
    RUNNING = "running"
    DONE = "done"
    # Some of its lines could not be done.
    PARTIAL = "partial"
    STOPPED = "stopped"
    # MediaKeeper went away meanwhile: what was done was read on the disk.
    INTERRUPTED = "interrupted"


OPEN_STATUSES: Final[frozenset[Status]] = frozenset({Status.ASKED, Status.RUNNING})

# How a line ended, when it is not an error code of ``media_manager``.
DONE: Final[str] = "done"
# It bore that name there already.
SAME: Final[str] = "same"
NOT_DONE: Final[str] = "not_done"
# After a brutal stop: at both places, or at neither as far as the disks tell.
TWICE: Final[str] = "done_twice"
# The file has its new place, whether or not the former one could be freed.
ARRIVED: Final[frozenset[str]] = frozenset({DONE, TWICE, "source_kept", "source_changed"})
NOT_KNOWN: Final[str] = "not_known"
# A folder that was being deleted: it is there, and may hold less than it did.
HALF_DELETED: Final[str] = "half_deleted"

FILE_REPLACED: Final[str] = "file_replaced"
DESTINATION_EXISTS: Final[str] = "destination_exists"
SOURCE_NOT_FOUND: Final[str] = "source_not_found"
PATH_NOT_ALLOWED: Final[str] = "path_not_allowed"
NOT_A_FOLDER: Final[str] = "destination_not_a_directory"
TARGET_CHANGED: Final[str] = "target_changed"
ITEM_BUSY: Final[str] = "item_busy"
MOVE_FAILED: Final[str] = "move_failed"
DELETE_FAILED: Final[str] = "delete_failed"
CONTENTS_CHANGED: Final[str] = "contents_changed"
INTO_ITSELF: Final[str] = "folder_into_itself"
NAME_TOO_LONG: Final[str] = "name_too_long"
# A folder that was to go once empty, and holds what could not leave it.
NOT_EMPTIED: Final[str] = "folder_not_emptied"
# The two names are those of one file.
SAME_FILE: Final[str] = "same_file"
# The line that was to free its place was not done.
PLACE_NOT_FREED: Final[str] = "place_not_freed"
VOLUME_AWAY: Final[str] = "volume_away"
# The same of the place a file goes to for the first time.
PLACE_AWAY: Final[str] = "place_away"
# What is to come back is no longer there: put back, or deleted for good since.
NOT_IN_TRASH: Final[str] = "not_in_trash"
# The same of the one a file had taken the place of: that file, itself, is back.
OLD_NOT_BACK: Final[str] = "old_not_back"
# The file to take back was no longer there, and the one it had taken the place of is back all the same.
OLD_BACK_ALONE: Final[str] = "old_back_alone"
# What counts as done: of these last two, the file itself went where it was asked to, or nothing was left of it.
COUNTED: Final[frozenset[str]] = frozenset({DONE, SAME, OLD_BACK_ALONE, OLD_NOT_BACK})
# The new file never came, and the one it was to replace could not be given its place back: to be undone as well.
LEFT_IN_TRASH: Final[str] = "left_in_trash"
# What an undo has something to put back of.
TO_TAKE_BACK: Final[frozenset[str]] = frozenset({DONE, LEFT_IN_TRASH})

LINES_MAX: Final[int] = 2_000
# What is kept: the last gestures always whole, the others as long as there is room.
KEPT_LINES: Final[int] = 20_000
KEPT_GESTURES: Final[int] = 20
