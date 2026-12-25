"""The file behind an Emby item: where it sits, and the name a rename leaves alone.

Shared by the collector, which keeps the file name of each play, by the
relink of recreated titles, which pairs the history back onto it, and by
what looks for that file in the folders this container sees.
"""
import re
from pathlib import PurePosixPath, PureWindowsPath


def item_path(item: dict) -> str:
    """Where Emby says the file of this item sits.

    Its first media source carries the path of what is really played; the item's
    own ``Path`` answers for the titles Emby describes without media sources.
    """
    sources = item.get("MediaSources") or []
    first = sources[0].get("Path") if sources else None
    return first or item.get("Path") or ""


def item_file_name(item: dict) -> str:
    """The item's file name, without its folders, or ``""`` when Emby names no path.

    Renaming a folder changes every part of a path but the last: that part is
    what pairs a history row with the title the server recreated. Emby answers
    with its own separator, which is not the container's — both are cut, so a
    media server running on Windows stays readable from here.
    """
    path = item_path(item)
    if not path:
        return ""
    return path.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]


def path_names(path: str) -> tuple[str, ...]:
    """What a path starts from, then its folders and its file, on Windows or not.

    A share is a folder like the others: two of them may hold the same ones."""
    if PureWindowsPath(path).drive:
        return tuple(name for name in re.split(r"[\\/]+", path) if name)
    return PurePosixPath(path).parts
