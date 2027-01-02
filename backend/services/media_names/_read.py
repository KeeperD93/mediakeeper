"""Read what the name of a file or of a folder tells: season, episodes, title and year."""
import re
import unicodedata
from collections.abc import Callable, Iterable, Sequence
from functools import lru_cache
from pathlib import PurePath
from typing import NamedTuple

from constants.media_names import (
    NAME_WORDS,
    OTHER_SEASON_WORDS,
    SPECIALS_FOLDERS,
    SURE_TAGS,
)
from constants.video_files import VIDEO_SUFFIXES
from services.duplicate_versions import read_episodes

# What is beside a video and named after it.
_BESIDE_SUFFIXES = frozenset({".srt", ".ass", ".ssa", ".vtt", ".sub", ".idx", ".sup", ".nfo", ".jpg", ".png"})
_FIRST_YEAR = 1900

_SEASON_WORDS = "|".join(sorted({words.season for words in NAME_WORDS.values()} | OTHER_SEASON_WORDS))
# "Folge 9", "Capítulo 14", "Episódio 3": the words ``read_episodes`` does not know.
_EPISODE_WORD_RE = re.compile(r"(?<!\w)(?:epis[oó]dio|folge|cap[ií]tulo)[ ._-]{0,3}(?P<number>\d{1,4})(?!\d)", re.IGNORECASE)
# "ShowE05": the capital tells it from the name.
_GLUED_RE = re.compile(r"(?<=[a-zà-ÿ])E(?P<number>\d{1,4})(?!\d)")
# "2nd Season", "3e saison", "2. Staffel": told by its rank. After an article, it is the title: "Friday the 13th Season 2".
_NO_ARTICLE = "".join(rf"(?<!\b{article}[ ._-])" for article in ("the", "le", "la", "les", "der", "die", "das", "el", "il", "a", "o"))
_RANKED = rf"(?:st|nd|rd|th|a|[drtv]a|er?|re|ère|[eè]me|nde|[ªº°.])[ ._-]{{1,3}}(?:{_SEASON_WORDS})(?!\w)"
_SEASON_RANK_RE = re.compile(rf"(?<!\w){_NO_ARTICLE}(?P<season>\d{{1,2}}){_RANKED}", re.IGNORECASE)
_SEASON_WORD_RE = re.compile(rf"(?<!\w)(?:{_SEASON_WORDS})[ ._-]{{0,3}}(?P<season>\d{{1,2}})(?!\d)", re.IGNORECASE)
_SEASON_LETTER_RE = re.compile(r"(?<![a-z0-9])s(?P<season>\d{1,2})(?![a-z0-9])", re.IGNORECASE)
# Where a title ends when the name goes on with its season or its episode.
_NUMBERED_RE = re.compile(
    rf"(?<![a-z0-9])(?:{_NO_ARTICLE}\d{{1,2}}{_RANKED}|"
    r"s\d{1,4}(?:[ ._-]{0,3}e\d{1,4}|(?![a-z0-9]))|\d{1,2}x\d{2,3}(?!\d)"
    rf"|(?:{_SEASON_WORDS}|[eé]p(?:isode)?|epis[oó]dio|folge|cap[ií]tulo)s?[ ._-]{{0,3}}\d|e\d{{2,4}}(?![a-z0-9]))",
    re.IGNORECASE,
)
# "Show - S01E02 - The Title", as somebody wrote it: what follows the number of a release is no title.
_TITLED_RE = re.compile(r"(?<![a-z0-9])(?:s\d{1,4}e\d{1,4}(?:[ -]?e\d{1,4})*|\d{1,2}x\d{2,3}) - (?P<title>.+)$", re.IGNORECASE)
_YEAR_RE = re.compile(r"(?<![a-z0-9])(?P<year>(?:19|20)\d{2})(?![a-z0-9])", re.IGNORECASE)
_SURE_RE = re.compile(rf"(?<![a-z0-9])(?:{'|'.join(SURE_TAGS)})(?![a-z0-9])", re.IGNORECASE)
_GROUPS_RE = re.compile(r"\[[^\[\]]{0,200}\]|\((?!(?:19|20)\d{2}\))[^()]{0,200}\)")
_SPACES_RE = re.compile(r"[\s._]+")
_EDGES = " -–—+&,([)]"

