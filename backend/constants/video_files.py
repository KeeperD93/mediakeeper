"""What tells a video from the other files of a media folder."""
from typing import Final

__all__ = ["VIDEO_SUFFIXES"]

VIDEO_SUFFIXES: Final[frozenset[str]] = frozenset({
    ".3gp", ".asf", ".avi", ".divx", ".flv", ".img", ".iso", ".m2ts", ".m4v", ".mk3d", ".mkv", ".mov",
    ".mp4", ".mpeg", ".mpg", ".mts", ".ogm", ".ogv", ".rmvb", ".ts", ".vob", ".webm", ".wmv",
})
