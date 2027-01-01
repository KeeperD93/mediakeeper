"""The names of media files: read what one tells, and write the one it should bear."""
from ._read import (
    Title,
    Told,
    bare_episodes,
    fill_bare_numbers,
    is_season_folder,
    read_name,
    read_title,
    season_of_folder,
    stem_of,
)

__all__ = [
    "Title",
    "Told",
    "bare_episodes",
    "fill_bare_numbers",
    "is_season_folder",
    "read_name",
    "read_title",
    "season_of_folder",
    "stem_of",
]
