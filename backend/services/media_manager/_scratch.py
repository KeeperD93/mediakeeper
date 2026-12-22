"""Scratch folders of the copies between volumes: kept from library scans, never left behind."""
import logging
import os
import re
import shutil
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from services.path_config import DATA_ROOT

from ._paths import _ensure_within_media_roots

logger = logging.getLogger("mediakeeper.media_manager")

_SCRATCH_NAME = re.compile(r"\.mediakeeper-[0-9a-f]{32}\.part")

# One note per copy under way, holding the path of its scratch folder: what a
# brutal stop leaves behind is found again without reading every library.
_NOTES_DIR = DATA_ROOT / "media-copies"


@contextmanager
def scratch_beside(target: Path) -> Iterator[Path]:
    """A folder of its own on the volume of ``target``, gone once the block ends."""
    scratch = target.with_name(f".mediakeeper-{uuid4().hex}.part")
    _write_note(scratch)
    try:
        # Closed to the other accounts; Emby skips a folder that holds a ``.ignore`` file.
        scratch.mkdir(mode=0o700)
        (scratch / ".ignore").touch()
        yield scratch
    finally:
        _discard(scratch)


def clear_interrupted_copies() -> None:
    """Remove what the copies cut short by a brutal stop left behind.

    Only for the start of the application, when none of its copies can be running.
    """
    try:
        notes = list(_NOTES_DIR.iterdir())
    except FileNotFoundError:
        return
    except OSError:
        logger.warning("[MOVE] Notes of the interrupted copies unreadable", exc_info=True)
        return
    for note in notes:
        try:
            scratch = _ensure_within_media_roots(os.fsdecode(note.read_bytes()))
        except OSError:
            logger.warning("[MOVE] Note of an interrupted copy unreadable: %r", note.name, exc_info=True)
            continue
        if scratch is None or scratch.name != note.name or not _SCRATCH_NAME.fullmatch(note.name):
            logger.warning("[MOVE] Note of an interrupted copy ignored: %r", note.name)
        else:
            logger.info("[MOVE] Clearing an interrupted copy: %r", scratch)
            _discard(scratch)


def _write_note(scratch: Path) -> None:
    try:
        _NOTES_DIR.mkdir(exist_ok=True)
        (_NOTES_DIR / scratch.name).write_bytes(os.fsencode(scratch))
    except OSError as exc:
        logger.warning("[MOVE] No note kept, a brutal stop would leave %r behind: %r", scratch, exc)


def _discard(scratch: Path) -> None:
    """Remove a scratch folder, then its note: while the first may stay, so does the second."""
    if not scratch.parent.is_dir():
        logger.warning("[MOVE] Volume gone, scratch folder left for the next start: %r", scratch)
        return
    try:
        if scratch.is_dir():
            # The copy of a read-only folder would not let its content go.
            for folder, _, _ in os.walk(scratch):
                os.chmod(folder, 0o700)
            shutil.rmtree(scratch)
        (_NOTES_DIR / scratch.name).unlink(missing_ok=True)
    except OSError:
        logger.warning("[MOVE] Scratch folder left for the next start: %r", scratch, exc_info=True)
