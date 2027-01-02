"""What tells a video from the other files of a media folder."""
import re
from typing import Final

__all__ = [
    "AMBIENCE_FOLDERS",
    "BONUS_ENDING",
    "BONUS_FOLDERS",
    "DISC_FOLDERS",
    "LISTED_SUFFIXES",
    "VIDEO_SUFFIXES",
]

VIDEO_SUFFIXES: Final[frozenset[str]] = frozenset({
    ".3gp", ".asf", ".avi", ".divx", ".flv", ".img", ".iso", ".m2ts", ".m4v", ".mk3d", ".mkv", ".mov",
    ".mp4", ".mpeg", ".mpg", ".mts", ".ogm", ".ogv", ".rmvb", ".ts", ".vob", ".webm", ".wmv",
})

# Those the media manager lists. The image of a disc is no file to rename as an episode.
LISTED_SUFFIXES: Final[frozenset[str]] = VIDEO_SUFFIXES - {".img", ".iso"}

# A disc kept as a folder, in capitals: what it holds is only read as a whole, and never moved file by file.
DISC_FOLDERS: Final[frozenset[str]] = frozenset({"BDMV", "VIDEO_TS"})

# In the folder of a film or of a show, in small letters: media servers take what these hold for extras, by the name
# of the folder. None of it is an episode or a film to name. The first two also stand beside the shows.
AMBIENCE_FOLDERS: Final[frozenset[str]] = frozenset({"backdrops", "theme-music"})
BONUS_FOLDERS: Final[frozenset[str]] = AMBIENCE_FOLDERS | {
    "behind the scenes", "bonus", "deleted scenes", "extras", "featurettes", "interviews", "sample", "samples",
    "scenes", "shorts", "trailers",
}
# The same by the end of a name, beside the video it is of: "Test Movie-interview".
EXTRA_ENDING: Final[re.Pattern[str]] = re.compile(
    r"(?:-(?:trailer|sample|featurette|behindthescenes|deleted|deletedscene|interview|scene|short|other)|\.sample)\d{0,2}$",
    re.IGNORECASE,
)
# Alone, those that no film nor release ends with: "crime-scene.mkv", "x264-SCENE.mkv" are no extras.
BONUS_ENDING: Final[re.Pattern[str]] = re.compile(
    r"(?:-(?:trailer|sample|featurette|behindthescenes|deletedscene)|\.sample|^sample|^trailer)\d{0,2}$", re.IGNORECASE,
)
