"""Sort a selection of files by title, as far as their names and those of their folders tell."""
import re
from collections import Counter, defaultdict
from collections.abc import Collection, Iterable, Mapping, Sequence
from typing import NamedTuple

from constants.video_files import AMBIENCE_FOLDERS, BONUS_ENDING, BONUS_FOLDERS

from ._extras import extra_of
from ._read import (
    Title,
    Told,
    bare_episodes,
    is_season_folder,
    read_name,
    read_numbered_so,
    read_title,
    season_of_folder,
    stem_of,
)

_NO_TITLE = Title([], None)
_DATE_RE = re.compile(r"(?<!\d)((?:19|20)\d{2})[ ._-](0[1-9]|1[0-2])[ ._-](0[1-9]|[12]\d|3[01])(?!\d)")


def simple_title(text: str) -> str:
    """A title without its signs nor its capitals."""
    return "".join(filter(str.isalnum, text.casefold()))


class Place(NamedTuple):
    """Where a file is: the folder of the media, those below it, the outermost first, and its name."""
    root: str
    folders: tuple[str, ...]
    name: str

    @property
    def folder(self) -> tuple[str, ...]:
        return self.root, *self.folders

    @property
    def is_bonus(self) -> bool:
        """Whether the file is an extra of a film or of a show, and none itself."""
        return bool(BONUS_ENDING.search(stem_of(self.name))) or any(
            # Straight in a place of the media, "Shorts" can be the folder of short films.
            folder.lower() in (BONUS_FOLDERS if depth else AMBIENCE_FOLDERS) and not self._is_title(depth)
            for depth, folder in enumerate(self.folders)
        )

    def _is_title(self, depth: int) -> bool:
        """Whether a folder is that of a film or of a show of this very name, as "Extras": this file says so, with its
        episode or its year, and no folder around is that of a title."""
        told = read_title(self.name, ())
        if told.year is None and read_name(self.name).first is None:
            return False
        is_named_so = simple_title(self.folders[depth]) in map(simple_title, told.titles)
        return is_named_so and not any(read_title(one, ()).year for one in self.folders[:depth])


class Clue(NamedTuple):
    """What the name of a file and its folders tell."""
    told: Told
    # The season its folder is for, and whether that folder is for nothing else, unlike that of a whole series.
    folder_season: int | None
    in_season_folder: bool
    # The day it was aired.
    date: str | None
    is_series: bool


class Group(NamedTuple):
    """The files of one title, by their place in the selection."""
    is_series: bool
    # What to look up, the likeliest first.
    titles: list[Title]
    members: list[int]
    # The title each of them bears itself, where that of their folder is the one looked up.
    own: dict[int, Title]
    is_bonus: bool = False


class _Folders(NamedTuple):
    season: int | None
    title: Title
    # How many of the folders lead to the one that bears the title, and whether seasons have theirs inside.
    depth: int
    has_seasons: bool


def _read_folders(folders: Sequence[str], ignored: Sequence[str]) -> _Folders:
    season, has_seasons = None, False
    for depth in range(len(folders), 0, -1):
        name = folders[depth - 1]
        # Below another folder, a short number is a season: alone, it can be the series, as "24".
        is_number = depth > 1 and re.fullmatch(r"\d{1,2}", name)
        if is_number or is_season_folder(name, ignored):
            season = (int(name) if is_number else season_of_folder(name)) if season is None else season
            has_seasons = True
            continue
        title = read_title(name, ignored)
        if title.titles:
            return _Folders(season_of_folder(name) if season is None else season, title, depth, has_seasons)
    return _Folders(season, _NO_TITLE, 0, has_seasons)


def _read_bare(places: Sequence[Place], clues: list[Clue]) -> dict[int, str]:
    """Complete the files that tell a bare number only, folder by folder, and give the words before it: "Show - 05"."""
    found: dict[int, str] = {}
    silent_in = defaultdict(list)
    for i, (place, clue) in enumerate(zip(places, clues, strict=True)):
        if clue.told.first is None and not clue.date:
            silent_in[place.folder].append(i)
    for silent in silent_in.values():
        names = [places[i].name for i in silent]
        bare = bare_episodes(names, lambda _: True)
        # "Rocky 2" and "Rocky 3" are films: an episode is written "02", or is in the folder of a season.
        if bare and (clues[silent[0]].is_series or any(re.search(r"(?<!\d)0\d", name) for name in names)):
            for i, number in zip(silent, bare.numbers, strict=True):
                found[i] = bare.words
                # Alone, no other confirms that it is one: looked at again once the season is known.
                told = clues[i].told._replace(first=number, last=number) if len(silent) > 1 else clues[i].told
                clues[i] = clues[i]._replace(is_series=True, told=told)
            continue
        # A file of another kind beside them, as their opening, and no place is that of the number of them all.
        for i in silent:
            if told_so := read_numbered_so(places[i].name):
                found[i], number = told_so
                clues[i] = clues[i]._replace(is_series=True, told=clues[i].told._replace(first=number, last=number))
    return found


