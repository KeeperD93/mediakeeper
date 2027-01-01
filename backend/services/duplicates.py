"""Copies of one title: the list the Duplicates screen shows, and their safe deletion."""
import asyncio
import logging
import os
import stat
import time
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from typing import NamedTuple

from sqlalchemy.ext.asyncio import AsyncSession

from constants import duplicate_errors as errs
from constants.video_files import VIDEO_SUFFIXES
from services.duplicate_trash import put, size_of
from services.duplicate_versions import sort_versions, why_not_copies
from services.emby import scan_duplicates
from services.media_manager import _ensure_within_media_roots, delete_file
from services.media_manager._claims import claim, in_use
from services.media_manager._io import _sync_delete
from services.media_manager._paths import _entry_within_media_roots
from services.path_config import is_in_trash

logger = logging.getLogger("mediakeeper.duplicates")

LIST_TTL_S = 300
_cache: dict = {"items": None, "at": 0.0}
# Counts the deletions: a list asked before one must not be kept after it.
_deletions = 0
_deletion_lock = asyncio.Lock()

# A volume that no longer answers blocks the thread reading it for good: these
# have their own, so that the rest of the server keeps its threads.
_disk_threads = ThreadPoolExecutor(max_workers=2, thread_name_prefix="duplicates-disk")
DISK_TIMEOUT_S = 15

# Being copied, or just remuxed: a file is left this long to become whole.
RECENT_WRITE_S = 300
# A version this many times smaller than the one that leaves is taken for a copy cut
# short, even of the size shown: the media server may have scanned it as it is
# (80 GB still leaves room for 400 MB).
STUB_RATIO = 200
# Two mounts of one share may round the same date differently.
_SAME_DATE_NS = 2 * 10**9
# A pool of disks, or a network share, may go on naming a file this long after it went.
LATE_NAMES_S = 2


class _Copy(NamedTuple):
    """What the disk says of a path named by the media server."""

    path: Path | None  # None: outside the media folders, or in the trash
    stat: os.stat_result | None = None  # None: gone, or unreadable
    gone: bool = False


class Told(NamedTuple):
    """What the user was told before they agreed."""

    difference: bool = False  # the version kept is another programme
    languages: Iterable[str] = ()  # those that go with the copy, and no other
    every_kept: bool = False  # all the versions named stay, not one of them at least
    for_good: bool = False  # deleted, not put in the trash


NOTHING_TOLD = Told()


async def _on_disk[T](read: Callable[..., T], *args) -> T:
    """Read the disk without ever waiting long for it: raises ``TimeoutError``."""
    reading = asyncio.get_running_loop().run_in_executor(_disk_threads, read, *args)
    return await asyncio.wait_for(reading, DISK_TIMEOUT_S)


async def list_duplicates(db: AsyncSession, force: bool = False) -> list | None:
    """The titles with several copies, as the media server last named them. ``None`` when it
    named nothing: not kept, the next call asks again."""
    if not force and _cache["items"] is not None and time.monotonic() - _cache["at"] < LIST_TTL_S:
        return _cache["items"]
    deletions = _deletions
    named = await scan_duplicates(db)
    if named is None:
        return None
    try:
        items = await _on_disk(_with_real_copies, named)
    except TimeoutError:
        logger.warning("[DUPLICATES] The disk does not answer, list given without looking at the files")
        items = _with_real_copies(named, look_up=lambda _path: _Copy(None))
    if deletions == _deletions:
        _cache.update(items=items, at=time.monotonic())
    return items


def forget_list() -> None:
    global _deletions
    _deletions += 1
    _cache["items"] = None


async def delete_copy(target: dict, kept: list[dict], told: Told = NOTHING_TOLD) -> dict:
    """Put one copy in the trash, or delete it for good, once one of the ``kept`` ones was seen whole on the disk, or
    all when told so. ``size``: what left its place.

    Both are as the screen showed them: ``path``, ``size_bytes``, ``duration_s``, ``audio``, and the ``title`` of the
    copy."""
    # One at a time: two requests must not each rely on the copy the other deletes.
    async with _deletion_lock:
        try:
            result = await _delete_alone(target, kept, told)
        except TimeoutError:
            result = {"error": errs.COPY_NOT_VERIFIED}
        finally:
            forget_list()
    if "error" in result:
        logger.warning("[DUPLICATES] Not deleted (%s): %r", result["error"], target["path"])
    else:
        logger.info("[DUPLICATES] %s: %r", "Deleted" if told.for_good else "In the trash", target["path"])
    return result


