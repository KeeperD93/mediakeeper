"""Where a title belongs in the media: in the folder it has, or in one made in a place and named as its neighbours."""
import logging
from collections.abc import Collection, Iterable, Mapping, Sequence
from functools import cache, cached_property, partial
from itertools import chain, islice
from pathlib import Path
from typing import NamedTuple

from pydantic import BaseModel

from services.emby.library import LibraryFolder
from services.media_manager._io import _is_link
from services.media_manager._paths import (
    VIDEO_EXTENSIONS,
    _ensure_within_media_roots,
    _media_roots,
)
from services.media_manager.files import _has_listable_name
from services.media_manager.naming import build_movie_name, build_series_folder_name
from services.media_names import (
    SeasonName,
    Told,
    mark_with,
    read_name,
    read_season_name,
    read_title,
    same_title,
    season_folder_name,
    season_of_folder,
    stem_of,
    usual_name,
)
from services.media_names import Title as TitleRead

from ._folders import (
    IDENTIFIERS_RE,
    NEIGHBOURS,
    WITH_ITS_YEAR_RE,
    folders_in,
    is_tidy,
    seasons_in,
    split_season,
    tell_bare_episodes,
    tell_episodes,
    videos_in,
)
from ._libraries import kinds_of
from ._shelves import Shelves