# Where a bare number can be the episode: "05 - Title", "Show - 05", "Show 05".
_BARE_PLACES = (
    re.compile(r"^()(\d{1,4})(?=\s?-\s|\.\s|$)"),
    re.compile(r"^(.*?\s-\s)(\d{1,4})(?=\s|$)"),
    re.compile(r"^(.*[\s_-])(\d{1,4})$"),
)
# Where a number can be nothing else, whatever the files around it: "[Team] Show - 12 [1080p]", "Show - 1101 VOSTFR",
# "Planet.2of6". A year is that of a film.
_EPISODE_NUMBER = r"(?P<number>(?!(?:19|20)\d{2}(?!\d))\d{1,4})(?:v\d)?"
_NUMBERED_SO = tuple(re.compile(one, re.IGNORECASE) for one in (
    rf"^\[[^\[\]]+\]\s*(?P<words>.+?\s-\s){_EPISODE_NUMBER}(?=[\s\[(]|$)",
    rf"^(?P<words>.+?\s-\s)(?=\d{{2}}){_EPISODE_NUMBER}\s(?:vost(?:fr|a)?|subfrench)(?![a-z0-9])",
    # "1 of 2", "3 of 3": the parts of a film.
    r"^(?P<words>.+?[\s._-])\(?(?P<number>\d{1,3})\s?(?:sur|of)\s?(?:[4-9]|\d{2,3})(?![a-z0-9])",
))


class Told(NamedTuple):
    """What a name says of its place in a series, ``None`` for what it leaves out."""
    season: int | None = None
    first: int | None = None
    last: int | None = None


class Bare(NamedTuple):
    """The bare numbers of a selection, and the words they all have before it: "Show - 05"."""
    words: str
    numbers: list[int]


class Title(NamedTuple):
    """The titles a name can bear, the one to look up first before the others."""
    titles: list[str]
    year: int | None


def stem_of(name: str) -> str:
    """The name without its extension: that of a file, never the end of "Mr. Robot"."""
    suffix = PurePath(name).suffix.lower()
    return name[: -len(suffix)] if suffix in VIDEO_SUFFIXES or suffix in _BESIDE_SUFFIXES else name


def _readable(name: str) -> str:
    # Some disks keep an accent apart from its letter.
    return unicodedata.normalize("NFC", stem_of(name))


def read_name(name: str) -> Told:
    """The season and the episodes the name of a file announces."""
    text = _readable(name)
    found = read_episodes(text)
    if found:
        season = found.season if found.season is not None else _season_in(text)
        return Told(season, found.first, found.last)
    match = _EPISODE_WORD_RE.search(text) or _GLUED_RE.search(text)
    if not match:
        return Told(_season_beside_a_number(text))
    number = int(match["number"])
    return Told(_season_in(text), number, number)


def read_episode_title(name: str) -> str:
    """The title an episode has in the name of its file, none in that of a release."""
    match = _TITLED_RE.search(_readable(name))
    if not match:
        return ""
    title = _GROUPS_RE.sub(" ", match["title"])
    sure = _SURE_RE.search(title)
    return " ".join((title[: sure.start()] if sure else title).split()).strip(_EDGES)


def read_numbered_so(name: str) -> tuple[str, int] | None:
    """The words before the number of an episode, and this number, where nothing else can be meant."""
    text = _readable(name)
    match = next(filter(None, (one.search(text) for one in _NUMBERED_SO)), None)
    return (match["words"], int(match["number"])) if match else None


def _find_season(text: str) -> re.Match[str] | None:
    return _SEASON_RANK_RE.search(text) or _SEASON_WORD_RE.search(text) or _SEASON_LETTER_RE.search(text)


def _season_in(text: str) -> int | None:
    match = _find_season(text)
    return int(match["season"]) if match else None


def _season_beside_a_number(text: str) -> int | None:
    """The season of "Show S2 - 05", whose bare number is read with those of its neighbours. The only number of "Show
    Second Season - 05" is that of its episode."""
    match = _find_season(text)
    if not match:
        return None
    rest = _GROUPS_RE.sub(" ", f"{text[: match.start()]} {text[match.end():]}").strip()
    return int(match["season"]) if any(place.match(rest) for place in _BARE_PLACES) else None


def _is_specials(text: str) -> bool:
    return text.strip().lower() in SPECIALS_FOLDERS


