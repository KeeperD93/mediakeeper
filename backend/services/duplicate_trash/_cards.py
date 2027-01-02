"""What the trash writes beside the files it holds: where each comes from, and how long it has waited."""
import json
import logging
import os
from dataclasses import asdict, dataclass
from pathlib import Path, PurePath
from typing import NamedTuple

from constants.duplicate_trash import TRASH_DAYS_DEFAULT, TRASH_DAYS_MAX
from services.path_config import is_in_trash

from ._disks import one_more_read

logger = logging.getLogger("mediakeeper.duplicates")

CARD, DAYS = "card.json", "days.json"
_CARD_MAX, _DAYS_MAX = 512 * 1024, 4 * 1024 * 1024
# The history holds no longer title.
TITLE_MAX = 500
# What a disk gives a file, whatever it holds, or a multiple of it.
_A_BLOCK = 4096
_A_DAY_S = 86400
# A daily task is never on time to the second.
_EARLY_S = 600
# The hours the other tasks may take before it, and the day it misses when it comes sooner after that. Beyond, the
# server was off.
_LATE_S = _A_DAY_S + 6 * 3600


@dataclass(frozen=True)
class Card:
    """Where a file of the trash comes from. Written once: nothing can cut it short afterwards."""

    folder: str  # from the media folder on, to follow it to another place
    name: str
    title: str
    size: int
    at: int
    # The versions that stood for it, from the media folder on when in it, what each weighs, and its date (``date_of``).
    kept: list[tuple[str, int, int]]
    every: bool  # all of them did, not one at least
    agreed: bool = False  # somebody deleted it: at the end of its days it goes, whatever stays


def _write_whole(path: Path, text: str) -> None:
    """The old file or the new one, never half of either."""
    half = path.with_name(path.name + ".part")
    _write(half, "w", text)
    os.replace(half, path)


def _write(path: Path, mode: str, text: str) -> None:
    with open(path, mode, encoding="ascii") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())


def write_card(entry: Path, card: Card) -> None:
    _write_whole(entry / CARD, json.dumps(asdict(card)))


def _read(path: Path, longest: int) -> object:
    """``None`` for a file that is gone or says nothing; a disk that refuses raises."""
    try:
        with open(path, "rb") as f:
            return json.loads(f.read(longest))
    except FileNotFoundError:
        return None
    except (ValueError, RecursionError):
        logger.warning("[DUPLICATES] Unreadable in the trash: %r", str(path))
        return None
    finally:
        one_more_read()


def read_card(entry: Path) -> Card | None:
    """``None`` when it no longer says where the file comes from. Anything else that cannot be read is replaced."""
    told = _read(entry / CARD, _CARD_MAX)
    if not isinstance(told, dict):
        return None
    folder, name = told.get("folder"), told.get("name")
    if not (isinstance(folder, str) and isinstance(name, str)) or not _stays_inside(folder, name):
        return None
    size, at, kept = told.get("size"), told.get("at"), told.get("kept")
    return Card(
        folder=folder, name=name, title=shown(told.get("title")) or shown(name),
        size=size if type(size) is int and size >= 0 else 0, at=at if type(at) is int and at >= 0 else 0,
        kept=_versions(kept),
        every=told.get("every") is not False,
        agreed=told.get("agreed") is True,
    )


def _versions(told: object) -> list[tuple[str, int, int]]:
    """One left out may have been the one that had to stay: none is then, and the file only goes by hand."""
    versions = []
    for version in told if isinstance(told, list) else ():
        match version:
            case [str(path), int(size), int(date)] if "\0" not in path and size >= 0:
                versions.append((path, size, date))
            case _:
                return []
    return versions


def is_replaced[T](kept: list[T], every: bool, there: set[T]) -> bool:
    """Whether the versions that stood for a file still do, ``there`` being those at their place, whole."""
    standing = [path in there for path in kept]
    return bool(standing) and (all(standing) if every else any(standing))


def _stays_inside(folder: str, name: str) -> bool:
    """Whether a place read from a card, where anybody may write, is one of the media folder."""
    above = PurePath(folder)
    return (
        "\0" not in folder + name and not above.anchor and ".." not in above.parts and not is_in_trash(folder)
        and name not in ("", ".", "..") and PurePath(name).name == name
    )


def shown(text: object) -> str:
    """What an answer, or the history, can carry: one name badly written on the disk would take the whole list down."""
    return text.encode("utf-8", "replace").decode()[:TITLE_MAX] if isinstance(text, str) else ""


class Counted(NamedTuple):
    """What a file of the trash has waited so far."""

    days: int
    at: float  # when the last one was counted
    due: float  # when the next one is over
    limit: int  # the delay that held then: after a new installation, nothing else remembers it


NOT_COUNTED = Counted(0, 0.0, 0.0, TRASH_DAYS_DEFAULT)
type Days = dict[str, Counted]


def read_days(trash: Path) -> Days:
    """By entry. What cannot be read starts again from none."""
    told = _read(trash / DAYS, _DAYS_MAX)
    days: Days = {}
    for entry_id, counted in told.items() if isinstance(told, dict) else ():
        match counted:
            case [int(number), int() | float() as at, int() | float() as due, int(limit)] if (
                number >= 0 and abs(due - at) < 2 * _A_DAY_S and 1 <= limit <= TRASH_DAYS_MAX
            ):
                days[entry_id] = Counted(number, at, due, limit)
    return days


def write_days(trash: Path, days: Days) -> None:
    """With room to spare, for a full disk: nothing would leave it if the days no longer passed. They are then written
    over the former ones. Cut short there, they can no longer be read and start again from none."""
    path, text = trash / DAYS, json.dumps(days)
    try:
        _write_whole(path, text.ljust((len(text) * 11 // 10 // _A_BLOCK + 1) * _A_BLOCK))
    except OSError:
        room = 0 if path.is_symlink() or not path.is_file() else path.stat().st_size
        if len(text) > room:
            raise
        _write(path, "r+", text.ljust(room))


def next_day(counted: Counted | None, chosen: int | None, now: float) -> Counted:
    """One more day for each day spent running, never two at once, whatever the clock says.

    Each is over at the hour of the one before, whenever the task came: late today and on time tomorrow are two days.
    A last count more than a day ahead: the clock was wrong, the day counted under it is taken back.
    ``chosen``: the delay of the settings, ``None`` when nobody chose any."""
    number, at, due, limit = counted or Counted(0, now, now + _A_DAY_S, TRASH_DAYS_DEFAULT)
    limit = limit if chosen is None else chosen
    if now <= at - _A_DAY_S:
        return Counted(max(0, number - 1), now, now + _A_DAY_S, limit)
    if now < due - _EARLY_S:
        return Counted(number, at, due, limit)
    return Counted(number + 1, now, (due if now - due < _LATE_S else now) + _A_DAY_S, limit)
