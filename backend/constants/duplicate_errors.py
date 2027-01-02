"""Why the Duplicates screen keeps a copy, as codes its own messages translate."""
from typing import Final

__all__ = [
    "ALREADY_DONE",
    "COPY_CHANGED",
    "COPY_NOT_VERIFIED",
    "COPY_RECENT",
    "DELETE_FAILED",
    "DIFFERENT_VERSION",
    "FOLDER_CLOSED",
    "ITEM_BUSY",
    "KEPT_ELSEWHERE",
    "LANGUAGE_LOST",
    "NOT_FOUND",
    "NO_ANSWER",
    "NO_OTHER_COPY",
    "PATH_NOT_ALLOWED",
    "RESTORE_FAILED",
    "RULES_CHANGED",
    "SAME_FILE",
    "STILL_IN_TRASH",
    "TRASH_FULL",
    "TRASH_OFF",
    "TRASH_REFUSED",
    "TRASH_SETTINGS_CHANGED",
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
#: The disk refused. What was asked may be half done, and asked again.
DELETE_FAILED: Final[str] = "delete_failed"
RESTORE_FAILED: Final[str] = "restore_failed"
#: Put back or deleted from the trash since the page listed it.
ALREADY_DONE: Final[str] = "already_done"
#: Listed as gone by another way, a file is in the trash after all: its line stays.
STILL_IN_TRASH: Final[str] = "still_in_trash"
#: A media folder does not answer: what was asked for may be in its trash.
NO_ANSWER: Final[str] = "no_answer"
#: The trash was turned off since the page promised it: nothing is deleted on the strength of that promise.
TRASH_OFF: Final[str] = "trash_off"
#: Another administrator changed it since the page was opened.
TRASH_SETTINGS_CHANGED: Final[str] = "trash_settings_changed"
#: No media folder on the volume of the file takes a trash, or its disk is full.
TRASH_REFUSED: Final[str] = "trash_refused"
TRASH_FULL: Final[str] = "trash_full"
#: MediaKeeper may not take the file out of its folder.
FOLDER_CLOSED: Final[str] = "folder_closed"
