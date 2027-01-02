"""A folder as the page shows it: what it holds, what the list leaves out, and the folders beside it."""
import logging
import os
from collections.abc import Iterator, Sequence
from pathlib import Path

from constants.duplicate_trash import TRASH_FOLDER
from constants.video_files import AMBIENCE_FOLDERS, BONUS_FOLDERS, DISC_FOLDERS
from services.media_manager import MEDIA_FOLDERS
from services.media_manager._io import _REBUILT_BY_THE_SYSTEM, _is_link
from services.media_manager._paths import _ensure_within_media_roots, _media_roots
from services.media_manager.files import _describe, _has_listable_name, by_name
from services.media_names import read_title, season_of_folder
from services.path_config import is_in_trash, is_path_within_backup_dir

logger = logging.getLogger("mediakeeper.file_manager")


def _entries(folder: Path) -> list[Path]:
    return sorted((one for one in folder.iterdir() if one.name not in _REBUILT_BY_THE_SYSTEM | {TRASH_FOLDER}), key=by_name)


def _line(entry: Path) -> dict | None:
    """A video or a folder, which also says the season it is for; ``None`` for the rest."""
    line = _describe(entry)
    if line and line["type"] == "folder":
        line["season"] = season_of_folder(entry.name)
    return line


def _leave_out(entry: Path) -> dict | None:
    """What the page says of an entry its list leaves out, ``None`` when even its name must not be told."""
    try:
        entry.name.encode()
        if is_path_within_backup_dir(entry.resolve(strict=False)):
            return None
        return {"name": entry.name, "path": str(entry), "size": None if entry.is_dir() else entry.lstat().st_size}
    except (OSError, RuntimeError, UnicodeEncodeError) as exc:
        logger.warning("[FOLDER] Entry not told: %r (%s)", entry, exc)
        return None


def _told(entries: Sequence[Path]) -> dict:
    """These entries, sorted between the list, what it leaves out, and what has no name to show."""
    items, others, unnamed = [], [], 0
    for entry in entries:
        line = _line(entry)
        other = None if line else _leave_out(entry)
        if line:
            items.append(line)
        elif other:
            others.append(other)
        else:
            unnamed += 1
    return {"items": items, "others": others, "unnamed": unnamed}


def _files_inside(folder: Path, unreadable: list[OSError], whole: list[Path]) -> Iterator[Path]:
    """Every file under a folder, in the order of the list. What a link leads to belongs to another one. ``whole``
    receives the folders that are one thing: their files are not to be named, nor taken out of them."""
    for root, folders, names in os.walk(folder, onerror=unreadable.append):
        place = Path(root)
        inside = [
            one for one in sorted((place / name for name in folders), key=by_name)
            if _has_listable_name(one.name) and not _is_link(one) and not is_path_within_backup_dir(one)
        ]
        kept = [one for one in inside if _is_one_thing(one)]
        whole += kept
        folders[:] = [one.name for one in inside if one not in kept]
        yield from sorted((place / name for name in names if name not in _REBUILT_BY_THE_SYSTEM), key=by_name)


def _is_one_thing(folder: Path) -> bool:
    """Whether what a folder holds is to be left in it: a disc, or the extras of a film or of a show."""
    if folder.name.upper() in DISC_FOLDERS:
        return True
    try:
        # Straight in a place of the media, "Shorts" can be the folder of short films.
        known = AMBIENCE_FOLDERS if folder.parent in _media_roots() else BONUS_FOLDERS
        return folder.name.lower() in known and not _is_a_show(folder)
    except OSError:
        return True


def _is_a_show(folder: Path) -> bool:
    """Whether a folder that is named as extras are is a show of this name: it has seasons, and those around it none."""
    def has_seasons(one: Path) -> bool:
        return any(season_of_folder(inside.name) is not None for inside in one.iterdir() if inside.is_dir())

    return has_seasons(folder) and not has_seasons(folder.parent) and read_title(folder.parent.name, ()).year is None


def _together(folder: Path, opened: Sequence[str]) -> dict:
    """The files of several folders at once, each with the one it is in, and the files ticked beside them."""
    unreadable: list[OSError] = []
    files: list[Path] = []
    whole: list[Path] = []
    for name in opened:
        inside = _ensure_within_media_roots(str(folder / name))
        if inside is not None and not is_in_trash(inside) and inside.is_file():
            files.append(inside)
        elif inside is None or is_in_trash(inside) or not inside.is_dir():
            unreadable.append(NotADirectoryError(name))
        elif len(opened) > 1 and _is_one_thing(inside):
            # Ticked along with the others. Alone, it is opened on purpose.
            whole.append(inside)
        else:
            files.extend(_files_inside(inside, unreadable, whole))
    for reason in unreadable:
        logger.warning("[FOLDER] Not read: %s", reason)
    told = _told(files)
    for line in told["items"]:
        place = Path(line["path"]).parent
        line["folder"] = "/".join(place.relative_to(folder).parts) if place.is_relative_to(folder) else place.name
    told["others"] += filter(None, map(_leave_out, whole))
    return told | {"unreadable": len(unreadable)}


def _beside(folder: Path) -> list[dict]:
    """The folders of the same one, this one included: to go from a season to the next."""
    try:
        entries = _entries(folder.parent)
        return [
            {"name": one.name, "season": season_of_folder(one.name)}
            for one in entries if _has_listable_name(one.name) and one.is_dir() and not is_path_within_backup_dir(one)
        ]
    except OSError as exc:
        logger.warning("[FOLDER] Folders beside %r not read: %s", folder, exc)
        return []


def view_folder(folder_key: str, path: str, opened: Sequence[str]) -> dict:
    """What a folder holds, or an error code. With ``opened``, the files of these folders of it instead."""
    root = MEDIA_FOLDERS.get(folder_key)
    if not root:
        return {"error": "unknown_folder"}
    wanted = Path(root, *filter(None, path.split("/")))
    # Downstream, only the path that went through the barrier is used (CodeQL py/path-injection).
    folder = _ensure_within_media_roots(str(wanted))
    if folder is None or is_in_trash(folder):
        return {"error": "path_not_allowed"}
    if not folder.exists():
        return {"error": "directory_not_found"}
    if not folder.is_dir():
        return {"error": "not_a_directory"}
    try:
        told = _together(folder, opened) if opened else _told(_entries(folder)) | {"unreadable": 0}
    except PermissionError:
        return {"error": "permission_denied"}
    except OSError:
        logger.exception("[FOLDER] Not read: %r", folder)
        return {"error": "list_failed"}
    # By the way the page came, where a link would have brothers of its own.
    above = _ensure_within_media_roots(str(wanted.parent)) if path.strip("/") else None
    # ``here``: what to send a file to this folder with.
    return told | {"here": str(folder), "siblings": _beside(above / wanted.name) if above else []}
