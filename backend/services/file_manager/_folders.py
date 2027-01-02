"""What the folders of the media hold, as far as the names in them tell."""
import re
from collections.abc import Sequence
from pathlib import Path

from constants.video_files import BONUS_ENDING
from services.media_manager._paths import VIDEO_EXTENSIONS
from services.media_manager.files import _has_listable_name, by_name
from services.media_names import (
    bare_episodes,
    is_season_folder,
    read_name,
    read_title,
    same_title,
)
from services.path_config import is_path_within_backup_dir

# How many of the titles of a place are looked into to learn how things are named there.
NEIGHBOURS = 12
# A day, or a number between brackets, where no episode is read: "Show.2024.01.05", "Show [01]".
_LIKE_EPISODES_RE = re.compile(r"(?<!\d)(?:19|20)\d{2}[ ._-]\d{2}[ ._-]\d{2}(?!\d)|[\[(]\s*\d{1,3}\s*[\])]")
_PADDED_RE = re.compile(r"(?<!\d)0\d")
WITH_ITS_YEAR_RE = re.compile(r"\((?:19|20)\d{2}\)$")
# "[tmdbid-1]", "{imdb-tt1}": what media servers read there.
IDENTIFIERS_RE = re.compile(r"\[[^\[\]]*\]|\{[^{}]*\}")


def folders_in(folder: Path) -> list[Path]:
    return sorted(
        (one for one in folder.iterdir() if _has_listable_name(one.name) and one.is_dir() and not is_path_within_backup_dir(one)),
        key=by_name,
    )


def videos_in(folder: Path) -> list[str]:
    """Those straight in a folder, its trailers left out: both a film and a show have some."""
    try:
        return [
            one.name for one in folder.iterdir()
            if one.suffix.lower() in VIDEO_EXTENSIONS and _has_listable_name(one.name) and not BONUS_ENDING.search(one.stem)
        ]
    except OSError:
        return []


def tell_episodes(videos: Sequence[str]) -> bool:
    return any(read_name(name).first is not None or _LIKE_EPISODES_RE.search(name) for name in videos)


def tell_bare_episodes(videos: Sequence[str]) -> bool:
    """"Show - 001", "Show - 002", in a folder that is known to be that of a show: a film in parts is numbered so too."""
    return any(_PADDED_RE.search(name) for name in videos) and bare_episodes(videos, lambda _: True) is not None


def seasons_in(show: Path, ignored: Sequence[str]) -> list[str]:
    """The names of the folders of its seasons, and of nothing else."""
    try:
        return [one.name for one in folders_in(show) if is_season_folder(one.name, ignored)]
    except OSError:
        return []


def split_season(name: str, ignored: Sequence[str]) -> tuple[str, str] | None:
    """The title and the season of a folder that says both and no more, as "Show S01" beside "Show S02"."""
    titles = read_title(name, ignored).titles
    season = name[len(titles[-1]):].lstrip(" -") if titles and name.startswith(titles[-1]) else ""
    return (name[: len(name) - len(season)], season) if season and is_season_folder(season, ignored) else None


def is_tidy(name: str, ignored: Sequence[str]) -> bool:
    """Whether a folder bears the name of a title, its year perhaps, and no more: that of a release says more."""
    told = read_title(name, ignored)
    # "Some.Show.COMPLETE-TEAM": dots instead of spaces, whatever the words are.
    if not told.titles or " " not in name and name.count(".") > 1:
        return False
    bare, title = IDENTIFIERS_RE.sub("", name), told.titles[-1]
    return same_title(bare, title) or same_title(bare, f"{title} {told.year}")
