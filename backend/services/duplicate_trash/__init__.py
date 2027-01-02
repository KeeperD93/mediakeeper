"""The trash of the Duplicates page: what it removes waits there, and can be put back."""
from ._gestures import Done, put
from ._history import remember
from ._page import (
    delete_from_trash,
    forget_in_trash,
    list_trash,
    restore_from_trash,
)
from ._settings import (
    TrashSettings,
    get_trash_settings,
    save_trash_settings,
    would_keep_longer,
)
from ._task import empty_trash, why_it_does_not_empty
from ._trash import size_of

__all__ = [
    "Done",
    "TrashSettings",
    "delete_from_trash",
    "empty_trash",
    "forget_in_trash",
    "get_trash_settings",
    "list_trash",
    "put",
    "remember",
    "restore_from_trash",
    "save_trash_settings",
    "size_of",
    "why_it_does_not_empty",
    "would_keep_longer",
]
