"""The folders a gesture took the last video of, and what is still in them: somebody may want them gone."""
import logging
import os
import re
from collections import defaultdict
from collections.abc import Collection, Mapping, Sequence
from pathlib import Path
from typing import Final

from pydantic import BaseModel

from constants.duplicate_trash import TRASH_FOLDER
from constants.file_gestures import DONE, LINES_MAX
from constants.video_files import BONUS_ENDING, BONUS_FOLDERS, VIDEO_SUFFIXES
from services.media_manager._io import _REBUILT_BY_THE_SYSTEM, _is_link
from services.media_manager._paths import _entry_within_media_roots, _must_stay
from services.media_names import is_season_folder, read_title, season_of_folder

from ._beside import is_text
from ._line import Line

logger = logging.getLogger("mediakeeper.file_gestures")

# Heavier, a file is worth a look whatever it is; with one of these endings, a download is not over.
_LIGHT_BYTES: Final[int] = 50 * 1024**2
_UNFINISHED: Final[frozenset[str]] = frozenset({".!qb", ".!ut", ".aria2", ".bc!", ".crdownload", ".part", ".partial"})
# "CD1", "Disc 2": the folders of one film.
_DISC_RE: Final[re.Pattern[str]] = re.compile(r"(?:cd|dvd|dis[ck]|disque)[ ._-]?\d{1,2}", re.IGNORECASE)
# Where downloads arrive, as the programs that bring them name it.
_ARRIVALS: Final[frozenset[str]] = frozenset({
    "complete", "completed", "done", "download", "downloaded", "downloads", "finished", "incoming", "incomplete", "nzb", "seeding",
    "temp", "tmp", "torrent", "torrents", "téléchargement", "téléchargements", "usenet",
})
_WORD_RE: Final[re.Pattern[str]] = re.compile(r"\w+")


class Emptied(BaseModel):
    path: str
    # Every file it still holds, those of its folders included.
    left: list[str]


def find_emptied(lines: Sequence[Line]) -> list[Emptied]:
    """Those the files of these lines left, each with the one above when it was for it alone."""
    found: dict[Path, list[str]] = {}
    gone: dict[Path, list[str]] = defaultdict(list)
    for file in (Path(line.asked) for line in lines if line.result == DONE):
        gone[file.parent].append(file.name)
    for folder in gone:
        if (left := left_in(folder)) is not None:
            found[folder] = left
    for folder in list(found):
        while _was_for(above := folder.parent, found, gone) and (left := left_in(above)) is not None:
            found[above] = left
            folder = above
    return [Emptied(path=str(one), left=left) for one, left in sorted(found.items()) if not found.keys() & set(one.parents)]


def _was_for(above: Path, emptied: Collection[Path], gone: Mapping[Path, list[str]]) -> bool:
    """Whether a folder holds these and nothing else, and was made for them: the show of these seasons, the film of
    these discs. The one downloads arrive in, or where somebody sorts films, may hold a single one for now: it stays.
    ``gone``: the files that left each of them."""
    try:
        inside = [one for one in above.iterdir() if one.name not in _REBUILT_BY_THE_SYSTEM]
    except OSError:
        return False
    title = read_title(above.name, ())

    def is_of_it(name: str) -> bool:
        """"Show.S01", "Show - S01E01.mkv" in "Show" or "Show.COMPLETE": the same words, and not the same letters."""
        told = [_WORD_RE.findall(one.casefold()) for one in read_title(name, ()).titles]
        return any(words and _WORD_RE.findall(one.casefold())[: len(words)] == words for one in title.titles for words in told)

    def is_part(folder: Path) -> bool:
        if is_season_folder(folder.name, ()) or _DISC_RE.fullmatch(folder.name):
            # A single one tells nothing, nor do several where downloads arrive: what was in them does.
            is_told = len(inside) > 1 and above.name.casefold() not in _ARRIVALS
            return is_told or any(map(is_of_it, gone.get(folder, ())))
        has_its_year = title.year is not None and title.year == read_title(folder.name, ()).year
        return is_of_it(folder.name) and (has_its_year or season_of_folder(folder.name) is not None)

    return bool(inside) and all(one in emptied and is_part(one) for one in inside)


def left_in(folder: Path) -> list[str] | None:
    """The files of a folder that may go, ``None`` as soon as one of them is a reason to keep it."""
    inside = _entry_within_media_roots(str(folder))
    if inside is None or _must_stay(inside) or _is_link(inside) or os.path.ismount(inside) or not inside.is_dir():
        return None
    unreadable: list[OSError] = []
    left = []
    for root, folders, names in os.walk(inside, onerror=unreadable.append):
        place = Path(root)
        folders[:] = [name for name in folders if name not in _REBUILT_BY_THE_SYSTEM]
        if unreadable or TRASH_FOLDER in folders or any(_is_link(place / name) or os.path.ismount(place / name) for name in folders):
            # What another disk holds there, or the trash of a former place, is not what was left.
            return None
        for name in names:
            if name in _REBUILT_BY_THE_SYSTEM:
                continue
            if not _may_go(place / name, inside):
                return None
            left.append(name)
    # More than a gesture takes: it would be offered, then refused.
    return None if unreadable or len(left) > LINES_MAX else sorted(left)


def _may_go(file: Path, folder: Path) -> bool:
    suffix = file.suffix.lower()
    if not is_text(file.name):
        # It could not even be named in the question.
        return False
    if suffix in VIDEO_SUFFIXES:
        is_bonus = BONUS_ENDING.search(file.stem) or any(
            part.lower() in BONUS_FOLDERS for part in file.relative_to(folder).parts[:-1]
        )
        if not is_bonus:
            return False
    try:
        return suffix not in _UNFINISHED and file.lstat().st_size <= _LIGHT_BYTES
    except OSError as exc:
        logger.warning("[FILES] Not read: %r (%s)", str(file), exc)
        return False
