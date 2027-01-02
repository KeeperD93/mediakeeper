"""The name a folder should bear: that of its title and its year, or that of its season as the others beside it are named."""
import asyncio
import logging
import re
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import NamedTuple

from pydantic import BaseModel

from constants.media_names import State, Why
from constants.video_files import BONUS_ENDING
from services.media_manager._paths import (
    VIDEO_EXTENSIONS,
    _entry_within_media_roots,
    _must_stay,
)
from services.media_manager.files import _has_listable_name
from services.media_manager.naming import build_movie_name, build_series_folder_name
from services.media_names import (
    Catalogue,
    audio_in,
    is_season_folder,
    mark_with,
    read_name,
    read_title,
    season_folder_name,
    season_of_folder,
    stem_of,
)
from services.media_names._catalogue import AskLater

from ._home import _as_habit, _folders_in

logger = logging.getLogger("mediakeeper.file_manager")

# "[tmdbid-1]", "{imdb-tt1}": what tells a media server the very title. It is kept.
_IDENTIFIER_RE = re.compile(r"\[(?:tmdb|tvdb|imdb)(?:id)?[-=][^\[\]]+\]|\{(?:tmdb|tvdb|imdb)-[^{}]+\}", re.IGNORECASE)


class NamedFolder(BaseModel):
    path: str
    name: str | None
    state: State
    why: Why | None = None


class _Seen(NamedTuple):
    """A folder, as far as what it holds tells."""
    path: Path
    # Its videos, its trailers left out, and the seasons that have a folder in it.
    videos: list[str]
    has_seasons: bool
    # The folders of the other seasons beside it.
    beside: list[str]


async def name_folders(paths: Sequence[str], catalogue: Catalogue, ignored: Sequence[str], language: str) -> list[NamedFolder]:
    """The name of each of these folders, in the same order. One that is no title nor season is given none."""
    seen = await asyncio.to_thread(lambda: [_look(path, ignored) for path in paths])
    return list(await asyncio.gather(*(
        _name(one, catalogue, ignored, language) if one else _untold(path, None) for path, one in zip(paths, seen, strict=True)
    )))


def _look(path: str, ignored: Sequence[str]) -> _Seen | None:
    folder = _entry_within_media_roots(path)
    if folder is None or _must_stay(folder) or not folder.is_dir():
        return None
    try:
        inside = _folders_in(folder)
        beside = [one.name for one in _folders_in(folder.parent) if one != folder and is_season_folder(one.name, ignored)]
        videos = [
            one.name for one in folder.iterdir()
            if one.suffix.lower() in VIDEO_EXTENSIONS and _has_listable_name(one.name) and not BONUS_ENDING.search(one.stem)
        ]
    except OSError as exc:
        logger.warning("[FOLDERS] Not read: %r (%s)", str(folder), exc)
        return None
    return _Seen(folder, sorted(videos), any(is_season_folder(one.name, ignored) for one in inside), beside)


async def _untold(path: str, why: Why | None, state: State = State.UNKNOWN) -> NamedFolder:
    return NamedFolder(path=path, name=None, state=state, why=why)


async def _name(one: _Seen, catalogue: Catalogue, ignored: Sequence[str], language: str) -> NamedFolder:
    path, current = str(one.path), one.path.name
    season = season_of_folder(current)
    if season is not None and is_season_folder(current, ignored):
        return _told(path, current, _name_of_season(one, season, language), None)
    is_show = one.has_seasons or any(read_name(name).first is not None for name in one.videos)
    if not is_show and not one.videos:
        # "Animation", "To watch": a folder of folders.
        return await _untold(path, Why.NOT_A_TITLE)
    if season is not None and not one.has_seasons:
        # "Show.S02.1080p": under the name of the show, its files would be of no season.
        return await _untold(path, Why.ONE_SEASON)
    titles = [title for title in (read_title(current, ignored), *(read_title(name, ignored) for name in one.videos[:1])) if title.titles]
    try:
        found = await catalogue.find(titles, is_show)
    except AskLater:
        return await _untold(path, None, State.WAITING)
    if not found.best:
        return await _untold(path, Why.TMDB_SILENT if found.is_silent else Why.TITLE_UNKNOWN)
    build = build_series_folder_name if is_show else build_movie_name
    told = [build(found.best["title"], str(found.best.get("year") or "")), *_IDENTIFIER_RE.findall(current)]
    return _told(path, current, " ".join(told), None if found.is_sure else Why.TITLE_UNSURE)


def _name_of_season(one: _Seen, season: int, language: str) -> str:
    """That of most of the other seasons, with the mark of its own language where they bear one. Alone, in the language
    of the titles, and its mark is kept."""
    audio = next(filter(None, (audio_in(stem_of(name)) for name in one.videos)), "")
    habits = Counter(re.sub(r"\d+", "0", mark_with(name, "MULTI")) for name in one.beside if season_of_folder(name))
    if not habits or not season:
        mark = re.search(r"[(\[][^()\[\]]*[)\]]$", one.path.name)
        return " ".join(filter(None, (season_folder_name(season, language), mark and mark[0]))) if season else one.path.name
    usual = habits.most_common(1)[0][0]
    habit = next(name for name in one.beside if re.sub(r"\d+", "0", mark_with(name, "MULTI")) == usual)
    return mark_with(_as_habit(habit, season), audio or audio_in(f"S01 {one.path.name}"))


def _told(path: str, current: str, name: str, why: Why | None) -> NamedFolder:
    state = State.DONE if name == current else State.CHECK if why else State.SURE
    return NamedFolder(path=path, name=name, state=state, why=None if state is State.DONE else why)


__all__ = ["NamedFolder", "name_folders"]