async def _delete_alone(target: dict, kept: list[dict], told: Told) -> dict:
    """Check then delete, while no move, rename or track removal works on any of these files."""
    copy, versions = await _on_disk(_places, target, kept)
    if copy is None:
        return {"error": errs.PATH_NOT_ALLOWED}
    if in_use(copy, *versions):
        return {"error": errs.ITEM_BUSY}
    # One that holds the copy, or is in it, vouches for nothing: claimed, it would refuse the deletion.
    with claim(*(version for version in versions if not _overlap(version, copy))):
        with claim(copy):
            refusal = await _on_disk(_why_it_stays, target, kept, told)
        if refusal:
            return {"error": refusal}
        sizes: list[int] = []

        def leave(hidden: Path) -> str | None:
            sizes.append(size_of(hidden))
            if told.for_good:
                return _sync_delete(hidden)
            return put(hidden, copy, target.get("title", ""), _standing(target, kept, told, hidden), every=told.every_kept)

        # Claims the copy again before anything else can run.
        result = await delete_file(target["path"], partial(_why_it_comes_back, target, kept, told), leave)
        return result if "error" in result else {**result, "size": sizes[0]}


def _places(target: dict, kept: list[dict]) -> tuple[Path | None, set[Path]]:
    """Where a deletion works: the copy, then the versions kept, a link both by itself and where it leads."""
    versions = {
        place(other["path"]) for other in kept
        for place in (_entry_within_media_roots, _ensure_within_media_roots)
    }
    return _entry_within_media_roots(target["path"]), versions - {None}


def _overlap(a: Path, b: Path) -> bool:
    return a == b or a in b.parents or b in a.parents


def _look_up(path: str) -> _Copy:
    real = _ensure_within_media_roots(path)
    # What waits in the trash leaves one day: it is no copy to keep, nor one to delete from here.
    if real is None or is_in_trash(path) or is_in_trash(real):
        return _Copy(None)
    try:
        return _Copy(real, real.stat())
    except (FileNotFoundError, NotADirectoryError):
        return _Copy(real, gone=True)
    except (OSError, ValueError) as exc:
        logger.warning("[DUPLICATES] Unreadable %r: %s", path, exc)
        return _Copy(real)


def _alike(a: os.stat_result, b: os.stat_result) -> bool:
    return a.st_size == b.st_size and abs(a.st_mtime_ns - b.st_mtime_ns) <= _SAME_DATE_NS


def _same_file(a: os.stat_result, b: os.stat_result) -> bool:
    """One file under two names: a link, a hard link, a folder mounted twice.

    ``os.path.samefile`` also wants the same device number, which a second
    mount of the same share may not have."""
    return a.st_ino == b.st_ino and _alike(a, b)


def _why_it_comes_back(target: dict, kept: list[dict], told: Told, hidden: Path) -> str | None:
    """Asked once the copy is out of sight. A pool of disks numbers its files its own way: seen through it and on
    its disk, one film passes for two, until the version kept goes with the copy."""
    name, versions = _named(target)["name"], [(other, _look_up(other["path"])) for other in kept]
    others = [
        (other, version) for other, version in versions
        if not (version.path and version.path.name == name and _shows(version.path.parent, hidden.name))
    ]
    # One that was told to stay would go with the copy.
    if len(others) < len(versions):
        return errs.SAME_FILE
    if any(version.stat and _alike(version.stat, hidden.lstat()) for _, version in others):
        time.sleep(LATE_NAMES_S)
    refusal = _why_it_stays(target, [other for other, _ in others], told, hidden)
    # It was there a moment ago: it went with the copy.
    return errs.SAME_FILE if refusal == errs.NO_OTHER_COPY else refusal


def _shows(folder: Path, name: str) -> bool:
    """Read from the list of the folder: asked by name, a pool of disks may answer from memory."""
    try:
        return name in os.listdir(folder)
    except OSError:
        return False


def _files_of(copy: _Copy) -> list[tuple[Path, os.stat_result]]:
    """The file itself, or all those of a disc kept as a folder."""
    if stat.S_ISDIR(copy.stat.st_mode):
        return [(file, file.stat()) for file in copy.path.rglob("*") if file.is_file()]
    return [(copy.path, copy.stat)]


def _why_not_whole(copy: _Copy, shown_size: int, target: _Copy) -> str | None:
    """What keeps a file from standing for the title, ``None`` for a whole video.

    ``shown_size`` is 0 when the media server gives none."""
    files = _files_of(copy)
    videos = [
        info for file, info in files
        # Hidden files are temporary: the copies the track removal keeps, unfinished ones.
        if info.st_size > 0 and file.suffix.lower() in VIDEO_SUFFIXES and not file.name.startswith(".")
    ]
    if not videos:
        return errs.NO_OTHER_COPY
    if any(abs(time.time() - info.st_mtime) < RECENT_WRITE_S for _, info in files):
        return errs.COPY_RECENT
    size = sum(info.st_size for _, info in files)
    # What the media server counts of a folder is unknown, but never more than it holds.
    if shown_size and (size < shown_size if len(files) > 1 else size != shown_size):
        return errs.COPY_CHANGED
    leaving = sum(info.st_size for _, info in _files_of(target))
    return errs.COPY_NOT_VERIFIED if size * STUB_RATIO < leaving else None


