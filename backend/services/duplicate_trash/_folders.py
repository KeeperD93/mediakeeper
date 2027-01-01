"""Ask the disk of each media folder in threads of its own: one that no longer answers holds them for good, and the
trashes of the others stay within reach."""
import asyncio
import logging
import os
from collections.abc import Callable, Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from services.media_manager import _ensure_within_media_roots
from services.path_config import is_in_trash

from ._trash import size_of, trash_of

logger = logging.getLogger("mediakeeper.duplicates")

ANSWER_TIMEOUT_S = 15
_threads: dict[str, ThreadPoolExecutor] = {}


async def ask[T](folder: str, work: Callable[..., T], *args, seconds: float | None) -> T:
    """``seconds`` is ``None`` for a gesture of the page: once begun, it is seen through."""
    if folder not in _threads:
        _threads[folder] = ThreadPoolExecutor(max_workers=2, thread_name_prefix="duplicates-trash")
    answer = asyncio.get_running_loop().run_in_executor(_threads[folder], work, *args)
    return await asyncio.wait_for(answer, seconds)


async def ask_each[T](folders: Iterable[str], work: Callable[..., T], *args) -> dict[str, T | None]:
    """What ``work`` finds in each of these media folders, ``None`` for one that is away or does not answer."""
    async def one(folder: str) -> T | None:
        try:
            return await ask(folder, work, folder, *args, seconds=ANSWER_TIMEOUT_S)
        except OSError as exc:  # a ``TimeoutError`` is one
            logger.warning("[DUPLICATES] No answer from the media folder %r: %r", folder, exc)
            return None

    asked = list(folders)
    return dict(zip(asked, await asyncio.gather(*map(one, asked)), strict=True))


async def still_there(paths: Iterable[str], answers: Mapping[str, object]) -> set[str]:
    """Those of these versions that are at their place. ``answers``: what each media folder has just said, for one
    that said nothing not to be waited for twice."""
    wanted = set(paths)
    if not wanted:
        return set()
    awake = [folder for folder, answer in answers.items() if answer is not None]
    return set().union(*(found for found in (await ask_each(awake, _standing, wanted)).values() if found))


def _standing(folder: str, paths: set[str]) -> set[str]:
    root = os.path.realpath(folder)
    # Told apart by their names first: a path of another folder would have its disk answer here.
    return {path for path in paths if path.startswith(root + os.sep) and _holds_something(path, root)}


def _holds_something(path: str, root: str) -> bool:
    real = _ensure_within_media_roots(path, [Path(root)])
    if real is None or is_in_trash(real):
        return False
    try:
        return size_of(real) > 0
    except OSError:
        return False


def trash_in(folder: str) -> Path | None:
    """The trash of a media folder that is there; one that is away raises, it took its trash with it."""
    if not os.path.isdir(folder):
        raise FileNotFoundError(folder)
    return trash_of(folder)
