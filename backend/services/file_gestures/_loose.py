"""The subtitles of a video that do not bear its name: called by their language alone or by a part of its name, or kept
in a folder of their own, as many downloads have them."""
import logging
import re
import unicodedata
from collections import defaultdict
from collections.abc import Collection, Iterator, Sequence
from functools import lru_cache
from itertools import takewhile
from pathlib import Path
from typing import Final, NamedTuple

from constants.video_files import BONUS_ENDING, VIDEO_SUFFIXES
from services.media_manager._io import _is_link
from services.media_manager._paths import _media_roots
from services.media_names import Told, read_name, read_title, same_title
from services.opensubtitles._constants import _SUBTITLE_FILE_EXTENSIONS
from services.opensubtitles._external import (
    _FLAGS,
    _FORCED,
    _LANGUAGES,
    is_subtitle_of,
)
from services.opensubtitles._lang import short_lang

from ._beside import is_text

logger = logging.getLogger("mediakeeper.file_gestures")

_FOLDERS: Final[frozenset[str]] = frozenset({
    "sub", "subs", "subtitle", "subtitles", "sous-titre", "sous-titres", "sous titres", "srt", "untertitel", "subtitulos", "subtítulos",
})
# "es-419", "zh-Hans": what follows a language, as platforms write it.
_MARKS: Final[frozenset[str]] = frozenset(_LANGUAGES | _FLAGS | _FOLDERS | {"419", "hans", "hant", "latn", "cyrl"})
# What a player shows of a subtitle beside its language.
_KEPT_FLAGS: Final[tuple[str, ...]] = ("sdh", "cc", "hi", "commentary")
_SAME_CODE: Final[dict[str, str]] = {"français": "fr", "francais": "fr"}
# A short word at the head of a name is rather of a title: "No Time to Die", "La Haut".
_SURE_LENGTH = 4
_SPLIT_RE: Final[re.Pattern[str]] = re.compile(r"[\W_]+")
_EPISODE_RE: Final[re.Pattern[str]] = re.compile(r"s\d{1,4}(?:e\d{1,4})*|\d{1,2}x\d{2,3}|e\d{2,4}")
_RANK_RE: Final[re.Pattern[str]] = re.compile(r"\d{1,4}")
_SEQUEL_RE: Final[re.Pattern[str]] = re.compile(r"\d{1,2}")
# "Movie VI": the sixth one, when another word says the language. Alone, "vi" is Vietnamese.
_ROMAN: Final[frozenset[str]] = frozenset({"ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x"})


class _Subtitle(NamedTuple):
    path: Path
    # The folder it is in when it is one of a folder of subtitles, and whether it is in such a folder at all.
    around: str
    is_apart: bool


class _Name(NamedTuple):
    """What a name says."""
    words: tuple[str, ...]
    told: Told
    titles: list[str]
    title_words: frozenset[str]
    year: int | None


def _plain(word: str) -> str:
    """Without its accents: "La-haut" is "Là-haut"."""
    return "".join(one for one in unicodedata.normalize("NFKD", word) if not unicodedata.combining(one))


def _words(text: str) -> tuple[str, ...]:
    return tuple(one for one in _SPLIT_RE.split(unicodedata.normalize("NFC", text).lower()) if one)


# In a folder of thousands of films, each name is asked for many times.
@lru_cache(maxsize=20_000)
def _read(text: str) -> _Name:
    title = read_title(text, ())
    return _Name(_words(text), read_name(text), title.titles, frozenset(_plain(word) for one in title.titles for word in _words(one)), title.year)


def find_loose(videos: Collection[Path], taken: Collection[Path]) -> dict[Path, list[tuple[Path, str]]]:
    """For each of these videos, the subtitles around it that can only be its own, each with the end of the name it is
    to take after that of the video: ".fr.srt". ``taken``: the files that go somewhere already."""
    found: dict[Path, list[tuple[Path, str]]] = {}
    roots = _media_roots()
    for folder in {video.parent for video in videos}:
        try:
            inside = sorted(folder.iterdir())
            there = [one for one in inside if one.suffix.lower() in VIDEO_SUFFIXES and one.is_file()]
            named = {one.stem for one in there}
            subtitles = [one for one in _subtitles_in(inside) if one.path not in taken and is_text(one.path.name) and not _bears_one_of(named, one)]
        except OSError as exc:
            logger.warning("[FILES] Subtitles not looked for in %r (%s)", str(folder), exc)
            continue
        there = [one for one in there if not BONUS_ENDING.search(one.stem)]
        asked = [one for one in there if one in videos]
        mine = defaultdict(list)
        for one in subtitles:
            # In a place where files of all kinds arrive, "French.srt" is of nobody.
            if (owner := _owner_of(one, there, asked, takes_any=folder not in roots)) in videos:
                mine[owner].append(one)
        found |= {video: list(_name_all(video, _of_its_rank(_of_its_title(some, video), video), taken)) for video, some in mine.items()}
    return found


