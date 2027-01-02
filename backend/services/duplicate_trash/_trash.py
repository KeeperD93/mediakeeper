"""One trash per media folder of the settings, and what each holds.

    <media folder>/.mediakeeper-trash/
        .ignore .embyignore   keep the media server out, should the dot of the name not be enough
        days.json             the days counted, and the delay that holds, by entry; written by the daily task alone
        <32 hex>/             an entry, ``.returning`` or ``.leaving`` added to its name during a gesture
            card.json
            content/          the file or the folder, under its name, and its subtitles
"""
import logging
import os
import re
import time
from collections.abc import Sequence
from pathlib import Path
from typing import NamedTuple

from constants.duplicate_trash import (
    STATE_HERE,
    STATE_LEAVING,
    STATE_MISSING,
    STATE_RETURNING,
    STATE_UNKNOWN,
    TRASH_FOLDER,
)
from services.media_manager import MEDIA_FOLDERS, _ensure_within_media_roots
from services.media_manager._io import _REBUILT_BY_THE_SYSTEM, _is_link, _name_taken
from services.media_manager._paths import _media_roots
from services.path_config import get_configured_path_roots

from ._cards import NOT_COUNTED, Card, Counted, read_card, read_days, shown

logger = logging.getLogger("mediakeeper.duplicates")

CONTENT = "content"
RETURNING, LEAVING = ".returning", ".leaving"
_ID_LENGTH = 32
# A card is on the disk before its file leaves its folder: for a while, an entry that holds nothing is no file gone.
_ARRIVING_S = 3600
_ENTRY_RE = re.compile(r"([0-9a-f]{32})(\.returning|\.leaving)?")


def media_folders() -> list[str]:
    """As the settings write them: none of their disks is asked anything."""
    return [*dict.fromkeys(MEDIA_FOLDERS.values())] or [str(root) for root in get_configured_path_roots()]


def trash_of(folder: str) -> Path | None:
    """The trash of a media folder, there or not. ``None`` where a link or the backups stand."""
    place = Path(os.path.realpath(folder), TRASH_FOLDER)
    return place if _ensure_within_media_roots(str(place), [place.parent]) == place else None


def entries(trash: Path) -> list[Path]:
    """One reading for the whole folder. A link is no entry."""
    try:
        with os.scandir(trash) as found:
            return [
                Path(e.path) for e in found
                if _ENTRY_RE.fullmatch(e.name) and e.is_dir(follow_symlinks=False) and not e.is_junction()
            ]
    except (FileNotFoundError, NotADirectoryError):
        return []


def id_of(entry: Path) -> str:
    return entry.name[:_ID_LENGTH]


def content_of(entry: Path) -> list[Path]:
    content = entry / CONTENT
    if _is_link(content):
        return []
    try:
        return sorted(p for p in content.iterdir() if p.name not in _REBUILT_BY_THE_SYSTEM)
    except (FileNotFoundError, NotADirectoryError):
        return []


def where_is(place: Path, entry_id: str, roots: Sequence[Path] | None = None) -> Path | None:
    """The entry that holds what was at this place, whatever its mark. ``None`` once it holds nothing any more. A folder
    may have left the settings for the one around it since: its trash is still looked into. ``roots``: the media
    folders, to read them once for many places."""
    roots = _media_roots() if roots is None else roots
    for folder in place.parents:
        if not any(root == folder or root in folder.parents for root in roots):
            break
        for mark in ("", RETURNING, LEAVING):
            entry = folder / TRASH_FOLDER / (entry_id + mark)
            if entry.is_dir() and trash_of(str(folder)) and content_of(entry):
                return entry
    return None


def size_of(path: Path) -> int:
    if _is_link(path) or not path.is_dir():
        return path.lstat().st_size
    return sum(file.lstat().st_size for file in path.rglob("*") if file.is_file())


def is_arriving(card: Card, now: float) -> bool:
    """Whether its file may still be on its way in."""
    return abs(now - card.at) < _ARRIVING_S


def is_back(entry: Path, card: Card) -> bool:
    """Whether something carries the name of the file again, where it was."""
    return _name_taken(entry.parent.parent / card.folder / card.name)


class Kept(NamedTuple):
    """A version that stood for a file of the trash, and all it takes to ask whether it still does."""

    path: str
    weighed: int
    leaving: int  # what the file it stands for weighs
    date: int = 0  # 0: not looked for under another name


def kept_for(entry: Path, card: Card) -> list[Kept]:
    return [Kept(str(entry.parent.parent / path), weighed, card.size, date) for path, weighed, date in card.kept]


def read_trash(trash: Path) -> list[dict]:
    """What the trash holds. An entry that cannot be read is told of too, and hides none of the others."""
    days = read_days(trash)
    told = [_describe(entry, days.get(id_of(entry), NOT_COUNTED)) for entry in entries(trash)]
    return [entry for entry in told if entry]


def _describe(entry: Path, counted: Counted) -> dict | None:
    mark, size = entry.name[_ID_LENGTH:], 0
    try:
        card, names = read_card(entry), [p.name for p in content_of(entry)]
        if card is None and names:
            size = size_of(entry / CONTENT)
    except OSError as exc:
        logger.warning("[DUPLICATES] Unreadable in the trash: %r (%s)", str(entry), exc)
        card, names = None, [""]
    if not names and (mark or card is None or is_back(entry, card) or is_arriving(card, time.time())):
        return None  # nothing ever went in, or not yet, or all of it came out
    if mark:
        state = STATE_RETURNING if mark == RETURNING else STATE_LEAVING
    elif card is None:
        state = STATE_UNKNOWN
    else:
        state = STATE_HERE if names else STATE_MISSING
    described = {"id": id_of(entry), "state": state, "counted": counted.days, "limit": counted.limit}
    if card is None:
        return described | {"title": "", "name": shown(names[0]), "folder": "", "size": size, "at": 0, "kept": [], "every": True, "agreed": False}
    return described | {
        "title": card.title, "name": shown(card.name), "folder": shown(card.folder),
        "size": card.size if names else 0,
        "at": card.at, "kept": kept_for(entry, card), "every": card.every, "agreed": card.agreed,
    }
