"""The trash: what the Duplicates page and the media manager remove waits there, and can be put back."""
from ._gestures import Done, give_back, put, put_asked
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
from ._trash import content_of, has_trash, size_of, where_is

__all__ = [
    "Done",
    "TrashSettings",
    "content_of",
    "delete_from_trash",
    "empty_trash",
    "forget_in_trash",
    "get_trash_settings",
    "give_back",
    "has_trash",
    "list_trash",
    "put",
    "put_asked",
    "remember",
    "restore_from_trash",
    "save_trash_settings",
    "size_of",
    "where_is",
    "why_it_does_not_empty",
    "would_keep_longer",
]
