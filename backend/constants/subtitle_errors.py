"""Error codes of the subtitle services that another module reads."""
from typing import Final

__all__ = [
    "DOWNLOAD_FAILED",
    "FOLDER_NOT_WRITABLE",
    "LOCAL_FILE_NOT_FOUND",
    "PATH_OUTSIDE_ZONES",
    "QUOTA_EXHAUSTED",
    "SUBTITLE_EXISTS",
]

DOWNLOAD_FAILED: Final[str] = "download_failed"
#: The video can be read, nothing can be written beside it.
FOLDER_NOT_WRITABLE: Final[str] = "folder_not_writable"
#: The media server names a file that is in none of the media folders of this container.
LOCAL_FILE_NOT_FOUND: Final[str] = "local_file_not_found"
#: Outside the folders this instance may write to.
PATH_OUTSIDE_ZONES: Final[str] = "path_outside_configured_zones"
#: OpenSubtitles gives no more download today.
QUOTA_EXHAUSTED: Final[str] = "quota_exhausted"

#: A file already carries the name of the subtitle to download.
SUBTITLE_EXISTS: Final[str] = "subtitle_exists"
