"""Put a file away in the trash, give it back, erase it: each gesture may be cut short at any point, and asked again."""
import contextlib
import errno
import logging
import os
import time
import unicodedata
from collections.abc import Callable, Sequence
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import NamedTuple
from uuid import uuid4

from constants import duplicate_errors as errs
from constants.video_files import VIDEO_SUFFIXES
from services.media_manager._io import (
    MoveStopped,
    _flush_folder,
    _is_link,
    _name_taken,
    _put_in_place,
    _sync_delete,
    _sync_remove_emptied,
)
from services.media_manager._paths import _ensure_within_media_roots, _media_roots
from services.media_manager._scratch import _visible_names
from services.opensubtitles._external import scan_external_subtitles
from services.path_config import is_in_trash

from ._cards import CARD, TITLE_MAX, Card, read_card, shown, write_card
from ._renamed import date_of
from ._trash import (
    CONTENT,
    LEAVING,
    RETURNING,
    content_of,
    size_of,
    trash_of,
)

logger = logging.getLogger("mediakeeper.duplicates")

# Emby 4.9 and 4.11 skip a name that starts with a dot; should another not, it reads ``.embyignore``, or ``.ignore`` before 4.9.
_KEEP_OUT = {".ignore": "", ".embyignore": "*\n"}
# Any one of them is enough for the file to go: a card stays small.
_KEPT_MAX = 10
_DISK_FULL = {errno.ENOSPC, errno.EDQUOT}


class Done(NamedTuple):
    """What a gesture worked on, for the history."""

    title: str
    name: str
    size: int


def _done(entry: Path, card: Card | None, inside: list[Path]) -> Done:
    if card:
        return Done(card.title, shown(card.name), card.size)
    name = shown(inside[0].name) if inside else ""
    return Done(name, name, size_of(entry / CONTENT) if inside else 0)


def put(hidden: Path, place: Path, title: str, kept: list[tuple[Path, int]], *, every: bool) -> str | None:
    """Put away the file of ``place``, which waits under the name ``hidden``, then its subtitles.

    A rename and nothing else: only a media folder on the same volume can take it, the highest one first, above the
    libraries of the media server when it can be. ``kept``: the versions that stand for it, or only do together
    (``every``), and what each weighs. The code says that none took it, and nothing has moved then."""
    dated = [(path, weighed, date_of(path)) for path, weighed in kept[:_KEPT_MAX]]

    def card_in(folder: Path) -> Card:
        stood = [
            ((path.relative_to(folder) if folder in path.parents else path).as_posix(), weighed, date)
            for path, weighed, date in dated
        ]
        return _card_of(hidden, place, folder, title, stood, every=every)

    return _put(hidden, place, uuid4().hex, card_in, partial(_bring_subtitles, place))


def put_asked(place: Path, beside: Sequence[Path], entry_id: str) -> str | None:
    """Put away what somebody deletes, and these files with it: at the end of its days it goes, whatever stays.
    ``entry_id``: written down before, to find it again whatever stops this. What could not come with it stays there."""
    def card_in(folder: Path) -> Card:
        return replace(_card_of(place, place, folder, "", [], every=True), agreed=True)

    def bring(entry: Path) -> None:
        for file in beside:
            try:
                _put_in_place(file, entry / CONTENT / file.name, replace=False)
            except OSError as exc:
                logger.warning("[DUPLICATES] Left where the video was: %r", exc)

    return _put(place, place, entry_id, card_in, bring)


def _put(
    hidden: Path, place: Path, entry_id: str, card_in: Callable[[Path], Card], bring_the_rest: Callable[[Path], None],
) -> str | None:
    full = False
    for folder in sorted((root for root in _media_roots() if root in place.parents), key=lambda root: len(root.parts)):
        trash = trash_of(str(folder))
        if trash is None:
            continue
        try:
            entry = _put_in(trash, hidden, entry_id, card_in(folder))
        except OSError as exc:
            if isinstance(exc, PermissionError) and exc.filename == str(hidden):
                # The trash was made: it is the folder of the file that lets nothing go, to the trash or for good.
                logger.warning("[DUPLICATES] Kept by its folder: %r", exc)
                return errs.FOLDER_CLOSED
            logger.warning("[DUPLICATES] No trash in %r: %r", str(folder), exc)
            full |= exc.errno in _DISK_FULL
            continue
        bring_the_rest(entry)
        try:
            # Before the folder it left says so on the disk, and its note goes: only the trash knows of it from then on.
            _flush_folder(entry / CONTENT)
        except OSError as exc:
            logger.warning("[DUPLICATES] In the trash, but not on the disk for sure: %r", exc)
        return None
    return errs.TRASH_FULL if full else errs.TRASH_REFUSED


