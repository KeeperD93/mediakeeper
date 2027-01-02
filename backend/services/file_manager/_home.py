"""Where a title belongs in the media: in the folder it has, or in one made in a place and named as its neighbours."""
import logging
import re
from collections.abc import Iterable, Mapping, Sequence
from functools import cache, cached_property, partial
from itertools import islice
from pathlib import Path
from typing import NamedTuple

from pydantic import BaseModel

from constants.video_files import BONUS_ENDING
from services.emby.library import LibraryFolder
from services.media_manager._io import _is_link
from services.media_manager._paths import (
    VIDEO_EXTENSIONS,
    _ensure_within_media_roots,
    _media_roots,
)
from services.media_manager.files import _has_listable_name, by_name
from services.media_manager.naming import build_movie_name, build_series_folder_name
from services.media_names import (
    SeasonName,
    is_season_folder,
    mark_with,
    read_name,
    read_season_name,
    read_title,
    same_title,
    season_folder_name,
    season_of_folder,
    usual_name,
)
from services.media_names import Title as TitleRead
from services.path_config import is_path_within_backup_dir

from ._libraries import kinds_of

logger = logging.getLogger("mediakeeper.file_manager")

# How many of the folders of a place are looked into to learn how seasons are named there.
_NEIGHBOURS = 12
# A day, or a number between brackets, where no episode is read: "Show.2024.01.05", "Show [01]".
_LIKE_EPISODES_RE = re.compile(r"(?<!\d)(?:19|20)\d{2}[ ._-]\d{2}[ ._-]\d{2}(?!\d)|[\[(]\s*\d{1,3}\s*[\])]")
# "[tmdbid-1]", "{imdb-tt1}": what media servers read there.
_WITH_ITS_YEAR_RE = re.compile(r"\((?:19|20)\d{2}\)$")
_IDENTIFIERS_RE = re.compile(r"\[[^\[\]]*\]|\{[^{}]*\}")


# What the media server finds in each place, ``None`` when nothing tells.
type Kinds = Mapping[str, frozenset[bool]] | None


