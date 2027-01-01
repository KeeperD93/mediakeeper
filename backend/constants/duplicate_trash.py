"""The trash of the Duplicates page, as every part of the application knows it."""
from typing import Final

__all__ = ["TRASH_FOLDER"]

#: In each media folder. The media server skips a name that starts with a dot.
TRASH_FOLDER: Final[str] = ".mediakeeper-trash"
