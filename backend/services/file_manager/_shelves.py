"""The folders some keep their titles in, between a place and them: by letter, by year, by genre, by collection."""
import re
import unicodedata
from collections.abc import Callable, Collection, Sequence
from functools import cached_property
from pathlib import Path
from threading import Lock
from typing import NamedTuple

from cachetools import TTLCache

from constants.video_files import BONUS_FOLDERS, LISTED_SUFFIXES, VIDEO_SUFFIXES
from services.media_names import is_season_folder, read_title, same_title, stem_of

from ._folders import (
    WITH_ITS_YEAR_RE,
    folders_in,
    is_tidy,
    seasons_in,
    split_season,
    videos_in,
)

_LETTERS_RE = re.compile(r"([^\W\d_])(?:\s*[-–]\s*([^\W\d_]))?")
_YEARS_RE = re.compile(r"((?:19|20)\d{2})(?:\s*[-–]\s*((?:19|20)\d{2}))?")
_DECADE_RE = re.compile(r"((?:19|20)\d)0'?s")
# "0-9" and "#": the titles that start by a number.
_NUMBERS_RE = re.compile(r"0(?:\s*[-–]\s*9)?|123|#")
_NUMBERS = "0-9"
# Some keep "The Show" with the titles in S.
_ARTICLE_RE = re.compile(r"(?:(?:the|an?|les?|la|une?|der|das|el|los|las|il|lo)\s+|l['’]\s*)(?=\w)", re.IGNORECASE)


_ENDS_WITH_NUMBER_RE = re.compile(r"(?:\s-)?\s\d{1,4}$")
# What the folder of a film or of a show may hold beside it.
_OF_A_FILM = BONUS_FOLDERS | {"making of", "featurette", "subs", "subtitles"}
# How many videos of a folder tell whose it is.
_LOOKED_INTO = 3
_KNOWN: TTLCache[tuple[str, int, tuple[str, ...]], "Shelf | None"] = TTLCache(maxsize=20_000, ttl=60)
_KNOWN_LOCK = Lock()


class Span(NamedTuple):
    """The titles a shelf takes: of these years, or that start by one of these letters."""
    of_years: bool
    first: str
    last: str

    def takes(self, mark: str | None) -> bool:
        return mark is not None and self.first <= mark <= self.last


class Shelf(NamedTuple):
    folder: Path
    span: Span | None
    # The folders of titles it holds, and the films it holds without any.
    titles: list[Path]
    films: list[str]


def _letter_of(text: str) -> str | None:
    letters = (one for one in unicodedata.normalize("NFKD", text).casefold() if one.isalnum())
    return next(letters, None)


def _span_of(name: str) -> Span | None:
    if _NUMBERS_RE.fullmatch(name):
        return Span(False, "0", "9")
    if told := _DECADE_RE.fullmatch(name):
        return Span(True, f"{told[1]}0", f"{told[1]}9")
    if told := _YEARS_RE.fullmatch(name):
        return Span(True, told[1], told[2] or told[1])
    if told := _LETTERS_RE.fullmatch(name):
        first, last = _letter_of(told[1]), _letter_of(told[2] or told[1])
        return Span(False, first, last) if first and last else None
    return None


def _mark_of(name: str, year: int | None, *, of_years: bool, skips_article: bool = False) -> str | None:
    """What its shelf is known by."""
    if of_years:
        return str(year) if year else None
    return _letter_of(_ARTICLE_RE.sub("", name, count=1) if skips_article else name)


def _is_of_a_title(folder: Path, ignored: Sequence[str]) -> bool:
    """Whether a folder is that of a title, and not of a part of one: its year, its seasons, or videos that bear its name."""
    if WITH_ITS_YEAR_RE.search(folder.name) or seasons_in(folder, ignored):
        return True
    own = read_title(folder.name, ignored).titles
    # "Show - 001" without its number too: nothing tells it from the title.
    names = [text for name in videos_in(folder)[:_LOOKED_INTO] for text in (stem_of(name), _ENDS_WITH_NUMBER_RE.sub("", stem_of(name)))]
    return any(same_title(one, other) for name in names for one in read_title(name, ignored).titles for other in own)


def _shelf_of(folder: Path, ignored: Sequence[str]) -> Shelf | None:
    """The same, kept a little while: a place may have thousands of folders, and each is opened to know."""
    try:
        key = str(folder), folder.stat().st_mtime_ns, tuple(ignored)
    except OSError:
        return None
    with _KNOWN_LOCK:
        if key in _KNOWN:
            return _KNOWN[key]
    shelf = _read_shelf(folder, ignored)
    with _KNOWN_LOCK:
        _KNOWN[key] = shelf
    return shelf


