"""The subtitles of a video that do not bear its name: called by their language alone or by a part of its name, or kept
in a folder of their own, as many downloads have them."""
import logging
import re
import unicodedata
from collections import defaultdict
from collections.abc import Collection, Iterator, Sequence
from pathlib import Path
from typing import Final, NamedTuple

from constants.video_files import BONUS_ENDING, VIDEO_SUFFIXES
from services.media_manager._io import _is_link
from services.media_manager._paths import _media_roots
from services.media_names import read_name, read_title, same_title
from services.opensubtitles._constants import _SUBTITLE_FILE_EXTENSIONS
from services.opensubtitles._external import _FLAGS, _FORCED, _LANGUAGES
from services.opensubtitles._lang import short_lang

from ._beside import is_text

logger = logging.getLogger("mediakeeper.file_gestures")

_FOLDERS: Final[frozenset[str]] = frozenset({
    "sub", "subs", "subtitle", "subtitles", "sous-titre", "sous-titres", "sous titres", "srt", "untertitel", "subtitulos", "subtítulos",
})
_MARKS: Final[frozenset[str]] = frozenset(_LANGUAGES | _FLAGS | _FOLDERS)
_KEPT_FLAGS: Final[tuple[str, ...]] = ("sdh", "cc", "hi")
_SPLIT_RE: Final[re.Pattern[str]] = re.compile(r"[\W_]+")
_EPISODE_RE: Final[re.Pattern[str]] = re.compile(r"s\d{1,4}(?:e\d{1,4})*|\d{1,2}x\d{2,3}|e\d{2,4}")
_RANK_RE: Final[re.Pattern[str]] = re.compile(r"\d{1,2}")


class _Subtitle(NamedTuple):
    path: Path
    # The folder it is in when it is one of a folder of subtitles, and whether it is in such a folder at all.
    around: str
    is_apart: bool


def find_loose(videos: Collection[Path], taken: Collection[Path]) -> dict[Path, list[tuple[Path, str]]]:
    """For each of these videos, the subtitles around it that can only be its own, each with the end of the name it is
    to take after that of the video: ".fr.srt". ``taken``: the files that go somewhere already."""
    found: dict[Path, list[tuple[Path, str]]] = {}
    roots = _media_roots()
    for folder in {video.parent for video in videos}:
        try:
            inside = sorted(folder.iterdir())
            subtitles = [one for one in _subtitles_in(inside) if one.path not in taken and is_text(one.path.name)]
        except OSError as exc:
            logger.warning("[FILES] Subtitles not looked for in %r (%s)", str(folder), exc)
            continue
        there = [one for one in inside if one.suffix.lower() in VIDEO_SUFFIXES and not BONUS_ENDING.search(one.stem) and one.is_file()]
        mine = defaultdict(list)
        for one in subtitles:
            # In a place where files of all kinds arrive, "French.srt" is of nobody.
            if (owner := _owner_of(one, there, takes_any=folder not in roots)) in videos:
                mine[owner].append(one)
        found |= {video: list(_name_all(video, some, taken)) for video, some in mine.items()}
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


def _words(text: str) -> list[str]:
    return [one for one in _SPLIT_RE.split(unicodedata.normalize("NFC", text).lower()) if one]


def _says(text: str, video: str) -> bool:
    """Whether a name is that of a video, or a part of it, with a language perhaps: the same title and the same episode."""
    told, its = read_name(text), read_name(video)
    if told.first is not None:
        seasons = {told.season, its.season} - {None}
        if (told.first, told.last) != (its.first, its.last) or len(seasons) > 1:
            return False
    known = set(_words(video))
    own = [word for word in _words(text) if word in known or told.first is not None and _EPISODE_RE.fullmatch(word)]
    if any(word not in _MARKS for word in _words(text) if word not in own) or all(word in _MARKS for word in own):
        return False
    titles = read_title(" ".join(own), ()).titles
    return not titles or any(same_title(one, other) for one in titles for other in read_title(video, ()).titles)


def _is_bare(text: str) -> bool:
    """"2_French": a language, a rank, and no title."""
    return all(word in _MARKS or _RANK_RE.fullmatch(word) for word in _words(text))


def _owner_of(one: _Subtitle, there: Sequence[Path], *, takes_any: bool) -> Path | None:
    for text in filter(None, (one.around, one.path.stem)):
        if found := [video for video in there if _says(text, video.stem)]:
            return found[0] if len(found) == 1 else None
    if len(there) != 1:
        return None
    return there[0] if one.is_apart or takes_any and _is_bare(one.path.stem) else None


def _marks_of(stem: str, video: str) -> list[str]:
    """What its name says of it, as a player reads it: "fr", "forced". Nothing of a word that may be of the title."""
    words, known = _words(stem), set(_words(video))
    marks = words if _is_bare(stem) else [word for word in words if word not in known and word in _MARKS]
    language = next((short_lang(word) for word in marks if word in _LANGUAGES and word not in _FLAGS), None)
    flags = ["forced"] if _FORCED.intersection(marks) else []
    return [*filter(None, [language]), *flags, *(flag for flag in _KEPT_FLAGS if flag in marks)]


def _name_all(video: Path, some: Sequence[_Subtitle], taken: Collection[Path]) -> Iterator[tuple[Path, str]]:
    """Two of one language are told apart by a number. Without a language, one that would take the name of another stays."""
    given = {
        one.stem[len(video.stem):].lower() for one in taken
        if one.parent == video.parent and one.stem.startswith(video.stem) and one.suffix.lower() in _SUBTITLE_FILE_EXTENSIONS
    }
    by_name: dict[tuple[Path, str], str | None] = {}
    for one in some:
        # The two files of one subtitle, ".idx" and ".sub", go by one name.
        key = one.path.parent, one.path.stem
        if key not in by_name:
            by_name[key] = end = _end_of(one, video, given)
            given |= {end.lower()} if end is not None else set()
        if (end := by_name[key]) is not None:
            yield one.path, end + one.path.suffix


def _end_of(one: _Subtitle, video: Path, given: Collection[str]) -> str | None:
    stem = one.path.stem
    marks = _marks_of(stem, video.stem)
    if not marks and not _is_bare(stem) and not _says(stem, video.stem):
        # Words nobody knows, kept: "Latin American".
        marks = [stem]
    end = "".join(f".{mark}" for mark in marks)
    if end.lower() not in given:
        return end
    return next(more for rank in range(2, 1000) if (more := f"{end}.{rank}").lower() not in given) if marks else None


__all__ = ["find_loose"]
