"""The local file behind a path of the media server, when it names the media folders otherwise.

Asked before a deletion: a file is only given when nothing else could be the one. The rest of
its library tells as much as the file itself: a library that is not mounted here can have copies
of its files in another folder, that of the downloads for instance."""
import logging
import os
import time
from collections import defaultdict
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import NamedTuple

from services.emby.paths import path_names
from services.media_manager._io import _is_link
from services.media_manager._paths import _media_roots
from services.path_config import is_path_within_backup_dir

logger = logging.getLogger("mediakeeper.duplicates")

# The whole of the media folders is gone through: a proxy gives up on a request after a minute.
SEARCH_S = 40
# The deletions of one click come in several requests, that share what was found.
_FOUND_FOR_S = 120
# Of the files known in a library, one in so many may be missing here: gone since it was read.
_ONE_MISSING_IN = 10
# What they hold is deleted already, or a copy kept by the system.
_SYSTEM_FOLDERS = frozenset({"#recycle", "#snapshot", "$recycle.bin", "lost+found", "system volume information"})

type _Files = Mapping[tuple[str, int], set[Path]]


class FileUncertain(Exception):
    """A file may be the one, which is not enough to delete it. The message is for the log."""


class _Listed(NamedTuple):
    """A file as the media server lists it."""

    name_and_size: tuple[str, int]
    library: tuple[str, ...] | None  # The names of the folder of its library
    below: tuple[str, ...]  # From that folder to the file, all its names when it is in none


def named_otherwise(paths: Iterable[str]) -> bool:
    """Whether nothing is here where the media server says. A single one that is tells that both name
    their folders alike: a file that is not where it says is then nowhere else."""
    return not any(os.path.lexists(path) for path in paths)


class LocalFiles:
    """Finds here the files of the last list of duplicates. ``sizes``: by path, as the media
    server gives them. ``others``: files of the same libraries, that tell where these are.
    ``deleted``: the paths whose file was deleted from here since."""

    def __init__(
        self, sizes: Mapping[str, int], libraries: Iterable[str], others: Iterable[str], deleted: Iterable[str] = (),
    ) -> None:
        folders = sorted((path_names(folder) for folder in libraries), key=len, reverse=True)
        self._listed = {path: _listed(path_names(path), size, folders) for path, size in sizes.items()}
        self._held = {path: _listed(path_names(path), 0, folders) for path in others} | self._listed
        self.deleted = set(deleted) & self._listed.keys()
        self._files: _Files = {}
        self._folders: dict[tuple[tuple[str, ...] | None, Path], str] = {}
        self._trouble = ""
        self._searched_at: float | None = None

    def file_of(self, path: str, size: int) -> Path | None:
        """``None`` when no file has its name and its size, ``FileUncertain`` when one may be another."""
        asked = self._listed.get(path)
        if asked is None or not size or asked.name_and_size[1] != size:
            raise FileUncertain("its size is not known, or is not the one listed")
        files = self._search()
        here = files.get(asked.name_and_size)
        if not here:
            return None
        if len(here) > 1:
            raise FileUncertain(f"{len(here)} files have its name and its size")
        if sum(other.name_and_size == asked.name_and_size for other in self._listed.values()) > 1:
            raise FileUncertain("the media server names several files of its name and its size")
        [file] = here
        depth = len(asked.below)
        if file.parts[-depth:] != asked.below:
            raise FileUncertain(f"{file} is not in the same folders of a library")
        library = asked.library, Path(*file.parts[:-depth])
        if library not in self._folders:
            self._folders[library] = self._why_not_there(*library)
        if self._folders[library]:
            raise FileUncertain(self._folders[library])
        if not _has_size(file, size):
            raise FileUncertain(f"{file} changed just now")
        return file

    def not_deleted(self, items: list[dict]) -> list[dict]:
        """The titles without the files deleted from here, that the media server still names."""
        return [
            {**item, "sources": [source for source in item["sources"] if source["path"] not in self.deleted]}
            for item in items
        ]

    def as_here(self, target: dict, kept: list[dict]) -> tuple[dict, list[dict]]:
        """The copy to delete and those kept, by their local paths. The path of what is not found
        stays: outside the media folders, it is refused. ``FileUncertain`` is for the copy alone."""
        file = self.file_of(target["path"], target["size_bytes"])
        if file is None:
            return target, kept
        logger.info("[DUPLICATES] %r is %r here", target["path"], str(file))
        return {**target, "path": str(file)}, [self._kept_here(other) for other in kept]

    def _kept_here(self, other: dict) -> dict:
        try:
            file = self.file_of(other["path"], other["size_bytes"])
        except FileUncertain as exc:
            logger.warning("[DUPLICATES] Not certain which file is %r: %s", other["path"], exc)
            return other
        return {**other, "path": str(file)} if file else other

    def _why_not_there(self, library: tuple[str, ...] | None, folder: Path) -> str:
        """What says that ``folder`` is not where that library is here: its files are not in it."""
        held = [
            file.below for path, file in self._held.items() if file.library == library and path not in self.deleted
        ]
        missing = sum(not folder.joinpath(*below).exists() for below in held)
        if len(held) < 2 or missing * _ONE_MISSING_IN > len(held):
            return f"{missing} of {len(held)} files of its library are not in {folder}"
        return ""

    def _search(self) -> _Files:
        if self._searched_at is None or time.monotonic() - self._searched_at > _FOUND_FOR_S:
            self._folders = {}
            try:
                self._files, self._trouble = _files_named({other.name_and_size[0] for other in self._listed.values()}), ""
            except FileUncertain as exc:
                self._files, self._trouble = {}, str(exc)
            self._searched_at = time.monotonic()
        if self._trouble:
            raise FileUncertain(self._trouble)
        return self._files


def _listed(names: tuple[str, ...], size: int, folders: list[tuple[str, ...]]) -> _Listed:
    library = next((folder for folder in folders if names[:len(folder)] == folder and len(names) > len(folder)), None)
    return _Listed((names[-1], size), library, names[len(library or ()):])


def _files_named(names: set[str]) -> _Files:
    """Every file of the media folders that bears one of these names, wherever it is."""
    files = defaultdict(set)
    until = time.monotonic() + SEARCH_S
    roots = _media_roots()
    for root in roots:
        if any(other in root.parents for other in roots):
            continue
        for folder, folders, held in os.walk(root, onerror=_give_up):
            if time.monotonic() > until:
                raise FileUncertain("the media folders take too long to go through")
            if is_path_within_backup_dir(folder):
                folders.clear()
                continue
            folders[:] = [name for name in folders if _is_gone_through(Path(folder, name))]
            for name in names.intersection(held):
                file = Path(folder, name)
                try:
                    files[name, file.stat().st_size].add(file)
                except OSError as exc:
                    _give_up(exc)
    return files


def _is_gone_through(folder: Path) -> bool:
    """What a linked folder holds is found where it is, when that is in a media folder."""
    return folder.name[0] not in ".@" and folder.name.casefold() not in _SYSTEM_FOLDERS and not _is_link(folder)


def _has_size(file: Path, size: int) -> bool:
    try:
        return file.stat().st_size == size
    except OSError:
        return False


def _give_up(error: OSError) -> None:
    """What cannot be read may hold the file, what is gone does not."""
    if not isinstance(error, (FileNotFoundError, NotADirectoryError)):
        raise FileUncertain(f"{error.filename} cannot be read") from error