def _why_it_does_not_vouch(copy: _Copy, shown_size: int, target: _Copy) -> str | None:
    """What keeps ``copy`` from being a version left once ``target`` is deleted."""
    if copy.gone:
        return errs.NO_OTHER_COPY
    if copy.stat is None:
        return errs.COPY_NOT_VERIFIED
    if _same_file(copy.stat, target.stat) or _overlap(copy.path, target.path):
        return errs.NO_OTHER_COPY
    try:
        return _why_not_whole(copy, shown_size, target)
    except OSError as exc:
        logger.warning("[DUPLICATES] Unreadable %r: %s", str(copy.path), exc)
        return errs.COPY_NOT_VERIFIED


def _standing(target: dict, kept: list[dict], told: Told, hidden: Path) -> list[Path]:
    """The versions that stand for the copy, as the last check has just found them, or all those told to stay: the
    trash only lets it go while they are there."""
    same = [other for other in kept if why_not_copies(_named(target), _named(other)) is None]
    copy, versions = _look_up(str(hidden)), [(_look_up(other["path"]), other["size_bytes"]) for other in same or kept]
    return [
        version.path for version, size in versions
        if version.path and (told.every_kept or _why_it_does_not_vouch(version, size, copy) is None)
    ]


def _why_it_stays(target: dict, kept: list[dict], told: Told, place: Path | None = None) -> str | None:
    """The code that keeps a copy on the disk, ``None`` when it may go. ``place``: where it is now, when not under its name."""
    same = [other for other in kept if why_not_copies(_named(target), _named(other)) is None]
    if not same and not told.difference:
        return errs.DIFFERENT_VERSION
    # Another programme only vouches where there is no copy of this one.
    kept = same or kept
    copy = _look_up(str(place or target["path"]))
    if copy.path is None:
        return errs.PATH_NOT_ALLOWED
    if copy.gone:
        return errs.NOT_FOUND
    if copy.stat is None:
        return errs.COPY_NOT_VERIFIED
    verdicts = [(other, _why_it_does_not_vouch(_look_up(other["path"]), other["size_bytes"], copy)) for other in kept]
    left = [other for other, refusal in verdicts if refusal is None]
    if len(left) >= (len(kept) if told.every_kept else 1):
        spoken = {language for other in left for language in other["audio"]}
        return None if spoken.union(told.languages).issuperset(target["audio"]) else errs.LANGUAGE_LOST
    refusals = {refusal for _, refusal in verdicts}
    # The one that leaves most hope first: waiting, detecting again.
    return next(
        code for code in (errs.COPY_RECENT, errs.COPY_CHANGED, errs.COPY_NOT_VERIFIED, errs.NO_OTHER_COPY)
        if code in refusals
    )


def _named(source: dict) -> dict:
    return {**source, "name": source["path"].replace("\\", "/").split("/")[-1]}


def _is_alias(path: str, copy: _Copy) -> bool:
    return copy.path is not None and str(copy.path) != os.path.normpath(path)


def _real_copies(sources: list[dict], copies: dict[str, _Copy]) -> list[dict]:
    """The sources without the files already gone, nor the other names of a listed one."""
    if not any(copies[source["path"]].stat for source in sources):
        # None is where the media server says: it names them otherwise, nothing can be told.
        return sources
    kept: list[dict] = []
    seen: list[os.stat_result] = []
    # The file before its links, so that a link never stands for the file it leads to.
    for source in sorted(sources, key=lambda s: _is_alias(s["path"], copies[s["path"]])):
        copy = copies[source["path"]]
        if copy.gone or (copy.stat and any(_same_file(copy.stat, other) for other in seen)):
            continue
        if copy.stat:
            seen.append(copy.stat)
        kept.append(source)
    return kept


def _as_listed(item: dict, sources: list[dict]) -> dict:
    """An item as the screen shows it. ``copies`` counts what the media server
    named, whatever the disk says: the titles to ignore are remembered with it."""
    numbered, differs_by = sort_versions(sources)
    return {**item, "sources": numbered, "copies": len(item["sources"]), "differs_by": differs_by}


def _with_real_copies(items: list[dict], look_up: Callable[[str], _Copy] = _look_up) -> list[dict]:
    copies = {source["path"]: look_up(source["path"]) for item in items for source in item["sources"]}
    listed = [_as_listed(item, _real_copies(item["sources"], copies)) for item in items]
    listed = [item for item in listed if len(item["sources"]) > 1]

    def file_id(source: dict) -> tuple:
        info = copies[source["path"]].stat
        return (info.st_ino, info.st_size) if info else (source["path"],)

    titles: dict[tuple, list[str]] = {}
    for item in listed:
        for source in item["sources"]:
            titles.setdefault(file_id(source), []).append(item["title"])
    for item in listed:
        for source in item["sources"]:
            # A file kept for one title must not go with the copies of another.
            source["shared"] = source["shared"] or len(titles[file_id(source)]) > 1
    return listed
