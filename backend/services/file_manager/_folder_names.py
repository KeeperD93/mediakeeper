"""The name a folder should bear: that of its title and its year, or that of its season as the others beside it are named."""
import asyncio
import logging
import re
from collections import Counter
from collections.abc import Callable, Sequence
from functools import cache
from pathlib import Path
from typing import NamedTuple

from pydantic import BaseModel

from constants.media_names import State, Why
from constants.video_files import BONUS_ENDING
from services.file_gestures import same_name
from services.media_manager._paths import (
    VIDEO_EXTENSIONS,
    _entry_within_media_roots,
    _must_stay,
)
from services.media_manager.files import _has_listable_name
from services.media_manager.naming import build_movie_name, build_series_folder_name
from services.media_names import (
    Catalogue,
    Title,
    Told,
    common_audio,
    fill_bare_numbers,
    is_season_folder,
    mark_with,
    read_name,
    read_season_name,
    read_title,
    same_title,
    season_folder_name,
    season_of_folder,
    stem_of,
)
from services.media_names._catalogue import AskLater

from ._folders import NEIGHBOURS, folders_in
from ._home import habit_around, habit_of
from ._view import _is_one_thing

logger = logging.getLogger("mediakeeper.file_manager")

# "[tmdbid-1]", "{imdb-tt1}": what tells a media server the very title. It is kept.
# "Movie CD1", "Movie - part 2": one film in several files.
_PART_RE = re.compile(r"[ ._-]*(?:cd|dis[ck]|dvd|part|pt)[ ._-]?\d+$", re.IGNORECASE)
_A_YEAR = 1900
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
    # The folders of the other seasons beside it, then those of each show around.
    beside: list[str]
    around: list[list[str]]
    # Extras, or a disc: media servers know it by its name.
    is_one_thing: bool


async def name_folders(paths: Sequence[str], catalogue: Catalogue, ignored: Sequence[str], language: str) -> list[NamedFolder]:
    """The name of each of these folders, in the same order. One that is no title nor season is given none."""
    def look_at_all() -> list[_Seen | None]:
        @cache
        def seasons_in(folder: Path) -> list[str]:
            return [one.name for one in folders_in(folder) if is_season_folder(one.name, ignored)]

        @cache
        def shows_in(library: Path) -> list[Path]:
            return folders_in(library)[:NEIGHBOURS]

        return [_look(path, ignored, seasons_in, shows_in) for path in paths]

    seen = await asyncio.to_thread(look_at_all)
    named = await asyncio.gather(*(
        _name(one, catalogue, ignored, language) if one else _untold(path, None) for path, one in zip(paths, seen, strict=True)
    ))
    return await asyncio.to_thread(_tell_apart, named)


def _tell_apart(named: Sequence[NamedFolder]) -> list[NamedFolder]:
    """Two folders that would bear one name, or one that is there already: what they hold may not be the same at all."""
    def aim(one: NamedFolder) -> str:
        return same_name(Path(one.path).with_name(one.name or ""))

    asked = Counter(aim(one) for one in named if one.name)
    leaving = {same_name(Path(one.path)) for one in named if one.name}

    def why(one: NamedFolder) -> Why | None:
        if one.state not in {State.SURE, State.CHECK}:
            return None
        if asked[aim(one)] > 1:
            return Why.SAME_NAME
        target = Path(one.path).with_name(one.name or "")
        return Why.NAME_TAKEN if aim(one) not in leaving and target.exists() else None

    return [one.model_copy(update={"state": State.CHECK, "why": reason}) if (reason := why(one)) else one for one in named]


def _look(
    path: str, ignored: Sequence[str], seasons_in: Callable[[Path], list[str]], shows_in: Callable[[Path], list[Path]],
) -> _Seen | None:
    folder = _entry_within_media_roots(path)
    if folder is None or _must_stay(folder) or not folder.is_dir():
        return None
    try:
        is_season = is_season_folder(folder.name, ignored)
        # Read for a season alone: the folder around a show can hold thousands of them.
        beside = [name for name in seasons_in(folder.parent) if name != folder.name] if is_season else []
        show = folder.parent
        shows = shows_in(show.parent) if is_season and not _must_stay(show) else []
        around = [seasons_in(one) for one in shows if one != show]
        videos = [
            one.name for one in folder.iterdir()
            if one.suffix.lower() in VIDEO_EXTENSIONS and _has_listable_name(one.name) and not BONUS_ENDING.search(one.stem)
        ]
        has_seasons = seasons_in(folder)
    except OSError as exc:
        logger.warning("[FOLDERS] Not read: %r (%s)", str(folder), exc)
        return None
    return _Seen(folder, sorted(videos), bool(has_seasons), beside, around, _is_one_thing(folder))


