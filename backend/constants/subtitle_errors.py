"""Error codes of the subtitle services that another module reads."""
from typing import Final

__all__ = ["DOWNLOAD_FAILED", "LOCAL_FILE_NOT_FOUND", "SUBTITLE_EXISTS"]

DOWNLOAD_FAILED: Final[str] = "download_failed"
#: The media server names a file that is in none of the media folders of this container.
LOCAL_FILE_NOT_FOUND: Final[str] = "local_file_not_found"

#: A file already carries the name of the subtitle to download.
SUBTITLE_EXISTS: Final[str] = "subtitle_exists"