logger = logging.getLogger("mediakeeper.file_manager")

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
    # The key of the place it goes to when it has no folder yet, if it was said.
    place: str | None = None

    def is_named(self, words: str) -> bool:
        return same_title(words, self.title) or same_title(words, self.original)

    def is_alone_in(self, name: str) -> bool:
        """Whether a name says the title, its year, and nothing else: a release says more."""
        bare = IDENTIFIERS_RE.sub("", name)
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

    def __init__(self, key: str, root: Path, places: Collection[Path], ignored: Sequence[str], language: str):
        self.key, self.root, self.ignored, self.language = key, root, ignored, language
        self.shelves = Shelves(root, ignored, places)
        self.folders = self.shelves.titles
        # The first ones, that tell how things are done here.
        self._some = self.folders[:NEIGHBOURS]
        self._read = [(one, read_title(one.name, ignored), season_of_folder(one.name)) for one in self.folders]
        # Looked into once, however many titles ask for it.
        self.seasons_in = cache(partial(seasons_in, ignored=ignored))
        self.videos_in = cache(videos_in)

    @cached_property
    def has_habits(self) -> bool:
        """Whether one of its first folders is that of a show that has some for its seasons."""
        return any(map(self.seasons_in, self._some))

    def folder_of(self, title: Title, season: int | None = None) -> Path | None:
        """The one this title has, or this season of it: of two of one name, that of its year, and never a release's
        when there is another."""
        found = [
            (folder, told.year) for folder, told, number in self._read
            if number == season and any(map(title.is_named, told.titles)) and not self._is_of_the_other(title, folder)
        ]
        exact = [folder for folder, year in found if year == title.year]
        unsaid = [folder for folder, year in found if year is None or title.year is None]
        either = exact + unsaid or self._in_parts(title, season)
        return next(iter([one for one in either if title.is_alone_in(one.name)] or either), None)

    def _in_parts(self, title: Title, season: int | None) -> list[Path]:
        """"Show", which holds "First Arc (2005)" and "Second Arc (2007)": a show in parts, and no shelf of several titles."""
        if season is not None or not title.is_series:
            return []
        return [
            shelf.folder for shelf in self.shelves.all if shelf.span is None and title.is_alone_in(shelf.folder.name)
            and not any(self.seasons_in(one) or any(map(title.is_named, read_title(one.name, self.ignored).titles)) for one in shelf.titles)
        ]

    def _is_of_the_other(self, title: Title, folder: Path) -> bool:
        """A film and a show can bear one title: whether a folder of this name is that of the other one."""
        videos = self.videos_in(folder)
        if self.seasons_in(folder) or tell_episodes(videos):
            return not title.is_series
        return title.is_series and any(
            title.is_named(text) for name in videos for text in read_title(name, self.ignored).titles
        )

    def _is_film(self, title: Title, name: str) -> bool:
        told = read_title(name, self.ignored)
        return told.year in {None, title.year} and any(map(title.is_named, told.titles))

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
        shows = sum(1 for one in self._some if self.seasons_in(one))
        if series:
            return shows
        videos = (self.videos_in(one) for one in self._some if WITH_ITS_YEAR_RE.search(one.name))
        return sum(self._loose_films) + sum(1 for names in videos if names and not tell_episodes(names)) - shows

    def count_flat_shows(self) -> int:
        """How many of its first folders hold episodes straight in them, under the name of a title and no more. Downloads
        can have some too: it only tells places apart where no show has folders for its seasons."""
        return sum(1 for one in self._tidy if tell_episodes(self.videos_in(one)))

    def count_kept(self, title: Title, *, by_habit: bool) -> int:
        """How many titles of this kind are put away here beside this one. None where files only go through: most of what
        such a place holds bears the name of a release, which says more than a title. ``by_habit``: a show is known by
        the folders of its seasons, and by its episodes alone where no place has any."""
        own, tidy, loose = self.folder_of(title), self._tidy, self._loose_films
        if 2 * (sum(loose) + len(tidy)) < len(loose) + len(self._some):
            return 0
        alike = sum(1 for one in tidy if one != own and self._is_like(title, one, by_habit=by_habit))
        return alike if title.is_series else alike + sum(loose)

    @cached_property
    def _tidy(self) -> list[Path]:
        """Those of its first folders that bear the name of a title, and no more."""
        return [one for one in self._some if is_tidy(one.name, self.ignored)]

    @cached_property
    def _loose_films(self) -> list[bool]:
        """The first videos kept without a folder, and whether each bears its title and its year."""
        films = (one.name for one in self.root.iterdir() if one.suffix.lower() in VIDEO_EXTENSIONS and _has_listable_name(one.name))
        some = islice(chain(films, self.shelves.films), NEIGHBOURS)
        return [WITH_ITS_YEAR_RE.search(stem_of(name)) is not None for name in some]

    def _is_like(self, title: Title, folder: Path, *, by_habit: bool) -> bool:
        videos = self.videos_in(folder)
        has_seasons, has_episodes = bool(self.seasons_in(folder)), tell_episodes(videos)
        if title.is_series:
            return has_seasons or has_episodes and not by_habit
        return bool(videos) and not has_seasons and not has_episodes

    @cached_property
    def _loose_films_here(self) -> int:
        """How many videos stand straight in the place."""
        return sum(1 for one in self.root.iterdir() if one.suffix.lower() in VIDEO_EXTENSIONS and not _is_link(one))

    @property
    def keeps_films_apart(self) -> bool:
        """Whether each film has a folder of its own here, as most of its neighbours do."""
        return len(self.folders) >= self._loose_films_here + len(self.shelves.films)

    def season_name(self, season: int, show: Path | None, audio: str) -> str:
        """That of most of the other seasons of the show, else of the shows beside it, else in the language of the
        titles. Where seasons bear a mark for theirs, as "Season 1 (MULTI)", this one bears its own."""
        habit = habit_of(self.seasons_in(show)) if show else None
        if habit := habit or habit_around(map(self.seasons_in, self._some)):
            return " ".join(filter(None, (habit.for_season(season), mark_with(habit.mark, audio))))
        return season_folder_name(season, self.language)

    def _season_beside(self, title: Title) -> Path | None:
        """"Show S03", where "Show S01" and "Show S02" stand side by side."""
        for folder, told, number in self._read:
            if number and title.season and any(map(title.is_named, told.titles)) and (said := split_season(folder.name, self.ignored)):
                habit = read_season_name(said[1], as_model=True)
                return folder.with_name(said[0] + habit.for_season(title.season)) if habit else None
        return None

    def _keeps_it_flat(self, show: Path, season: int) -> bool:
        """Whether the episodes of a show stand straight in its folder: those of this season, which is the first
        when they tell none as "Show - 01", or any where no show has folders for its seasons."""
        videos = [] if self.seasons_in(show) else self.videos_in(show)
        told = {read_name(one).season for one in videos}
        tells = tell_episodes(videos) or tell_bare_episodes(videos)
        return season in told or tells and (season == 1 and None in told or not self.has_habits)

    def home_of(self, title: Title, *, is_here: bool) -> tuple[Path, bool]:
        """The folder of a title, and whether it is there. ``is_here``: its files are in this place already."""
        own = self.folder_of(title)
        if not title.is_series:
            if own is None and not self.keeps_films_apart:
                # Seen in the only folder of a place whose films are side by side, it is the very one to put away.
                is_waiting = is_here and len(self.shelves.all) == 1 and bool(self._loose_films_here)
                there = None if is_waiting else self.shelves.of_film(partial(self._is_film, title))
                shelf = there or self.shelves.for_new(title.title, title.year)
                return shelf, shelf.is_dir()
            target = own or self.shelves.for_new(title.title, title.year) / build_movie_name(title.title, str(title.year or ""))
            return target, target.is_dir()
        # Some keep "Show S01" and "Show S02" side by side, without a folder for the show.
        flat = None if title.season is None else self.folder_of(title, title.season)
        if flat and not own:
            return flat, True
        if not own and (beside := self._season_beside(title)):
            return beside, False
        show = own or self.shelves.for_new(title.title, title.year) / build_series_folder_name(title.title, str(title.year or ""))
        if title.season is None:
            return show, show.is_dir()
        seasons = folders_in(show) if own else []
        there = next((one for one in seasons if season_of_folder(one.name) == title.season), None)
        if own and not there and self._keeps_it_flat(own, title.season):
            return own, True
        target = there or show / self.season_name(title.season, own, title.audio)
        return target, target.is_dir()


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
        return [show for show in shows if self._of(show)]

    def holds(self, show: dict, episodes: Collection[Told]) -> bool:
        """Whether one of these episodes is in the folder of the show, or in that of its season."""
        there = {
            (season_of_folder(place.name) if told.season is None else told.season, told.first)
            for folder in self._of(show) for place in (folder, *self._seasons_of(folder)) for told in map(read_name, videos_in(place))
        }
        # Without a season, it is counted from the first one.
        return any((1 if one.season is None else one.season, one.first) in there for one in episodes if one.first is not None)

    def _of(self, show: dict) -> list[Path]:
        if not show.get("year"):
            return []
        title = Title(show["title"], show.get("original") or "", int(show["year"]), is_series=True, season=None)
        return [
            folder for folder, told in self._folders() if told.year == title.year and title.is_alone_in(folder.name)
            and (seasons_in(folder, self._ignored) or tell_episodes(videos_in(folder)))
        ]

    def _seasons_of(self, show: Path) -> list[Path]:
        return [show / name for name in seasons_in(show, self._ignored)]

    def _read(self) -> list[tuple[Path, TitleRead]]:
        found = []
        for root in _media_roots():
            try:
                titles = Shelves(root, self._ignored).titles
                found += [(folder, read_title(folder.name, self._ignored)) for folder in titles]
            except OSError as exc:
                logger.warning("[HOMES] Place not read: %r (%s)", str(root), exc)
        return [(folder, told) for folder, told in found if told.year]