def _card_of(hidden: Path, place: Path, folder: Path, title: str, kept: list[tuple[str, int, int]], *, every: bool) -> Card:
    return Card(
        folder=place.parent.relative_to(folder).as_posix(), name=place.name, title=title[:TITLE_MAX],
        size=size_of(hidden), at=int(time.time()), kept=kept, every=every,
    )


def _put_in(trash: Path, hidden: Path, entry_id: str, card: Card) -> Path:
    new, entry = not _name_taken(trash), trash / entry_id
    try:
        trash.mkdir(exist_ok=True)
        for name, text in _KEEP_OUT.items():
            if not _name_taken(trash / name):
                (trash / name).write_text(text, encoding="ascii", newline="\n")
        entry.mkdir()
        write_card(entry, card)
        (entry / CONTENT).mkdir()
        # Its card reaches the disk before the file leaves its folder.
        _flush_folder(entry)
        _flush_folder(trash)
        _put_in_place(hidden, entry / CONTENT / card.name, replace=False)
    except OSError:
        drop_empty(entry)
        if new:
            _drop_unused(trash)
        raise
    return entry


def drop_empty(entry: Path) -> bool:
    """Remove an entry that holds nothing, step by step: each one refuses by itself what is not empty."""
    content = entry / CONTENT
    try:
        if _is_link(content):
            _sync_delete(content)  # alone: what it leads to is none of the trash
        elif _name_taken(content) and not _sync_remove_emptied(content):
            return False
        for name in (CARD, CARD + ".part"):
            (entry / name).unlink(missing_ok=True)
        return _sync_remove_emptied(entry)
    except OSError:
        return False


def _drop_unused(trash: Path) -> None:
    """Leave nothing of a trash that could not be used."""
    with contextlib.suppress(OSError):  # what stays is an empty folder nobody sees
        if {path.name for path in trash.iterdir()} <= _KEEP_OUT.keys():
            for name in _KEEP_OUT:
                (trash / name).unlink(missing_ok=True)
            trash.rmdir()


def _bring_subtitles(video: Path, entry: Path) -> None:
    if (entry / CONTENT / video.name).is_dir():
        return  # a disc kept as a folder holds its own
    try:
        for subtitle in _own_subtitles(video):
            _put_in_place(subtitle, entry / CONTENT / subtitle.name, replace=False)
    except OSError as exc:
        logger.warning("[DUPLICATES] Subtitles left where the video was: %r", exc)


def _own_subtitles(video: Path) -> list[Path]:
    """Its subtitles, but those that a video still beside them claims too."""
    def of(path: Path) -> set[Path]:
        return {Path(found["path"]) for found in scan_external_subtitles(str(path))}

    own = of(video)
    for other in video.parent.iterdir() if own else ():
        # Checked by its name first: the folder of a long series is read again for each.
        if other.suffix.lower() in VIDEO_SUFFIXES and any(path.name.startswith(other.stem) for path in own):
            own -= of(other)
    return sorted(own)


def _take(trash: Path, entry_id: str, mark: str, *, also: str = "") -> Path | None:
    """The first to rename an entry has it: anyone else no longer finds it. One already marked so is taken up again.

    ``also``: under which mark it may be taken too."""
    taken = trash / (entry_id + mark)
    if _name_taken(trash / entry_id):
        # Its file came back once, and went in again since: what the first time left there holds the name.
        drop_empty(taken)
    for name in dict.fromkeys((entry_id, entry_id + also)):
        try:
            os.rename(trash / name, taken)
        except FileNotFoundError:
            continue  # any other refusal is told: it is not "done already"
        return taken
    return taken if taken.is_dir() else None


def aim_of(entry: Path) -> Path | None:
    """Where the file of an entry goes back, ``None`` when it has none or nowhere to go."""
    card, inside = read_card(entry), content_of(entry)
    if not inside:
        return None
    media_folder = entry.parent.parent
    # Without its card, at the top of its media folder: where it can be seen.
    folder = _ensure_within_media_roots(str(media_folder / (card.folder if card else "")), [media_folder])
    return None if folder is None or is_in_trash(folder) else folder / _main_of(card, inside).name


def _main_of(card: Card | None, inside: list[Path]) -> Path:
    """The file the others came with."""
    return (
        next((path for path in inside if card and _nfc(path.name) == _nfc(card.name)), None)
        or next((path for path in inside if path.suffix.lower() in VIDEO_SUFFIXES), inside[0])
    )


