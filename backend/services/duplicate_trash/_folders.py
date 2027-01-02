"""What the media folders say, all asked at once: their trash, and the versions that stand for what it holds."""
import asyncio
import logging
import os
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path

from services.duplicate_whole import why_not_whole
from services.media_manager import _ensure_within_media_roots
from services.path_config import is_in_trash

from ._disks import ask, is_silent, one_more_read
from ._trash import Kept, trash_of

logger = logging.getLogger("mediakeeper.duplicates")

ANSWER_TIMEOUT_S = 15


async def ask_each[T](
    folders: Iterable[str], work: Callable[..., T], *args, patience: float | None = None,
) -> dict[str, T | None]:
    """What ``work`` finds in each of these media folders, ``None`` for one that is away or does not answer.
    ``patience``: how long its disk may say nothing, what a page waits by default."""
    async def one(folder: str) -> T | None:
        if is_silent(folder):
            return None
        try:
            return await ask(folder, work, folder, *args, seconds=patience or ANSWER_TIMEOUT_S)
        except OSError as exc:  # a ``TimeoutError`` is one
            logger.warning("[DUPLICATES] No answer from the media folder %r: %r", folder, exc)
            return None

    asked = list(folders)
    return dict(zip(asked, await asyncio.gather(*map(one, asked)), strict=True))


async def still_there(
    kept: Iterable[Kept], answers: Mapping[str, object], *, patience: float | None = None,
) -> set[Kept]:
    """Those of these versions that are at their place, whole. ``answers``: what each media folder has just said, for
    one that said nothing not to be waited for twice."""
    wanted = set(kept)
    if not wanted:
        return set()
    awake = [folder for folder, answer in answers.items() if answer is not None]
    told = await ask_each(awake, _standing, wanted, patience=patience)
    return set().union(*(found for found in told.values() if found))


def _standing(folder: str, kept: set[Kept]) -> set[Kept]:
    root = os.path.realpath(folder)
    # Told apart by their names first: a path of another folder would have its disk answer here.
    return {version for version in kept if version.path.startswith(root + os.sep) and _vouches(version, root)}


def _vouches(version: Kept, root: str) -> bool:
    """What a deletion asks of the version that stays, when the file leaves for good."""
    real = _ensure_within_media_roots(version.path, [Path(root)])
    if real is None or is_in_trash(real):
        return False
    try:
        return why_not_whole(real, real.stat(), version.weighed, version.leaving, by_its_videos=True) is None
    except OSError:
        return False
    finally:
        one_more_read()


def trash_in(folder: str) -> Path | None:
    """The trash of a media folder that is there; one that is away raises, it took its trash with it."""
    if not os.path.isdir(folder):
        raise FileNotFoundError(folder)
    return trash_of(folder)