def _subtitles_in(inside: Sequence[Path]) -> Iterator[_Subtitle]:
    def is_one(path: Path) -> bool:
        return path.suffix.lower() in _SUBTITLE_FILE_EXTENSIONS and path.is_file() and not _is_link(path)

    def folders(some: Sequence[Path]) -> Iterator[Path]:
        return (one for one in some if one.is_dir() and not _is_link(one))

    yield from (_Subtitle(one, "", is_apart=False) for one in inside if is_one(one))
    for apart in folders(inside):
        if apart.name.lower() not in _FOLDERS:
            continue
        held = sorted(apart.iterdir())
        yield from (_Subtitle(one, "", is_apart=True) for one in held if is_one(one))
        for of_one in folders(held):
            yield from (_Subtitle(one, of_one.name, is_apart=True) for one in sorted(of_one.iterdir()) if is_one(one))


def _bears_one_of(named: Collection[str], one: _Subtitle) -> bool:
    """Whether a subtitle beside the videos bears the name of one of them: it goes with that one, and no other."""
    stem = one.path.stem
    return not one.is_apart and any(stem[:end] in named and is_subtitle_of(stem[:end], one.path) for end in range(1, len(stem) + 1))


def _tells_another(name: _Name, video: _Name) -> bool:
    """Whether a name is that of another episode, of a title of another year, or of the next film: "Movie 2"."""
    told, its = name.told, video.told
    if told.first is not None:
        return (told.first, told.last) != (its.first, its.last) or len({told.season, its.season} - {None}) > 1
    if video.title_words and video.title_words <= {_plain(word) for word in name.words}:
        more = {word for word in name.words if _plain(word) not in video.title_words}
        # Right after the title: "Movie.2.fr", and neither "2_Movie.fr" nor "Movie.DTS.5.1".
        after = name.words[max(i for i, word in enumerate(name.words) if _plain(word) in video.title_words) + 1 :][:1]
        if any(map(_SEQUEL_RE.fullmatch, after)) or more & _ROMAN and (more - _ROMAN) & _LANGUAGES:
            return True
    if name.year is None or video.year is None:
        return False
    # Another country may date the same title a year apart.
    is_same = any(same_title(one, other) for one in name.titles for other in video.titles)
    return abs(name.year - video.year) > (1 if is_same else 0)


def _says(name: _Name, video: _Name) -> bool:
    """Whether a name is that of a video, or a part of it, with a language perhaps: the same title and the same episode."""
    if _tells_another(name, video):
        return False
    known = {_plain(word) for word in video.words}
    own = [word for word in name.words if _plain(word) in known or name.told.first is not None and _EPISODE_RE.fullmatch(word)]
    if any(word not in _MARKS for word in name.words if word not in own):
        return False
    if name.told.first is None and not any(_plain(word) in video.title_words for word in own):
        # "French" in both says nothing.
        return False
    titles = _read(" ".join(own)).titles
    return not titles or any(same_title(one, other) for one in titles for other in video.titles)


def _is_bare(name: _Name) -> bool:
    """"2_French": a language, a rank, and no title."""
    return all(word in _MARKS or _RANK_RE.fullmatch(word) for word in name.words)


def _owner_of(one: _Subtitle, there: Sequence[Path], asked: Sequence[Path], *, takes_any: bool) -> Path | None:
    names = [_read(text) for text in (one.around, one.path.stem) if text]
    for name in names:
        # Those that are asked for first: most subtitles of a large folder are of none of them.
        if any(_says(name, _read(video.stem)) for video in asked):
            found = [video for video in there if _says(name, _read(video.stem))]
            return found[0] if len(found) == 1 else None
    if len(there) != 1 or any(_tells_another(name, _read(there[0].stem)) for name in names):
        return None
    return there[0] if one.is_apart or takes_any and _is_bare(names[-1]) else None


def _of_its_title(some: Sequence[_Subtitle], video: Path) -> Sequence[_Subtitle]:
    """When one of them bears the title of the video, those of another title are of another video."""
    its = _read(video.stem)

    def says(one: _Subtitle) -> bool:
        return any(_says(_read(text), its) for text in (one.around, one.path.stem) if text)

    if not any(map(says, some)):
        return some
    return [one for one in some if says(one) or _is_bare(_read(one.path.stem))]


