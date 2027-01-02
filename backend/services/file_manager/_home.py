"""Where a title belongs in the media: in the folder it has, or in one made in a place and named as its neighbours."""
import logging
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import NamedTuple

from pydantic import BaseModel

from services.media_manager._io import _is_link
from services.media_manager._paths import VIDEO_EXTENSIONS, _ensure_within_media_roots
from services.media_manager.files import _has_listable_name, by_name
from services.media_manager.naming import build_movie_name, build_series_folder_name
from services.media_names import (
    is_season_folder,
    read_title,
    same_title,
    season_folder_name,
    season_of_folder,
)
from services.path_config import is_path_within_backup_dir

logger = logging.getLogger("mediakeeper.file_manager")

# How many of the folders of a place are looked into to learn how seasons are named there.
_NEIGHBOURS = 12
# "[tmdbid-1]", "{imdb-tt1}": what media servers read there.
_WITH_ITS_YEAR_RE = re.compile(r"\((?:19|20)\d{2}\)$")
_IDENTIFIERS_RE = re.compile(r"\[[^\[\]]*\]|\{[^{}]*\}")


class Title(NamedTuple):
    title: str
    original: str
    year: int | None
    is_series: bool
    season: int | None

    def is_named(self, words: str) -> bool:
        return same_title(words, self.title) or same_title(words, self.original)

    def is_alone_in(self, name: str) -> bool:
        """Whether a name says the title, its year, and nothing else: a release says more."""
        bare = _IDENTIFIERS_RE.sub("", name)
        return any(same_title(bare, text) for one in (self.title, self.original) for text in (one, f"{one} {self.year}"))


class Home(BaseModel):
    # The key of the place, the path of the folder, and the same from the place down.
    place: str
    folder: str
    inside: str
    # Whether the folder is there, or is made when a file goes to it.
    is_there: bool
    # Whether the title had a folder of its own: otherwise the place was the page's to say.
    is_known: bool


class _Place:
    """The folders of a place, read once for all the titles that are looked for."""

    def __init__(self, key: str, root: Path, ignored: Sequence[str], language: str):
        self.key, self.root, self.ignored, self.language = key, root, ignored, language
        self.folders = _folders_in(root)
        self._read = [(one, read_title(one.name, ignored), season_of_folder(one.name)) for one in self.folders]

    def folder_of(self, title: Title, season: int | None = None) -> Path | None:
        """The one this title has, or this season of it: of two of one name, that of its year, and never a release's
        when there is another."""
        found = [
            (folder, told.year) for folder, told, number in self._read
            if number == season and any(map(title.is_named, told.titles))
        ]
        exact = [folder for folder, year in found if year == title.year]
        unsaid = [folder for folder, year in found if year is None or title.year is None]
        either = exact + unsaid
        return next(iter([one for one in either if title.is_alone_in(one.name)] or either), None)

    def has(self, title: Title) -> bool:
        """Whether this title is put away here."""
        return bool(self.folder_of(title) or title.season is not None and self.folder_of(title, title.season))

    def has_its_own(self, title: Title) -> bool:
        """The same where files also arrive: the folder of a release is no place to put anything away."""
        own = self.folder_of(title)
        return own is not None and title.is_alone_in(own.name)

    def signs_of(self, *, series: bool) -> int:
        """How many of its first folders hold a show with its seasons, or a film under its title and its year."""
        some = self.folders[:_NEIGHBOURS]
        if series:
            return sum(1 for one in some if _habit_in(one, self.ignored))
        return sum(1 for one in some if _WITH_ITS_YEAR_RE.search(one.name) and not _habit_in(one, self.ignored))

    def keeps_films_apart(self) -> bool:
        """Whether each film has a folder of its own here, as most of its neighbours do."""
        loose = sum(1 for one in self.root.iterdir() if one.suffix.lower() in VIDEO_EXTENSIONS and not _is_link(one))
        return len(self.folders) >= loose

    def season_name(self, season: int, show: Path | None) -> str:
        """That of the other seasons of the show, else of the shows beside it, else of the language of the titles."""
        for folder in (show, *self.folders[:_NEIGHBOURS]):
            habit = _habit_in(folder, self.ignored) if folder else None
            if habit:
                return _as_habit(habit, season)
        return season_folder_name(season, self.language)

    def home_of(self, title: Title) -> tuple[Path, bool]:
        """The folder of a title, and whether it is there."""
        own = self.folder_of(title)
        if not title.is_series:
            if own is None and not self.keeps_films_apart():
                return self.root, True
            target = own or self.root / build_movie_name(title.title, str(title.year or ""))
            return target, target.is_dir()
        # Some keep "Show S01" and "Show S02" side by side, without a folder for the show.
        flat = None if title.season is None else self.folder_of(title, title.season)
        if flat and not own:
            return flat, True
        show = own or self.root / build_series_folder_name(title.title, str(title.year or ""))
        if title.season is None:
            return show, show.is_dir()
        seasons = _folders_in(show) if own else []
        there = next((one for one in seasons if season_of_folder(one.name) == title.season), None)
        target = there or show / self.season_name(title.season, own)
        return target, target.is_dir()