class Title(NamedTuple):
    title: str
    original: str
    year: int | None
    is_series: bool
    season: int | None
    # The languages of its files, as far as their names tell.
    audio: str = ""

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
        # Looked into once, however many titles ask for it.
        self.seasons_in = cache(partial(_seasons_in, ignored=ignored))
        self.videos_in = cache(_videos_in)

    @cached_property
    def has_habits(self) -> bool:
        """Whether one of its first folders is that of a show that has some for its seasons."""
        return any(map(self.seasons_in, self.folders[:_NEIGHBOURS]))

    def folder_of(self, title: Title, season: int | None = None) -> Path | None:
        """The one this title has, or this season of it: of two of one name, that of its year, and never a release's
        when there is another."""
        found = [
            (folder, told.year) for folder, told, number in self._read
            if number == season and any(map(title.is_named, told.titles)) and not self._is_of_the_other(title, folder)
        ]
        exact = [folder for folder, year in found if year == title.year]
        unsaid = [folder for folder, year in found if year is None or title.year is None]
        either = exact + unsaid
        return next(iter([one for one in either if title.is_alone_in(one.name)] or either), None)

    def _is_of_the_other(self, title: Title, folder: Path) -> bool:
        """A film and a show can bear one title: whether a folder of this name is that of the other one."""
        videos = self.videos_in(folder)
        if self.seasons_in(folder) or _tell_episodes(videos):
            return not title.is_series
        return title.is_series and any(
            title.is_named(text) for name in videos for text in read_title(name, self.ignored).titles
        )

    def has(self, title: Title) -> bool:
        """Whether this title is put away here."""
        return bool(self.folder_of(title) or title.season is not None and self.folder_of(title, title.season))

    def strength_of(self, title: Title) -> tuple[bool, bool, bool]:
        """How sure it is that this title is put away here, of the places that have its name: its folder holds seasons,
        or tells its year, or says nothing more, as that of a release does."""
        own = self.folder_of(title) or self.folder_of(title, title.season)
        if own is None:
            return False, False, False
        year = read_title(own.name, self.ignored).year
        is_sure = title.is_series and bool(self.seasons_in(own))
        return is_sure, year is not None and year == title.year, title.is_alone_in(own.name)

    def has_its_own(self, title: Title) -> bool:
        """The same where files also arrive: the folder of a release is no place to put anything away."""
        own = self.folder_of(title)
        return own is not None and title.is_alone_in(own.name)

    def signs_of(self, *, series: bool) -> int:
        """How many of its first folders hold a show with its seasons, or of its first films bear their title and their
        year, each in a folder or all in one: less than nothing when it rather holds the other kind."""
        some = self.folders[:_NEIGHBOURS]
        shows = sum(1 for one in some if self.seasons_in(one))
        if series:
            return shows
        videos = (self.videos_in(one) for one in some if _WITH_ITS_YEAR_RE.search(one.name))
        return sum(self._loose_films) + sum(1 for names in videos if names and not _tell_episodes(names)) - shows

    def count_flat_shows(self) -> int:
        """How many of its first folders hold episodes straight in them, under the name of a title and no more. Downloads
        can have some too: it only tells places apart where no show has folders for its seasons."""
        return sum(1 for one in self._tidy if _tell_episodes(self.videos_in(one)))

    def count_kept(self, title: Title, *, by_habit: bool) -> int:
        """How many titles of this kind are put away here beside this one. None where files only go through: most of what
        such a place holds bears the name of a release, which says more than a title. ``by_habit``: a show is known by
        the folders of its seasons, and by its episodes alone where no place has any."""
        own, tidy, loose = self.folder_of(title), self._tidy, self._loose_films
        if 2 * (sum(loose) + len(tidy)) < len(loose) + len(self.folders[:_NEIGHBOURS]):
            return 0
        alike = sum(1 for one in tidy if one != own and self._is_like(title, one, by_habit=by_habit))
        return alike if title.is_series else alike + sum(loose)

    @cached_property
    def _tidy(self) -> list[Path]:
        """Those of its first folders that bear the name of a title, and no more."""
        return [one for one in self.folders[:_NEIGHBOURS] if self._is_tidy(one.name)]

    @cached_property
    def _loose_films(self) -> list[bool]:
        """The first videos kept without a folder, and whether each bears its title and its year."""
        films = (one.stem for one in self.root.iterdir() if one.suffix.lower() in VIDEO_EXTENSIONS and _has_listable_name(one.name))
        return [_WITH_ITS_YEAR_RE.search(stem) is not None for stem in islice(films, _NEIGHBOURS)]

    def _is_like(self, title: Title, folder: Path, *, by_habit: bool) -> bool:
        videos = self.videos_in(folder)
        has_seasons, has_episodes = bool(self.seasons_in(folder)), _tell_episodes(videos)
        if title.is_series:
            return has_seasons or has_episodes and not by_habit
        return bool(videos) and not has_seasons and not has_episodes

    def _is_tidy(self, name: str) -> bool:
        told = read_title(name, self.ignored)
        # "Some.Show.COMPLETE-TEAM": dots instead of spaces, whatever the words are.
        if not told.titles or " " not in name and name.count(".") > 1:
            return False
        bare, title = _IDENTIFIERS_RE.sub("", name), told.titles[-1]
        return same_title(bare, title) or same_title(bare, f"{title} {told.year}")

    def keeps_films_apart(self) -> bool:
        """Whether each film has a folder of its own here, as most of its neighbours do."""
        loose = sum(1 for one in self.root.iterdir() if one.suffix.lower() in VIDEO_EXTENSIONS and not _is_link(one))
        return len(self.folders) >= loose

    def season_name(self, season: int, show: Path | None, audio: str) -> str:
        """That of most of the other seasons of the show, else of the shows beside it, else in the language of the
        titles. Where seasons bear a mark for theirs, as "Season 1 (MULTI)", this one bears its own."""
        habit = habit_of(self.seasons_in(show)) if show else None
        if habit := habit or habit_around(map(self.seasons_in, self.folders[:_NEIGHBOURS])):
            return " ".join(filter(None, (habit.for_season(season), mark_with(habit.mark, audio))))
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
        target = there or show / self.season_name(title.season, own, title.audio)
        return target, target.is_dir()


def _folders_in(folder: Path) -> list[Path]:
    return sorted(
        (one for one in folder.iterdir() if _has_listable_name(one.name) and one.is_dir() and not is_path_within_backup_dir(one)),
        key=by_name,
    )


def _videos_in(folder: Path) -> list[str]:
    """Those straight in a folder, its trailers left out: both a film and a show have some."""
    try:
        return [
            one.name for one in folder.iterdir()
            if one.suffix.lower() in VIDEO_EXTENSIONS and _has_listable_name(one.name) and not BONUS_ENDING.search(one.stem)
        ]
    except OSError:
        return []


def _tell_episodes(videos: Sequence[str]) -> bool:
    return any(read_name(name).first is not None or _LIKE_EPISODES_RE.search(name) for name in videos)


def _seasons_in(show: Path, ignored: Sequence[str]) -> list[str]:
    """The names of the folders of its seasons, and of nothing else."""
    try:
        return [one.name for one in _folders_in(show) if is_season_folder(one.name, ignored)]
    except OSError:
        return []


def habit_of(seasons: Iterable[str], own: SeasonName | None = None) -> SeasonName | None:
    """How most of these seasons are written. The specials have a word of their own."""
    told = (read_season_name(name, as_model=True) for name in seasons if season_of_folder(name))
    return usual_name(filter(None, told), own)


