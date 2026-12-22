"""Copies of one title: the list the Duplicates screen shows, and their safe deletion."""
import asyncio
import logging
import os
import stat
import time
from pathlib import Path
from typing import NamedTuple

from sqlalchemy.ext.asyncio import AsyncSession

from constants import duplicate_errors as errs
from services.emby import get_duplicates
from services.media_manager import _ensure_within_media_roots, delete_file

logger = logging.getLogger("mediakeeper.duplicates")

LIST_TTL_S = 300
_cache: dict = {"items": None, "at": 0.0}
# Counts the deletions: a list asked before one must not be kept after it.
_deletions = 0
_deletion_lock = asyncio.Lock()


class _Copy(NamedTuple):
    """What the disk says of a path named by the media server."""

    path: Path | None  # None: outside the media folders
    stat: os.stat_result | None = None  # None: gone, or unreadable
    gone: bool = False
    empty: bool = False


async def list_duplicates(db: AsyncSession, force: bool = False) -> list:
    """The titles with several copies, as the media server last named them."""
    if not force and _cache["items"] is not None and time.monotonic() - _cache["at"] < LIST_TTL_S:
        return _cache["items"]
    deletions = _deletions
    items = await asyncio.to_thread(_with_real_copies, await get_duplicates(db))
    if deletions == _deletions:
        _cache.update(items=items, at=time.monotonic())
    return items


def _forget_list() -> None:
    global _deletions
    _deletions += 1
    _cache["items"] = None


async def delete_copy(path: str, kept: list[str]) -> dict:
    """Delete one copy, once one of the ``kept`` ones was seen on the disk."""
    # One at a time: two requests must not each rely on the copy the other deletes.
    async with _deletion_lock:
        try:
            refusal = await asyncio.to_thread(_why_it_stays, path, kept)
            if refusal:
                logger.warning("[DUPLICATES] Kept (%s): %r", refusal, path)
                return {"error": refusal}
            result = await delete_file(path)
            logger.info("[DUPLICATES] Deleted %r: %s", path, result.get("error") or "OK")
            return result
        finally:
            _forget_list()


def _look_up(path: str) -> _Copy:
    real = _ensure_within_media_roots(path)
    if real is None:
        return _Copy(None)
    try:
        info = real.stat()
        # A folder is a disc kept as such.
        empty = not any(real.iterdir()) if stat.S_ISDIR(info.st_mode) else info.st_size == 0
        return _Copy(real, info, empty=empty)
    except (FileNotFoundError, NotADirectoryError):
        return _Copy(real, gone=True)
    except OSError as exc:
        logger.warning("[DUPLICATES] Unreadable %r: %s", path, exc)
        return _Copy(real)


def _same_file(a: os.stat_result, b: os.stat_result) -> bool:
    """One file under two names: a link, a hard link, a folder mounted twice.

    ``os.path.samefile`` also wants the same device number, which a second
    mount of the same share may not have."""
    return (a.st_ino, a.st_size, a.st_mtime_ns) == (b.st_ino, b.st_size, b.st_mtime_ns)


def _survives(copy: _Copy, target: _Copy) -> bool:
    """Whether ``copy`` is still a version of the title once ``target`` is deleted."""
    return (
        copy.stat is not None
        and not copy.empty
        and not _same_file(copy.stat, target.stat)
        and target.path not in copy.path.parents
        and copy.path not in target.path.parents
    )


def _why_it_stays(path: str, kept: list[str]) -> str | None:
    """The code that keeps ``path`` on the disk, ``None`` when it may go."""
    target = _look_up(path)
    if target.path is None:
        return errs.PATH_NOT_ALLOWED
    if target.gone:
        return errs.NOT_FOUND
    if target.stat is None:
        return errs.COPY_NOT_VERIFIED
    copies = [_look_up(other) for other in kept]
    if any(_survives(copy, target) for copy in copies):
        return None
    if any(copy.stat is None and not copy.gone for copy in copies):
        return errs.COPY_NOT_VERIFIED
    return errs.NO_OTHER_COPY


def _is_alias(path: str, copy: _Copy) -> bool:
    return copy.path is not None and str(copy.path) != os.path.normpath(path)


def _real_copies(sources: list[dict]) -> list[dict]:
    """The sources without the files already gone, nor the other names of a listed one."""
    looked_up = [(source, _look_up(source["path"])) for source in sources]
    if not any(copy.stat for _, copy in looked_up):
        # None is where the media server says: it names them otherwise, nothing can be told.
        return sources
    # The file before its links, so that a link never stands for the file it leads to.
    looked_up.sort(key=lambda pair: _is_alias(pair[0]["path"], pair[1]))
    kept: list[dict] = []
    seen: list[os.stat_result] = []
    for source, copy in looked_up:
        if copy.gone or (copy.stat and any(_same_file(copy.stat, other) for other in seen)):
            continue
        if copy.stat:
            seen.append(copy.stat)
        kept.append(source)
    return kept


def _with_real_copies(items: list[dict]) -> list[dict]:
    # ``copies`` counts what the media server named, whatever the disk says: the
    # titles to ignore are remembered with it.
    listed = [
        {**item, "sources": _real_copies(item["sources"]), "copies": len(item["sources"])} for item in items
    ]
    return [item for item in listed if len(item["sources"]) > 1]
