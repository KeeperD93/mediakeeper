"""What makes a file a version of a title that may stay alone. Asked before a copy leaves its place, and again before
the trash lets it go for good: one rule, or the last film would go by the door that asks less."""
import os
import stat
import time
from pathlib import Path

from constants import duplicate_errors as errs
from constants.video_files import VIDEO_SUFFIXES

# Being copied, or just remuxed: a file is left this long to become whole.
RECENT_WRITE_S = 300
# A version this many times smaller than the one that leaves is taken for a copy cut
# short, even of the size shown: the media server may have scanned it as it is
# (80 GB still leaves room for 400 MB).
STUB_RATIO = 200
# Two mounts of one share may round the same date differently.
_SAME_DATE_NS = 2 * 10**9


def is_alike(info: os.stat_result, weight: int, date: int) -> bool:
    """Whether a file has this weight, to the byte, and this date, in nanoseconds."""
    return info.st_size == weight and abs(info.st_mtime_ns - date) <= _SAME_DATE_NS


def _files_of(path: Path, info: os.stat_result) -> list[tuple[Path, os.stat_result]]:
    """The file itself, or all those of a disc kept as a folder."""
    if stat.S_ISDIR(info.st_mode):
        return [(file, file.stat()) for file in path.rglob("*") if file.is_file()]
    return [(path, info)]


def _videos_of(files: list[tuple[Path, os.stat_result]]) -> list[os.stat_result]:
    """Hidden files are temporary: the copies the track removal keeps, unfinished ones."""
    return [
        info for file, info in files
        if info.st_size > 0 and file.suffix.lower() in VIDEO_SUFFIXES and not file.name.startswith(".")
    ]


def weight_of(path: Path) -> int:
    """What a version weighs by its videos alone: the media server writes the descriptions and the pictures beside
    those of a disc anew when it likes."""
    return sum(info.st_size for info in _videos_of(_files_of(path, path.stat())))


def why_not_whole(
    path: Path, info: os.stat_result, shown_size: int, leaving: int, *, by_its_videos: bool = False,
) -> str | None:
    """What keeps a file from standing for the title, ``None`` for a whole video. A disk that refuses raises.

    ``shown_size``: what it weighed when it was chosen to stay, 0 when the media server gives none, ``by_its_videos``
    when ``weight_of`` said it. ``leaving``: what the copy that leaves weighs."""
    files = _files_of(path, info)
    videos = _videos_of(files)
    if not videos:
        return errs.NO_OTHER_COPY
    if any(abs(time.time() - info.st_mtime) < RECENT_WRITE_S for _, info in files):
        return errs.COPY_RECENT
    size = sum(info.st_size for _, info in files)
    counted = sum(info.st_size for info in videos) if by_its_videos else size
    # What the media server counts of a folder is unknown, but never more than it holds.
    if shown_size and (counted < shown_size if len(files) > 1 else counted != shown_size):
        return errs.COPY_CHANGED
    return errs.COPY_NOT_VERIFIED if size * STUB_RATIO < leaving else None
