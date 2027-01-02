"""Ask the disk of each media folder in threads of its own: one that no longer answers holds them for good, and the
trashes of the others stay within reach."""
import asyncio
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

_threads: dict[str, ThreadPoolExecutor] = {}
# By media folder: when its disk last gave something to whoever asked.
_heard: dict[str, float] = {}
_reader = threading.local()


def one_more_read() -> None:
    """Said after each file by what reads many: as long as they come, a disk is slow, not silent."""
    if folder := getattr(_reader, "folder", None):
        _heard[folder] = time.monotonic()


def _read[T](folder: str, work: Callable[..., T], *args) -> T:
    _reader.folder = folder
    try:
        return work(*args)
    finally:
        one_more_read()


async def ask[T](folder: str, work: Callable[..., T], *args, seconds: float | None) -> T:
    """Raises ``TimeoutError`` once the disk has given nothing for so many ``seconds``, to this question or to another.
    ``None`` for a gesture of the page: once begun, it is seen through."""
    if folder not in _threads:
        _threads[folder] = ThreadPoolExecutor(max_workers=2, thread_name_prefix="duplicates-trash")
    asked = time.monotonic()
    answer = asyncio.get_running_loop().run_in_executor(_threads[folder], _read, folder, work, *args)
    try:
        while seconds is not None and not answer.done():
            left = max(asked, _heard.get(folder, asked)) + seconds - time.monotonic()
            if left <= 0:
                raise TimeoutError
            await asyncio.wait({answer}, timeout=left)
        return await answer
    finally:
        answer.cancel()  # what still waits for a thread must not begin once nobody waits for it
