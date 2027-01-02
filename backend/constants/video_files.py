"""What tells a video from the other files of a media folder."""
from typing import Final

__all__ = ["DISC_FOLDERS", "LISTED_SUFFIXES", "VIDEO_SUFFIXES"]

VIDEO_SUFFIXES: Final[frozenset[str]] = frozenset({
    ".3gp", ".asf", ".avi", ".divx", ".flv", ".img", ".iso", ".m2ts", ".m4v", ".mk3d", ".mkv", ".mov",
    ".mp4", ".mpeg", ".mpg", ".mts", ".ogm", ".ogv", ".rmvb", ".ts", ".vob", ".webm", ".wmv",
})

# Those the media manager lists. The image of a disc is no file to rename as an episode.
LISTED_SUFFIXES: Final[frozenset[str]] = VIDEO_SUFFIXES - {".img", ".iso"}

# A disc kept as a folder, in capitals: what it holds is only read as a whole, and never moved file by file.
DISC_FOLDERS: Final[frozenset[str]] = frozenset({"BDMV", "VIDEO_TS"})
