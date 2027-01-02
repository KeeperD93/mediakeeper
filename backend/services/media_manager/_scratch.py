"""What is under way beside the media, kept from library scans and never left behind: the scratch folders of the
copies between volumes, the files out of sight until their deletion is sure."""
import contextlib
import errno
import json
import logging
import os
import re
import shutil
from collections.abc import Iterator
from dataclasses import dataclass
from itertools import count
from pathlib import Path
from threading import Thread
from uuid import uuid4

from services.path_config import DATA_ROOT

from ._copies import (
    State,
    folders_around,
    is_unchanged,
    is_volume_there,
    leave_out_latecomers,
)
from ._io import MoveStopped, _flush_folder, _is_link, _name_taken, _put_in_place
from ._paths import _ensure_within_media_roots, _entry_within_media_roots

logger = logging.getLogger("mediakeeper.media_manager")

_SCRATCH_NAME = re.compile(r"\.mediakeeper-[0-9a-f]{32}\.part")
_ASIDE_NAME = re.compile(r"\.mediakeeper-[0-9a-f]{32}\.aside")

# One note per copy under way, or file out of sight: what a brutal stop leaves behind
# is found again, and judged, without reading every library.
_NOTES_DIR = DATA_ROOT / "media-copies"


@dataclass(frozen=True)
class _Copy:
    """A copy under way, and all the next start needs to know of it."""

    scratch: Path
    source: Path
    target: Path
    state: State
    folder: int  # the number of the folder around: a mount point left empty has another
    around_source: list[int]

    @property
    def content(self) -> Path:
        return self.scratch / "content"

    @property
    def note(self) -> Path:
        return _NOTES_DIR / self.scratch.name


@contextlib.contextmanager
def scratch_beside(target: Path, source: Path, state: State) -> Iterator[Path]:
    """Where to copy ``source``: in a folder of its own, on the volume of ``target``.

    A copy still there when the block fails goes with that folder, unless its
    source is gone or changed: it may be all that is left. It then gets a name
    one can see, and ``MoveStopped`` says so.
    """
    scratch = target.with_name(f".mediakeeper-{uuid4().hex}.part")
    copy = _Copy(scratch, source, target, state, target.parent.stat().st_ino, folders_around(source))
    _write_note(copy)
    try:
        # Closed to the other accounts; Emby skips a folder that holds a ``.ignore`` file.
        copy.scratch.mkdir(mode=0o700)
        (copy.scratch / ".ignore").touch()
        yield copy.content
    except Exception as exc:
        code = _rescue(copy)
        _discard(copy)
        if code:
            raise MoveStopped(code) from exc
        raise
    _discard(copy)


@dataclass
class _Aside:
    """What is out of sight, and whether it is gone from there: deleted for good, or put in the trash."""

    hidden: Path
    deleted: bool = False


@contextlib.contextmanager
def out_of_sight(entry: Path) -> Iterator[_Aside]:
    """Where a file, a link or a folder is hidden, beside its place, before it is deleted for good.

    Nothing is deleted here: unless the block says ``deleted``, what it leaves gets its name
    back, or at the next start when a brutal stop came first.
    """
    hidden = entry.with_name(f".mediakeeper-{uuid4().hex}.aside")
    note = _NOTES_DIR / hidden.name
    told = {"hidden": str(hidden), "name": entry.name, "folder": entry.parent.stat().st_ino}
    _keep_note(note, told)
    aside = _Aside(hidden)
    try:
        _put_in_place(entry, hidden, replace=False)
        yield aside
    finally:
        if aside.deleted:
            # Never looked at again: a folder that went too, or a late name, would deny the deletion.
            _forget(note, hidden.parent)
        else:
            # Should the name not come back, or its volume be away, the note stays for the next start.
            _settle_aside(note, told)


def _give_back(hidden: Path, name: str) -> None:
    """Its name to what is still hidden, or the nearest free one should another file have taken it."""
    if not _name_taken(hidden):
        return
    is_folder = hidden.is_dir() and not _is_link(hidden)
    for place in _visible_names(hidden.with_name(name), folder=is_folder, marked=False):
        try:
            _put_in_place(hidden, place, replace=False)
        except MoveStopped:
            continue
        return


def _forget(note: Path, folder: Path) -> None:
    """The note goes last, on the disk too: after a power cut, nothing else would find a file still out of sight.
    One that cannot go changes nothing to what was done: the next start looks at it again."""
    try:
        with contextlib.suppress(FileNotFoundError):  # the folder went too
            _flush_folder(folder)
        note.unlink(missing_ok=True)
    except OSError as exc:
        logger.warning("[DELETE] Note left for the next start: %r (%s)", note.name, exc)


def _settle_aside(note: Path, told: dict) -> None:
    hidden = _entry_within_media_roots(told["hidden"])
    if hidden is None or hidden.name != note.name:
        logger.warning("[DELETE] Note of a file out of sight ignored: %r", note.name)
        return
    if not _name_taken(hidden) and hidden.parent.stat().st_ino != told["folder"]:
        logger.warning("[DELETE] Volume away, file out of sight left for another start: %r", hidden)
        return
    _give_back(hidden, told["name"])
    _forget(note, hidden.parent)