def find_homes(
    roots: Mapping[str, str], titles: Sequence[Title], ignored: Sequence[str], language: str, *,
    here: str, libraries: Sequence[LibraryFolder] = (),
) -> list[Home | None]:
    """Where each of these titles goes: where it already has its folder, else in the place said for it, the one that
    looks most like its kind when none was. ``None`` when that place cannot be read. ``here``: the place the
    files are in. ``libraries``: what the media server reads, if it says so."""
    places: dict[str, _Place] = {}
    folders = {key: folder for key, root in roots.items() if (folder := _ensure_within_media_roots(root))}
    for key, folder in folders.items():
        try:
            places[key] = _Place(key, folder, folders.values(), ignored, language)
        except OSError as exc:
            logger.warning("[HOMES] Place not read: %r (%s)", str(folder), exc)
    kinds = kinds_of({key: place.root for key, place in places.items()}, libraries)
    usual = {
        is_series: _usual(places, kinds, here, series=is_series)
        for is_series in {title.is_series for title in titles if not title.place}
    }
    return [_home(places, kinds, title, here, title.place or usual[title.is_series]) for title in titles]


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
    def likeness(key: str) -> tuple[bool, int, int, int, bool]:
        try:
            place = places[key]
            flat = place.count_flat_shows() if series else 0
            # Of two that hold none of this kind, rather the one that is empty than that of the other kind.
            other_kind = max(0, place.signs_of(series=not series))
            return _is_read_for(kinds, key, series=series), place.signs_of(series=series), flat, -other_kind, key != here
        except OSError:
            return False, 0, 0, 0, False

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
        folder, is_there = place.home_of(title, is_here=place is arrival)
    except OSError as exc:
        logger.warning("[HOMES] Not read: %r (%s)", place.root, exc)
        return None
    inside = folder.relative_to(place.root).as_posix()
    return Home(
        place=place.key, folder=str(folder), inside="" if inside == "." else inside, is_there=is_there, is_known=known is not None,
    )
