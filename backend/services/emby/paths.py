"""The file behind an Emby item: where it sits, and the name a rename leaves alone.

Shared by the collector, which keeps the file name of each play, and by the
relink of recreated titles, which pairs the history back onto it.
"""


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
