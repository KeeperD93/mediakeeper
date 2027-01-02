"""What a place already has of the files that arrive: the same episode or the same film, whatever the name of its file."""
import logging
from collections.abc import Sequence
from functools import cache
from pathlib import Path
from typing import NamedTuple

from pydantic import BaseModel

from constants.video_files import BONUS_ENDING
from services.duplicate_versions import key_of_cut, read_parts
from services.media_manager._paths import _ensure_within_media_roots, _media_roots
from services.media_manager.files import _describe, by_name
from services.media_names import Title as TitleRead
from services.media_names import (
    Told,
    cuts_beside,
    fill_bare_numbers,
    read_name,
    read_title,
    stem_of,
)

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
    # The title its name bears: read once, whatever the number of files that arrive.
    title: TitleRead
    there: There


def find_already(arriving: Sequence[Arriving], ignored: Sequence[str]) -> list[list[There]]:
    """For each of these files, those of its folder, or of the one around it, that hold the same thing. One of the very
    name it takes is left out: it is compared with it when the time comes."""
    roots = _media_roots()
    leaving = {one.path for one in arriving}

    @cache
    def videos_in(folder: Path) -> list[_Video]:
        return [video for video in _read(folder, ignored) if video.path not in leaving]

    @cache
    def title_of(folder: Path) -> TitleRead:
        return read_title(folder.name, ignored)

    def found_for(one: Arriving) -> list[There]:
        home = _ensure_within_media_roots(one.folder, roots)
        if home is None:
            return []
        around = [home] if home in roots else [home, home.parent]
        same = [
            (folder, video) for folder in around for video in videos_in(folder)
            if _is_same(one, video, title_of(folder), is_home=folder == home)
        ]
        if one.title.is_series and not _is_whole(one, [video.told for _, video in same]):
            return []
        return [video.there for folder, video in same if not _is_compared(home, folder, one.name, video.there.name)]

    return [found_for(one) for one in arriving]


def _is_compared(home: Path, folder: Path, name: str, there: str) -> bool:
    """Whether the gesture itself finds this one in the way: in the very folder, as its disk tells names apart."""
    return folder == home and name.casefold() == there.casefold() and (home / name).exists()


def _is_whole(one: Arriving, there: Sequence[Told]) -> bool:
    """Whether these files have every episode of this one: left out for the half they have, the other would never come."""
    held = {number for told in there if told.first is not None for number in range(told.first, (told.last or told.first) + 1)}
    return one.first is not None and held >= set(range(one.first, (one.last or one.first) + 1))


def _read(folder: Path, ignored: Sequence[str]) -> list[_Video]:
    try:
        lines = [_describe(one) for one in sorted(folder.iterdir(), key=by_name)] if folder.is_dir() else []
    except OSError as exc:
        logger.warning("[ALREADY] Not read: %r (%s)", str(folder), exc)
        return []
    files = [line for line in lines if line and line["type"] == "file" and not BONUS_ENDING.search(stem_of(line["name"]))]
    names = [line["name"] for line in files]
    told, _ = fill_bare_numbers([read_name(name) for name in names], names, lambda _season, _number: True)
    return [
        _Video(line["path"], one, read_title(line["name"], ignored), There(name=line["name"], size=line["size"], mtime=line["mtime"]))
        for line, one in zip(files, told, strict=True)
    ]


def _is_same(one: Arriving, video: _Video, around: TitleRead, *, is_home: bool) -> bool:
    title, told = one.title, video.told
    if title.is_series:
        if one.first is None or told.first is None or told.season not in {None, title.season}:
            return False
        if told.first > (one.last or one.first) or (told.last or told.first) < one.first:
            return False
        # The folder of a season says nothing of its show: it was found for it.
        return is_home or told.season is not None and _bears(title, video.title, around)
    return told.first is None and _bears(title, video.title, around) and _is_one_cut(title, Path(one.path).name, video.there.name)


def _is_one_cut(title: Title, one: str, other: str) -> bool:
    """Neither another part of the film, nor another cut of it, as far as the names tell."""
    parts = [read_parts(stem_of(name)) for name in (one, other)]
    cuts = [{key_of_cut(*cut) for cut in cuts_beside((title.title, title.original), stem_of(name))} for name in (one, other)]
    return cuts[0] == cuts[1] and (not all(parts) or parts[0] == parts[1])


def _bears(title: Title, *read: TitleRead) -> bool:
    """Whether the folder or the file is of this title, and tells no other year."""
    years = {one.year for one in read if one.year}
    return (not years or title.year is None or title.year in years) and any(title.is_named(text) for one in read for text in one.titles)


__all__ = ["Arriving", "There", "find_already"]