def season_of_folder(name: str) -> int | None:
    """The season a folder is for. A bare number can be the series: "24"."""
    text = _readable(name)
    if _is_specials(text):
        return 0
    found = _season_in(text)
    if found is not None:
        return found
    episodes = read_episodes(text)
    return episodes.season if episodes else None


def is_season_folder(name: str, ignored: Sequence[str]) -> bool:
    """Whether a folder names a season and nothing of the series it belongs to."""
    return season_of_folder(name) is not None and not read_title(name, ignored).titles


@lru_cache(maxsize=8)
def _ignored_re(words: tuple[str, ...]) -> re.Pattern[str] | None:
    """The words to ignore. Some are small expressions ("Customs?"): one that is not is read as it is."""
    parts = []
    for word in filter(None, words):
        try:
            re.compile(word)
            parts.append(word)
        except re.error:
            parts.append(re.escape(word))
    return re.compile(rf"(?<![a-z0-9])(?:{'|'.join(parts)})(?![a-z0-9])", re.IGNORECASE) if parts else None


def _tidy(text: str) -> str:
    return _SPACES_RE.sub(" ", text).strip(_EDGES)


def read_title(name: str, ignored: Iterable[str], this_year: int | None = None) -> Title:
    """The title a name bears and its year, none for "Season 2" or "Episode 10".

    The year of a film is the last one of its name, and never what the name starts with: "1917", "Dune.1984".
    Without one, a word to ignore can still be the title, as in "The Pack": the whole text comes first.
    """
    text = _GROUPS_RE.sub(" ", _readable(name))
    if _is_specials(text):
        return Title([], None)
    numbered = _NUMBERED_RE.search(text)
    if numbered:
        text = text[: numbered.start()]
    sure = _SURE_RE.search(text)
    if sure and _tidy(text[: sure.start()]):
        text = text[: sure.start()]
    years = [
        match for match in _YEAR_RE.finditer(text)
        if _tidy(text[: match.start()]) and _FIRST_YEAR <= int(match["year"]) <= (this_year or 9999)
    ]
    if years:
        return Title([_tidy(text[: years[-1].start()])], int(years[-1]["year"]))
    whole = _tidy(text)
    shorter = _without(whole, _ignored_re(tuple(ignored)))
    return Title(list(dict.fromkeys(filter(None, (whole, shorter)))), None)


def _without(text: str, ignored: re.Pattern[str] | None) -> str:
    """The text up to the first word to ignore that has a title before it."""
    for match in ignored.finditer(text) if ignored else ():
        if _tidy(text[: match.start()]):
            return _tidy(text[: match.start()])
    return text


def bare_episodes(names: Sequence[str], is_in_season: Callable[[int], bool]) -> Bare | None:
    """The episode of each file of a selection, from a bare number, or ``None``.

    It can as well belong to the title: all of them must have one at the same place, after the same words,
    each a different episode of the season. Alone, a file has no other to confirm it.
    """
    bare = [re.sub(r"\[[^\[\]]{0,200}\]|\([^()]{0,200}\)", " ", _readable(name)).strip() for name in names]
    for place in _BARE_PLACES:
        found = [place.match(name) for name in bare]
        if not found or not all(found) or len({match[1] for match in found if match}) != 1:
            continue
        numbers = [int(match[2]) for match in found if match]
        if len(set(numbers)) == len(numbers) and all(map(is_in_season, numbers)):
            return Bare(found[0][1] if found[0] else "", numbers)
    return None


def fill_bare_numbers(
    told: Sequence[Told], names: Sequence[str], is_episode: Callable[[int | None, int], bool],
) -> tuple[list[Told], set[int]]:
    """Complete the files that announce no episode with their bare number, season by season.

    Also gives the places of those alone in theirs: no other file confirms them.
    """
    filled, alone = list(told), set()
    for season in dict.fromkeys(one.season for one in told):
        silent = [i for i, one in enumerate(told) if one.season == season and one.first is None]
        bare = bare_episodes([names[i] for i in silent], lambda number, of=season: is_episode(of, number))
        for i, number in zip(silent, bare.numbers if bare else (), strict=False):
            filled[i] = Told(season, number, number)
        if len(silent) == 1:
            alone.add(silent[0])
    return filled, alone