async def _untold(path: str, why: Why | None, state: State = State.UNKNOWN) -> NamedFolder:
    return NamedFolder(path=path, name=None, state=state, why=why)


async def _name(one: _Seen, catalogue: Catalogue, ignored: Sequence[str], language: str) -> NamedFolder:
    path, current = str(one.path), one.path.name
    if one.is_one_thing:
        return await _untold(path, Why.BONUS)
    season = season_of_folder(current)
    if season is not None and is_season_folder(current, ignored):
        return _told(path, current, _name_of_season(one, season, language), None)
    told = [read_name(name) for name in one.videos]
    is_numbered = any(episode.first is not None for episode in told)
    # "01.mkv", "02.mkv": the episodes of a show, or films that only have a number.
    is_guess = not (one.has_seasons or is_numbered) and _have_bare_numbers(told, one.videos)
    is_show = one.has_seasons or is_numbered or is_guess
    if not is_show and not one.videos:
        # "Animation", "To watch": a folder of folders.
        return await _untold(path, Why.NOT_A_TITLE)
    if season is not None and not one.has_seasons:
        # "Show.S02.1080p": under the name of the show, its files would be of no season.
        return await _untold(path, Why.ONE_SEASON)
    own, inside = read_title(current, ignored), [] if is_guess else _titles_of(one.videos, ignored)
    if len(inside) > 1 and not own.year:
        # "4K", "To watch", "Saga": several titles are kept in it, and the first of them does not name it.
        return await _untold(path, Why.SEVERAL_TITLES)
    try:
        found = await catalogue.find([title for title in (own, *inside[:1]) if title.titles], is_show)
        # Its own name says it, were it confirmed by what it holds. The same questions: TMDB is not asked again.
        is_sure = found.is_sure and not is_guess and len(inside) < 2 and (await catalogue.find([own], is_show)).is_sure
    except AskLater:
        return await _untold(path, None, State.WAITING)
    if not found.best:
        return await _untold(path, Why.TMDB_SILENT if found.is_silent else Why.TITLE_UNKNOWN)
    build = build_series_folder_name if is_show else build_movie_name
    name = [build(found.best["title"], str(found.best.get("year") or "")), *_IDENTIFIER_RE.findall(current)]
    return _told(path, current, " ".join(name), None if is_sure else Why.TITLE_UNSURE)


def _have_bare_numbers(told: Sequence[Told], videos: Sequence[str]) -> bool:
    """Whether these are the files of a show numbered without a word. Alone, a number can be a title: "9"."""
    filled, _ = fill_bare_numbers(told, videos, lambda _season, number: number < _A_YEAR)
    return len(videos) > 1 and all(one.first is not None for one in filled)


def _titles_of(videos: Sequence[str], ignored: Sequence[str]) -> list[Title]:
    """The titles these files are of: one for those that only differ by their version, or that are parts of one film."""
    found: list[Title] = []
    for name in videos:
        title = read_title(_PART_RE.sub("", stem_of(name)), ignored)
        if title.titles and not any(_is_same(title, other) for other in found):
            found.append(title)
    return found


def _is_same(one: Title, other: Title) -> bool:
    near = not (one.year and other.year) or abs(one.year - other.year) <= 1
    return near and any(same_title(words, others) for words in one.titles for others in other.titles)


def _name_of_season(one: _Seen, season: int, language: str) -> str:
    """That of most of the other seasons, else of the shows around, else in the language of the titles. Where others bear
    the mark of their language, so does this one. One that says more than its number keeps the name it has."""
    current = one.path.name
    told = read_season_name(current)
    if not season or told is None:
        return current
    others = [name for name in one.beside if season_of_folder(name)]
    if habit := habit_of(others, told) if others else habit_around(one.around, told):
        name = habit.for_season(season)
    else:
        name = told.bare if told.is_chosen else season_folder_name(season, language)
    audio = common_audio([stem_of(name) for name in one.videos])
    mark = told.mark or (mark_with(habit.mark, audio) if habit else "")
    # Where it stands is its own too: "Season 1 (VF) - The House".
    parts = (name + told.own, mark) if current.endswith(mark) or not told.mark else (name, mark + told.own)
    return " ".join(filter(None, parts))


def _told(path: str, current: str, name: str, why: Why | None) -> NamedFolder:
    state = State.DONE if name == current else State.CHECK if why else State.SURE
    return NamedFolder(path=path, name=name, state=state, why=None if state is State.DONE else why)


__all__ = ["NamedFolder", "name_folders"]