def clear_interrupted_copies() -> list[Thread]:
    """Settle what the copies and the deletions cut short by a brutal stop left behind.

    To be called as the application starts: the notes are listed at once, before
    a copy of this run can add its own. Each is settled in a thread of its own,
    which a share that no longer answers may hold for ever, and nothing else.
    """
    try:
        notes = list(_NOTES_DIR.iterdir())
    except FileNotFoundError:
        return []
    except OSError:
        logger.warning("[MOVE] Notes of the interrupted copies unreadable", exc_info=True)
        return []
    threads = [Thread(target=_settle, args=(note,), daemon=True) for note in notes]
    for thread in threads:
        thread.start()
    return threads


def _settle(note: Path) -> None:
    try:
        _settle_or_raise(note)
    except Exception:
        logger.exception("[MOVE] Interrupted copy left for the next start: %r", note.name)


def _settle_or_raise(note: Path) -> None:
    told = json.loads(note.read_bytes())
    if _ASIDE_NAME.fullmatch(note.name):
        _settle_aside(note, told)
        logger.info("[DELETE] Interrupted deletion looked at: %r", told["name"])
        return
    scratch = _ensure_within_media_roots(told["scratch"])
    if scratch is None or scratch.name != note.name or not _SCRATCH_NAME.fullmatch(note.name):
        logger.warning("[MOVE] Note of an interrupted copy ignored: %r", note.name)
        return
    copy = _Copy(
        scratch, Path(told["source"]), scratch.with_name(told["target"]), told["state"],
        told["folder"], told["around_source"],
    )
    logger.info("[MOVE] Settling an interrupted copy (%s): %r", _rescue(copy) or "erased", scratch)
    _discard(copy)


def _write_note(copy: _Copy) -> None:
    _keep_note(copy.note, {
        "scratch": str(copy.scratch), "source": str(copy.source), "target": copy.target.name,
        "state": copy.state, "folder": copy.folder, "around_source": copy.around_source,
    })


def _keep_note(note: Path, told: dict) -> None:
    try:
        _NOTES_DIR.mkdir(exist_ok=True)
        with open(note, "w", encoding="ascii") as f:
            f.write(json.dumps(told))
            f.flush()
            # Often on another disk than the file: what flushes that one would not bring the note along.
            os.fsync(f.fileno())
        _flush_folder(_NOTES_DIR)
    except OSError as exc:
        logger.warning("[MOVE] No note kept, a brutal stop would leave %r behind: %r", note.name, exc)


def _rescue(copy: _Copy) -> str | None:
    """Put a copy whose source is gone or changed where one can see it; the code that says where.

    It gets the name it was meant for when its source is gone. As long as that
    one is there, the copy is only a safety: marked, never taken for the media.
    """
    if not _name_taken(copy.content) or is_unchanged(copy.source, copy.state):
        return None
    if not is_volume_there(copy.source, copy.around_source):
        # It may come back as it was: nothing is decided without it.
        raise OSError(errno.ENODEV, "The volume of the source is away", str(copy.source))
    if not leave_out_latecomers(copy.content, copy.state, copy.source):
        return None
    for place in _visible_names(copy.target, folder=copy.content.is_dir(), marked=_name_taken(copy.source)):
        try:
            _put_in_place(copy.content, place, replace=False)
        except MoveStopped:
            continue
        _flush_folder(place.parent)
        logger.warning("[MOVE] Source gone or changed, its copy is kept: %r", place)
        return "source_changed" if place == copy.target else "copy_set_aside"


def _visible_names(target: Path, *, folder: bool, marked: bool) -> Iterator[Path]:
    """The name a copy was meant for, unless ``marked``, then the same one marked as a copy set aside."""
    if not marked:
        yield target
    stem, suffix = (target.name, "") if folder else (target.stem, target.suffix)
    longest = _longest_name(target.parent)
    for n in count(1):
        mark = " (MediaKeeper)" if n == 1 else f" (MediaKeeper {n})"
        while stem and len(os.fsencode(stem + mark + suffix)) > longest:
            stem = stem[:-1]
        yield target.with_name(stem + mark + suffix)


def _longest_name(folder: Path) -> int:
    """How many bytes a name may have there: 143 in an encrypted folder of some NAS."""
    try:
        return os.pathconf(folder, "PC_NAME_MAX")
    except (AttributeError, OSError, ValueError):  # no such question on Windows
        return 255


def _discard(copy: _Copy) -> None:
    """Remove a scratch folder, then its note: while the first may stay, so does the second."""
    scratch = copy.scratch
    try:
        if scratch.is_dir():
            # The copy of a read-only folder would not let its content go. A share
            # that refuses to change rights has none of its own to lift.
            for folder, _, _ in os.walk(scratch):
                with contextlib.suppress(OSError):
                    os.chmod(folder, 0o700)
            shutil.rmtree(scratch)
        elif scratch.parent.stat().st_ino != copy.folder:
            logger.warning("[MOVE] Volume away, scratch folder left for another start: %r", scratch)
            return
        copy.note.unlink(missing_ok=True)
    except OSError:
        logger.warning("[MOVE] Scratch folder left for the next start: %r", scratch, exc_info=True)
