"""The folders a gesture took the last video of, and what is still in them: somebody may want them gone."""
import logging
import os
from collections.abc import Sequence
from pathlib import Path
from typing import Final

from pydantic import BaseModel

from constants.file_gestures import DONE
from constants.video_files import BONUS_ENDING, BONUS_FOLDERS, VIDEO_SUFFIXES
from services.media_manager._io import _REBUILT_BY_THE_SYSTEM, _is_link
from services.media_manager._paths import _entry_within_media_roots, _must_stay
from services.media_names import is_season_folder

from ._beside import is_text
from ._line import Line

logger = logging.getLogger("mediakeeper.file_gestures")

# Heavier, a file is worth a look whatever it is; with one of these endings, a download is not over.
_LIGHT_BYTES: Final[int] = 50 * 1024**2
_UNFINISHED: Final[frozenset[str]] = frozenset({".!qb", ".!ut", ".aria2", ".bc!", ".crdownload", ".part", ".partial"})


class Emptied(BaseModel):
    path: str
    # Every file it still holds, those of its folders included.
    left: list[str]


def find_emptied(lines: Sequence[Line]) -> list[Emptied]:
    """Those the files of these lines left, each with that of its show when it held nothing else."""
    found: dict[Path, list[str]] = {}
    for folder in dict.fromkeys(Path(line.asked).parent for line in lines if line.result == DONE):
        outermost = None
        while (left := left_in(folder)) is not None:
            outermost = folder, left
            # Above the folder of a season, that of its show. Above any other, nobody knows what it is kept for.
            if not is_season_folder(folder.name, ()) or len(list(folder.parent.iterdir())) > 1:
                break
            folder = folder.parent
        if outermost:
            found[outermost[0]] = outermost[1]
    return [Emptied(path=str(one), left=left) for one, left in found.items() if not found.keys() & set(one.parents)]


def left_in(folder: Path) -> list[str] | None:
    """The files of a folder that may go, ``None`` as soon as one of them is a reason to keep it."""
    inside = _entry_within_media_roots(str(folder))
    if inside is None or _must_stay(inside) or _is_link(inside) or not inside.is_dir():
        return None
    unreadable: list[OSError] = []
    left = []
    for root, folders, names in os.walk(inside, onerror=unreadable.append):
        place = Path(root)
        folders[:] = [name for name in folders if name not in _REBUILT_BY_THE_SYSTEM]
        if unreadable or any(_is_link(place / name) or os.path.ismount(place / name) for name in folders):
            # What another disk holds there is not what was left.
            return None
        for name in names:
            if name in _REBUILT_BY_THE_SYSTEM:
                continue
            if not _may_go(place / name, inside):
                return None
            left.append(name)
    return None if unreadable else sorted(left)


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