def _nfc(name: str) -> str:
    """Some disks keep an accent apart from its letter."""
    return unicodedata.normalize("NFC", name)


def give_back(trash: Path, entry_id: str) -> Done | str:
    """Put a file back where it was, its folder made again, under the nearest free name. Nothing is ever replaced."""
    try:
        entry = _take(trash, entry_id, RETURNING)
        if entry is None:
            return errs.ALREADY_DONE
        card, inside, target = read_card(entry), content_of(entry), aim_of(entry)
        if target is None:
            refusal = errs.PATH_NOT_ALLOWED if inside else errs.NOT_FOUND
        else:
            done = _done(entry, card, inside)
            place = _put_back(_main_of(card, inside), inside, target)
            drop_empty(entry)
            return done._replace(name=shown(place.name))
    except OSError as exc:
        logger.warning("[DUPLICATES] Not put back: %r", exc)
        refusal = errs.RESTORE_FAILED
    _let_go(trash, entry_id)
    return refusal


def _let_go(trash: Path, entry_id: str) -> None:
    """Its name to an entry that did not come back: left as it is, it is listed as half way, and asked again."""
    try:
        os.rename(trash / (entry_id + RETURNING), trash / entry_id)
    except OSError as exc:
        logger.warning("[DUPLICATES] Entry left half way: %r", exc)


def _put_back(main: Path, inside: list[Path], target: Path) -> Path:
    """The video last: as long as it is there, the whole gesture can be asked again."""
    target.parent.mkdir(parents=True, exist_ok=True)
    stem = _nfc(target.stem)
    names = _visible_names(target, folder=main.is_dir() and not _is_link(main), marked=False)
    while True:
        place = next(names)
        if _name_taken(place):
            continue
        for subtitle in inside:
            if subtitle != main:
                name = _nfc(subtitle.name)
                # Named after the video, whatever name it finds free.
                _put_beside(subtitle, place.with_name(place.stem + name[len(stem):] if name.startswith(stem) else subtitle.name))
        try:
            _put_in_place(main, place, replace=False)
        except MoveStopped:
            continue
        return place


def _put_beside(subtitle: Path, wished: Path) -> None:
    for place in _visible_names(wished, folder=False, marked=False):
        try:
            _put_in_place(subtitle, place, replace=False)
        except MoveStopped:
            continue
        except OSError as exc:  # its name is too long there, or it is out already: it does not hold the video back
            logger.warning("[DUPLICATES] Subtitle not put back: %r", exc)
        return


def forget(trash: Path, entry_id: str) -> Done | str:
    """Take off the list a file that left by another way. Never deletes one: an entry that holds something stays."""
    entry = trash / entry_id
    try:
        card, inside = read_card(entry), content_of(entry)
        if inside:
            return errs.STILL_IN_TRASH
        if drop_empty(entry):
            return _done(entry, card, inside)
    except OSError as exc:
        logger.warning("[DUPLICATES] Unreadable in the trash: %r (%s)", str(entry), exc)
    return errs.DELETE_FAILED if _name_taken(entry) else errs.ALREADY_DONE


def erase(trash: Path, entry_id: str, *, by_hand: bool, until: float | None = None) -> Done | str:
    """Delete an entry for good. ``by_hand``: asked for in the page, what came back half way may go too.
    ``until``: once past, nothing is deleted any more, the version kept was looked for too long ago."""
    if isinstance(forget(trash, entry_id), Done):
        return errs.ALREADY_DONE  # its file is elsewhere on the disk: no place is given back
    try:
        entry = _take(trash, entry_id, LEAVING, also=RETURNING if by_hand else "")
        if entry is None:
            return errs.ALREADY_DONE
        done = _done(entry, read_card(entry), content_of(entry))
        if until is not None and time.monotonic() > until:
            raise TimeoutError("its disk answers too late")
        return done if _erase(entry) else errs.ALREADY_DONE
    except OSError as exc:
        # Still listed, as being deleted: the daily task tries again.
        logger.warning("[DUPLICATES] Not erased from the trash: %r", exc)
        return errs.DELETE_FAILED


def _erase(entry: Path) -> bool:
    """The content first, its card last: cut short, one still knows what was leaving. ``False`` when another
    program got to the end before this one."""
    try:
        if _name_taken(entry / CONTENT):
            _sync_delete(entry / CONTENT)
        _sync_delete(entry)
    except OSError:
        if _name_taken(entry):
            raise
        return False
    return True