def habit_around(shows: Iterable[Iterable[str]], own: SeasonName | None = None) -> SeasonName | None:
    """The same for the seasons of several shows: each show counts once, however many it has."""
    return usual_name(filter(None, (habit_of(seasons, own) for seasons in shows)), own)


class PutAway:
    """The shows that have a folder in the places of the media: of several that bear one name, the one somebody already
    has is the one meant."""

    def __init__(self, ignored: Sequence[str]):
        self._ignored = ignored
        # Read at the first question only: most titles are certain without it.
        self._folders = cache(self._read)

    def among(self, shows: Sequence[dict]) -> list[dict]:
        """Those of them with a folder that says their title and their year, and that holds seasons or episodes."""
        return [show for show in shows if show.get("year") and self._has(show)]

    def _has(self, show: dict) -> bool:
        title = Title(show["title"], show.get("original") or "", int(show["year"]), is_series=True, season=None)
        return any(
            told.year == title.year and title.is_alone_in(folder.name)
            and (_seasons_in(folder, self._ignored) or _tell_episodes(_videos_in(folder)))
            for folder, told in self._folders()
        )

    def _read(self) -> list[tuple[Path, TitleRead]]:
        found = []
        for root in _media_roots():
            try:
                found += [(folder, read_title(folder.name, self._ignored)) for folder in _folders_in(root)]
            except OSError as exc:
                logger.warning("[HOMES] Place not read: %r (%s)", str(root), exc)
        return [(folder, told) for folder, told in found if told.year]


def find_homes(
    roots: Mapping[str, str], titles: Sequence[Title], ignored: Sequence[str], language: str, *,
    here: str, new_series: str | None, new_films: str | None, libraries: Sequence[LibraryFolder] = (),
) -> list[Home | None]:
    """Where each of these titles goes: where it already has its folder, else in the place said for those of its kind,
    the one that looks most like it when none was. ``None`` when that place cannot be read. ``here``: the place the
    files are in. ``libraries``: what the media server reads, if it says so."""
    places: dict[str, _Place] = {}
    for key, root in roots.items():
        folder = _ensure_within_media_roots(root)
        try:
            if folder:
                places[key] = _Place(key, folder, ignored, language)
        except OSError as exc:
            logger.warning("[HOMES] Place not read: %r (%s)", root, exc)
    kinds = kinds_of({key: place.root for key, place in places.items()}, libraries)
    usual = {
        True: new_series or _usual(places, kinds, here, series=True),
        False: new_films or _usual(places, kinds, here, series=False),
    }
    return [_home(places, kinds, title, here, usual[title.is_series]) for title in titles]


def _is_read_for(kinds: Kinds, key: str, *, series: bool) -> bool:
    return kinds is not None and series in kinds.get(key, ())


def _is_kept_in(
    places: Mapping[str, _Place], kinds: Kinds, here: str, title: Title, others: Sequence[_Place],
) -> bool:
    """Whether a title that has its folder where the files are is put away there for good. ``others``: the other places
    that have it too."""
    if _is_read_for(kinds, here, series=title.is_series):
        return True
    if kinds is not None and not kinds.get(here):
        return False
    # Nothing says so but the folders themselves.
    by_habit = any(place.has_habits for place in places.values())
    try:
        own = places[here].count_kept(title, by_habit=by_habit)
        theirs = [one.count_kept(title, by_habit=by_habit) for one in others]
    except OSError:
        return False
    return 2 * own >= max(theirs) if theirs else own > 0


def _usual(places: Mapping[str, _Place], kinds: Kinds, here: str, *, series: bool) -> str:
    """The place where titles of a kind are kept: where the media server finds them, then as far as its folders tell.
    Rather another one than ``here``."""
    def likeness(key: str) -> tuple[bool, int, int, bool]:
        try:
            place = places[key]
            flat = place.count_flat_shows() if series else 0
            return _is_read_for(kinds, key, series=series), place.signs_of(series=series), flat, key != here
        except OSError:
            return False, 0, 0, False

    return max(places, key=likeness, default=here)


def _home(places: Mapping[str, _Place], kinds: Kinds, title: Title, here: str, new: str) -> Home | None:
    def strength_of(place: _Place) -> tuple[bool, ...]:
        return _is_read_for(kinds, place.key, series=title.is_series), *place.strength_of(title)

    arrival = places.get(here)
    others = [one for key, one in places.items() if key != here and one.has(title)]
    # Where files arrive, a folder may bear the very name of a title: it is still to be put away.
    is_kept_here = arrival is not None and arrival.has_its_own(title) and (
        here == new or _is_kept_in(places, kinds, here, title, others)
    )
    known = arrival if is_kept_here else max(others, key=strength_of, default=None)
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