def _read_shelf(folder: Path, ignored: Sequence[str]) -> Shelf | None:
    """A folder as a shelf, unless it is that of a title. Its name tells, or what it holds: several titles, which bear
    their year or hold their seasons. A title that has its seasons or its video straight in its folder is none."""
    span = _span_of(folder.name)
    if span is None and (WITH_ITS_YEAR_RE.search(folder.name) or not is_tidy(folder.name, ignored)):
        return None
    try:
        inside = [one for one in folders_in(folder) if one.name.lower() not in _OF_A_FILM]
        holds_its_disc = any(one.suffix.lower() in VIDEO_SUFFIXES - LISTED_SUFFIXES and same_title(one.stem, folder.name) for one in folder.iterdir())
    except OSError:
        return None
    if holds_its_disc:
        # "2012/2012.iso": the page does not list it, and it is a film all the same.
        return None
    if any(is_season_folder(one.name, ignored) for one in inside):
        return None
    films = videos_in(folder)
    names = [*(one.name for one in inside), *map(stem_of, films)]
    if span and not names:
        return Shelf(folder, span, [], [])
    if span:
        told = [read_title(name, ignored) for name in names]
        # "M" and "1917" are films too.
        if all(same_title(title, folder.name) for one in told for title in one.titles):
            return None
        sure = sum(1 for one in told if any(
            span.takes(_mark_of(title, one.year, of_years=span.of_years, skips_article=skips)) for title in one.titles for skips in (False, True)
        ))
    else:
        dated = [read_title(name, ignored).titles for name in map(stem_of, films) if WITH_ITS_YEAR_RE.search(name)]
        # Two cuts of one film are no shelf.
        if films and len({titles[-1].casefold() for titles in dated if titles}) < 2:
            return None
        sure = len(dated) + sum(1 for one in inside if is_tidy(one.name, ignored) and _is_of_a_title(one, ignored))
    if 2 * sure <= len(names):
        return None
    return Shelf(folder, span, [one for one in inside if is_tidy(one.name, ignored) or split_season(one.name, ignored)], films)


class Shelves:
    """Those of a place, and the one where a title goes."""

    def __init__(self, root: Path, ignored: Sequence[str], places: Collection[Path] = ()):
        """``places``: those of the media. One that is in this one is not a shelf of it."""
        self._root = root
        top = folders_in(root)
        around = {*places, *(above for place in places for above in place.parents)}
        self.all = [shelf for shelf in (_shelf_of(one, ignored) for one in top if one not in around) if shelf]
        here = {one.folder for one in self.all}
        self.beside = [one for one in top if one not in here]

    @property
    def titles(self) -> list[Path]:
        """Every folder of a title of the place, on a shelf or beside them."""
        return [*self.beside, *(one for shelf in self.all for one in shelf.titles)]

    @property
    def films(self) -> list[str]:
        return [one for shelf in self.all for one in shelf.films]

    @cached_property
    def _cut(self) -> list[tuple[Shelf, Span]]:
        """Those by letter, or those by year, as most are, if that is how titles are kept here."""
        cut = [(one, one.span) for one in self.all if one.span]
        on_them = sum(len(one.titles) + len(one.films) for one, _ in cut)
        # Empty, one of them alone tells nothing.
        if on_them < len(self.beside) or not on_them and len(cut) < 2:
            return []
        of_years = 2 * sum(span.of_years for _, span in cut) > len(cut)
        return [(one, span) for one, span in cut if span.of_years == of_years]

    @cached_property
    def _skips_articles(self) -> bool:
        """Whether most titles that start by an article are on the shelf of the word after it."""
        return sum(
            span.takes(_mark_of(name, None, of_years=False, skips_article=True)) - span.takes(_letter_of(name))
            for shelf, span in self._cut for name in (*(one.name for one in shelf.titles), *shelf.films) if _ARTICLE_RE.match(name)
        ) > 0

    def of_film(self, is_it: Callable[[str], bool]) -> Path | None:
        """The one that holds this film without a folder."""
        return next((one.folder for one in self.all if any(map(is_it, one.films))), None)

    def for_new(self, name: str, year: int | None) -> Path:
        """Where a title that has no folder yet goes: on the shelf of its letter or of its year, one of its own if need
        be. Nothing tells its genre: that one goes beside the shelves."""
        if not self._cut:
            return self._root
        of_years = self._cut[0][1].of_years
        mark = _mark_of(name, year, of_years=of_years, skips_article=not of_years and self._skips_articles)
        if there := next((one.folder for one, span in self._cut if span.takes(mark)), None):
            return there
        # Where the next one starts is not told by "A-F", nor by "1990s".
        singles = [one.folder.name for one, span in self._cut if span.first == span.last]
        if not mark or not singles or not mark.isascii():
            return self._root
        if mark.isdigit() and not of_years:
            return self._root / _NUMBERS
        return self._root / (mark if singles[0].islower() else mark.upper())
