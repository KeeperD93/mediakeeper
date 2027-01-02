"""What a place already has of the files that arrive: the same episode or the same film, whatever the name of its file."""
import logging
from collections.abc import Sequence
from functools import cache
from pathlib import Path
from typing import NamedTuple

from pydantic import BaseModel

from constants.video_files import BONUS_ENDING
from services.media_manager._paths import _ensure_within_media_roots, _media_roots
from services.media_manager.files import _describe
from services.media_names import Told, fill_bare_numbers, read_name, read_title, stem_of

from ._home import Title

logger = logging.getLogger("mediakeeper.file_manager")


class Arriving(NamedTuple):
    """A file, the folder it goes to, the name it takes there, and the episodes it holds."""
    path: str
    folder: str
    name: str
    title: Title
    first: int | None
    last: int | None


class There(BaseModel):
    name: str
    size: int
    mtime: float


class _Video(NamedTuple):
    path: str
    told: Told
    there: There


def find_already(arriving: Sequence[Arriving], ignored: Sequence[str]) -> list[list[There]]:
    """For each of these files, those of its folder, or of the one around it, that hold the same thing. One of the very
    name it takes is left out: it is compared with it when the time comes."""
    roots = _media_roots()
    leaving = {one.path for one in arriving}

    @cache
    def videos_in(folder: Path) -> list[_Video]:
        return [video for video in _read(folder) if video.path not in leaving]

    def found_for(one: Arriving) -> list[There]:
        home = _ensure_within_media_roots(one.folder, roots)
        if home is None:
            return []
        around = [home] if home in roots else [home, home.parent]
        return [
            video.there for folder in around for video in videos_in(folder)
            if _is_same(one, video, folder, ignored, is_home=folder == home) and video.there.name.casefold() != one.name.casefold()
        ]

    return [found_for(one) for one in arriving]


def _read(folder: Path) -> list[_Video]:
    try:
        lines = [_describe(one) for one in folder.iterdir()] if folder.is_dir() else []
    except OSError as exc:
        logger.warning("[ALREADY] Not read: %r (%s)", str(folder), exc)
        return []
    files = [line for line in lines if line and line["type"] == "file" and not BONUS_ENDING.search(stem_of(line["name"]))]
    names = [line["name"] for line in files]
    told, _ = fill_bare_numbers([read_name(name) for name in names], names, lambda _season, _number: True)
    return [
        _Video(line["path"], one, There(name=line["name"], size=line["size"], mtime=line["mtime"]))
        for line, one in zip(files, told, strict=True)
    ]


def _is_same(one: Arriving, video: _Video, folder: Path, ignored: Sequence[str], *, is_home: bool) -> bool:
    title, told = one.title, video.told
    if title.is_series:
        if one.first is None or told.first is None or told.season not in {None, title.season}:
            return False
        if told.first > (one.last or one.first) or (told.last or told.first) < one.first:
            return False
        # The folder of a season says nothing of its show: it was found for it.
        return is_home or told.season is not None and _bears(title, folder.name, video.there.name, ignored)
    return told.first is None and _bears(title, folder.name, video.there.name, ignored)


def _bears(title: Title, folder: str, name: str, ignored: Sequence[str]) -> bool:
    """Whether the folder or the file is of this title, and tells no other year."""
    read = [read_title(text, ignored) for text in (name, folder)]
    years = {one.year for one in read if one.year}
    return any(title.is_named(text) for one in read for text in one.titles) and (not years or title.year is None or title.year in years)


__all__ = ["Arriving", "There", "find_already"]
