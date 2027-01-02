"""A version kept that got another name in its folder, known again by its weight and its date."""
import os
from pathlib import Path

from constants.video_files import VIDEO_SUFFIXES
from services.duplicate_whole import is_alike

from ._disks import one_more_read

type Videos = list[tuple[str, os.stat_result]]


def videos_in(folder: Path) -> Videos:
    """A link is none: what it leads to is in another folder, or there already."""
    videos = []
    with os.scandir(folder) as found:
        for entry in found:
            if os.path.splitext(entry.name)[1].lower() in VIDEO_SUFFIXES and entry.is_file(follow_symlinks=False):
                videos.append((entry.path, entry.stat(follow_symlinks=False)))
                one_more_read()
    return videos


def alike(videos: Videos, weight: int, date: int) -> list[Path]:
    return [Path(path) for path, info in videos if is_alike(info, weight, date)]


def date_of(version: Path) -> int:
    """What its card says of a version kept for it to be found under another name, 0 when nothing tells it from the
    others: a disc kept as a folder, or a video as heavy and of the same date beside it, like the next part of a film."""
    try:
        info = version.stat()
        return info.st_mtime_ns if alike(videos_in(version.parent), info.st_size, info.st_mtime_ns) == [version] else 0
    except OSError:
        return 0