def _folders_in(folder: Path) -> list[Path]:
    return sorted(
        (one for one in folder.iterdir() if _has_listable_name(one.name) and one.is_dir() and not is_path_within_backup_dir(one)),
        key=by_name,
    )


def _habit_in(show: Path, ignored: Sequence[str]) -> str | None:
    """The name of a season folder of a show, one that holds its number and nothing else."""
    try:
        return next((one.name for one in _folders_in(show) if season_of_folder(one.name) and is_season_folder(one.name, ignored)), None)
    except OSError:
        return None


def _as_habit(name: str, season: int) -> str:
    """The same name for another season: "Season 1" gives "Season 12", and "S01" gives "S12"."""
    return re.sub(r"\d+", lambda number: f"{season:0{len(number[0])}d}", name)


def find_homes(
    roots: Mapping[str, str], titles: Sequence[Title], ignored: Sequence[str], language: str, *,
    here: str, new_series: str | None, new_films: str | None,
) -> list[Home | None]:
    """Where each of these titles goes: where it already has its folder, else in the place said for those of its kind,
    the one that looks most like it when none was. ``None`` when that place cannot be read. ``here``: the place the
    files are in."""
    places: dict[str, _Place] = {}
    for key, root in roots.items():
        folder = _ensure_within_media_roots(root)
        try:
            if folder:
                places[key] = _Place(key, folder, ignored, language)
        except OSError as exc:
            logger.warning("[HOMES] Place not read: %r (%s)", root, exc)
    usual = {
        True: new_series or _usual(places, here, series=True),
        False: new_films or _usual(places, here, series=False),
    }
    return [_home(places, title, here, usual[title.is_series]) for title in titles]


def _usual(places: Mapping[str, _Place], here: str, *, series: bool) -> str:
    """The place where titles of a kind are kept, as far as its folders tell: rather another one than ``here``."""
    def likeness(key: str) -> tuple[int, bool]:
        try:
            return places[key].signs_of(series=series), key != here
        except OSError:
            return 0, False

    return max(places, key=likeness, default=here)


def _home(places: Mapping[str, _Place], title: Title, here: str, new: str) -> Home | None:
    arrival = places.get(here)
    known = arrival if arrival and arrival.has_its_own(title) else next(
        (one for key, one in places.items() if key != here and one.has(title)), None,
    )
    place = known or places.get(new)
    if place is None:
        return None
    try:
        folder, is_there = place.home_of(title)
    except OSError as exc:
        logger.warning("[HOMES] Not read: %r (%s)", place.root, exc)
        return None
    inside = folder.relative_to(place.root).as_posix()
    return Home(
        place=place.key, folder=str(folder), inside="" if inside == "." else inside, is_there=is_there, is_known=known is not None,
    )