def _says_nothing(name: str, folder: str) -> bool:
    """Whether the name of a file is scrambled, or tells no more than its folder."""
    words = [set(re.findall(r"\w+", stem_of(one).casefold().replace("_", " "))) for one in (name, folder)]
    return len(words[0]) <= 1 or words[0] <= words[1]


def _read_clues(
    places: Sequence[Place], folders: Mapping[tuple[str, ...], _Folders], is_series: bool | None,
) -> tuple[list[Clue], set[int]]:
    """What each file tells, and those whose folder tells it in their stead."""
    clues, by_their_folder = [], set()
    how_many = Counter(place.folder for place in places)
    for i, place in enumerate(places):
        told, day, above = read_name(place.name), _DATE_RE.search(stem_of(place.name)), folders[place.folders]
        if told.first is None and not day and place.folders and how_many[place.folder] == 1:
            # "Show.S01E05.1080p/a8f3c2.mkv": the only file of a folder that says it all.
            said = read_name(place.folders[-1])
            # That of a whole season tells nothing of one file, nor is "Show - Making of" the episode.
            if said.first is not None and (said.last or said.first) - said.first <= 1 and _says_nothing(place.name, place.folders[-1]):
                told = said
                by_their_folder.add(i)
        looks_so = told.first is not None or above.season is not None or day is not None
        clues.append(Clue(told, above.season, above.has_seasons, "-".join(day.groups()) if day else None, looks_so if is_series is None else is_series))
    return clues, by_their_folder


def read_places(
    places: Sequence[Place], ignored: Sequence[str], is_series: bool | None,
    neighbours: Mapping[tuple[str, ...], Collection[str]] | None = None,
) -> tuple[list[Clue], list[Group]]:
    """What each file tells, and the files sorted by title. ``is_series`` is what the page says of them, if anything,
    ``neighbours`` the names of the files beside them, by folder."""
    beside = defaultdict(set)
    for folder, names in (neighbours or {}).items():
        beside[folder].update(map(stem_of, names))
    for place in places:
        beside[place.folder].add(stem_of(place.name))
    folders = {folder: _read_folders(folder, ignored) for folder in dict.fromkeys(place.folders for place in places)}
    clues, by_their_folder = _read_clues(places, folders, is_series)
    bare = {} if is_series is False else _read_bare(places, clues)

    groups: dict[tuple, Group] = {}
    for i, (place, clue) in enumerate(zip(places, clues, strict=True)):
        above = folders[place.folders]
        if place.is_bonus or extra_of(stem_of(place.name), beside[place.folder]):
            groups.setdefault(("bonus",), Group(False, [], [], {}, is_bonus=True)).members.append(i)
            continue
        if i in by_their_folder:
            own = _NO_TITLE
        elif i in bare:
            own = read_title(bare[i], ignored)
        elif clue.is_series and clue.date:
            own = read_title(_DATE_RE.split(stem_of(place.name))[0], ignored)
        elif clue.is_series and clue.told.first is None:
            own = _NO_TITLE  # "Pilot.mkv" in the folder of a season: the title of the episode, not of the series
        else:
            own = read_title(place.name, ignored)
        by_folder = above.title.titles and (not own.titles or clue.is_series and above.has_seasons)
        key = (clue.is_series, place.folder[: above.depth + 1] if by_folder else _key(own.titles), None if clue.is_series else own.year)
        group = groups.setdefault(key, Group(clue.is_series, _in_order(own, above, clue.is_series), [], {}))
        group.members.append(i)
        if by_folder and own.titles:
            group.own[i] = own
    return clues, list(groups.values())


def _key(titles: Iterable[str]) -> str:
    return next(iter(titles), "").casefold()


def _in_order(own: Title, above: _Folders, is_series: bool) -> list[Title]:
    """What to look up, the likeliest first. A folder can be for anything: "Action" is no title beside that of the file."""
    if not own.titles or not above.title.titles:
        return [title for title in (own, above.title) if title.titles]
    # "Show - 01" in "Show the Long Name": the folder says the same, and more of it.
    says_more = above.title.titles[0].casefold().startswith(f"{own.titles[0].casefold()} ")
    is_precise = is_series and (above.has_seasons or says_more) or above.title.year is not None and own.year is None
    return [above.title, own] if is_precise else [own]