def _of_its_rank(some: Sequence[_Subtitle], video: Path) -> Sequence[_Subtitle]:
    """Without those that are numbered as other episodes: "01", "02" and "03" beside the third one. With a language, a
    number is rather that of a track, "2_French", "3_English", but for "01.fr"."""
    its = _read(video.stem).told
    if its.first is None:
        return some
    # "102" is the second one of the first season.
    own = {its.first, (its.season or 1) * 100 + its.first}
    ranks: dict[tuple[str, ...], dict[Path, str]] = defaultdict(dict)
    for one in some:
        name = _read(one.path.stem)
        # One that is in the folder of its episode is of it, whatever its number.
        if one.around and _read(one.around).told.first is not None or not _is_bare(name):
            continue
        if rank := next((word for word in name.words if word.isdigit()), None):
            ranks[tuple(word for word in name.words if not word.isdigit())][one.path] = rank
    others = {
        path for language, told in ranks.items() for path, rank in told.items()
        if int(rank) not in own and (not language or any(one.startswith("0") for one in told.values()) and not own.isdisjoint(map(int, told.values())))
    }
    return [one for one in some if one.path not in others]


def _marks_of(text: str, video: Path) -> list[str]:
    """What its name says of it, as a player reads it: "fr", "forced". Nothing of a word that may be of the title."""
    name, its = _read(text), _read(video.stem)
    # After the whole name of the video, whatever it ends with: "Movie.2020.FR.en".
    is_whole = name.words[: len(its.words)] == its.words
    words = [word for word in name.words[len(its.words) if is_whole else 0 :] if not _SEQUEL_RE.fullmatch(word)]
    titles = [[_plain(word) for word in _words(one)] for one in its.titles]
    if is_whole or _is_bare(name) and not any(title and [_plain(word) for word in words[: len(title)]] == title for title in titles):
        # "French" beside "The French Test": a language, and no word of the title. "It.fr" beside "It" starts with it.
        rest = words
    else:
        rest = [word for word in words if _plain(word) not in its.title_words]
    # At the end of the name, or before anything else when the word is a whole one: "French (Canadian)".
    last = [*takewhile(_MARKS.__contains__, reversed(rest))][::-1]
    marks = last or [*takewhile(lambda word: word in _MARKS and (len(word) >= _SURE_LENGTH or _says(name, its)), rest)]
    told = [word for word in marks if word in _LANGUAGES and word not in _FLAGS]
    # "The.Italian.Job.en": the last one, the others being of the title. "pt-BR": the first one, and its country.
    is_first = _is_bare(name) or len(told) > 1 and len(told[-1]) == len(told[-2]) == 2
    language = _SAME_CODE.get(word := told[0 if is_first else -1], short_lang(word)) if told else None
    flags = ["forced"] if _FORCED.intersection(marks) else []
    return [*filter(None, [language]), *flags, *(flag for flag in _KEPT_FLAGS if flag in marks)]


def _name_all(video: Path, some: Sequence[_Subtitle], taken: Collection[Path]) -> Iterator[tuple[Path, str]]:
    """Two of one language are told apart by a number. Without a language, one that would take the name of another stays."""
    given = {
        one.stem[len(video.stem):].lower() for one in taken
        if one.parent == video.parent and one.stem.startswith(video.stem) and one.suffix.lower() in _SUBTITLE_FILE_EXTENSIONS
    }
    by_name: dict[tuple[Path, str], str | None] = {}
    # "French" comes before "French (Canadian)": it takes the plain name.
    for one in sorted(some, key=lambda one: len(_read(one.path.stem).words)):
        # The two files of one subtitle, ".idx" and ".sub", go by one name.
        key = one.path.parent, one.path.stem
        if key not in by_name:
            by_name[key] = end = _end_of(one, video, given)
            given |= {end.lower()} if end is not None else set()
        if (end := by_name[key]) is not None:
            yield one.path, end + one.path.suffix


def _end_of(one: _Subtitle, video: Path, given: Collection[str]) -> str | None:
    name = _read(one.path.stem)
    # "Subs/French/Movie.srt": its folder says it.
    marks = _marks_of(one.path.stem, video) or (_marks_of(one.around, video) if one.around and _is_bare(_read(one.around)) else [])
    if not marks and not _is_bare(name) and not _says(name, _read(video.stem)):
        # Words nobody knows, kept: "Latin American".
        marks = [one.path.stem]
    end = "".join(f".{mark}" for mark in marks)
    if end.lower() not in given:
        return end
    return next((more for rank in range(2, 100) if (more := f"{end}.{rank}").lower() not in given), None) if marks else None


__all__ = ["find_loose"]
