"""Error codes of the subtitle services that another module reads."""
from typing import Final

__all__ = ["SUBTITLE_EXISTS"]

#: A file already carries the name of the subtitle to download.
SUBTITLE_EXISTS: Final[str] = "subtitle_exists"
