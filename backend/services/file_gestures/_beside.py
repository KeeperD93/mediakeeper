"""The files that go with a video: its subtitles, its pictures, its description and its trailers."""
import os
from collections import defaultdict
from collections.abc import Iterable
from pathlib import Path
from typing import NamedTuple

from constants.video_files import VIDEO_SUFFIXES
from services.media_names import extra_of
from services.opensubtitles._external import is_subtitle_of

_PICTURES = frozenset({".jpg", ".jpeg", ".png", ".webp", ".tbn", ".gif", ".bmp"})
_ABOUT = ".nfo"


class Beside(NamedTuple):
    # Those that are its own.
    own: list[Path]
    # Those it has in common with videos of the very same name, all of these told: they only go when all of them do.
    shared: list[tuple[Path, frozenset[Path]]]
    # Those that start with its name and stay where they are: nothing says that they are its own.
    left: list[Path]


def _goes_with(video: str, file: Path) -> bool:
    """Whether a file is named after the video of this name, its extension left out."""
    suffix = file.suffix.lower()
    if suffix == _ABOUT:
        return file.stem == video
    if _is_video(file):
        return extra_of(file.stem, {video}) is not None
    if suffix in _PICTURES:
        # "Movie-poster.jpg", "Movie-thumb.png": what follows the dash is up to whoever wrote it.
        return file.stem == video or file.stem.startswith(video + "-")
    return is_subtitle_of(video, file)


def _is_video(file: Path) -> bool:
    return file.suffix.lower() in VIDEO_SUFFIXES


def is_text(name: str) -> bool:
    """Whether a name can be told and written down: Linux takes any, even one that is no UTF-8."""
    try:
        name.encode()
        return True
    except UnicodeEncodeError:
        return False


def told_name(path: Path) -> str:
    """A name as it can be told, whatever it is made of."""
    return path.name.encode(errors="replace").decode()


def files_beside(videos: Iterable[Path]) -> dict[Path, Beside]:
    """What goes with each of these videos, their folders read once each.

    Of two videos it could go with, the one of the longer name has it: "Movie 2.fr.srt" is not of "Movie". When two
    bear the very same name, an old version and a new one, it is of both: nobody can tell which it was made for.
    """
    wanted = defaultdict(list)
    for video in videos:
        wanted[video.parent].append(video)
    return {
        video: found
        for folder, some in wanted.items()
        for video, found in _in_folder(folder, some).items()
    }


def _is_file(entry: os.DirEntry) -> bool:
    """A link that goes round in circles, or to a share that fell, is none: it must not stop the others."""
    try:
        return entry.is_file()
    except OSError:
        return False


def _in_folder(folder: Path, videos: list[Path]) -> dict[Path, Beside]:
    found = {video: Beside([], [], []) for video in videos}
    with os.scandir(folder) as entries:
        entries = [entry for entry in entries if _is_file(entry)]
    # A link stands for a file of another folder: it goes with a video that is one itself, and is told beside another.
    is_linked = {Path(entry.path) for entry in entries if entry.is_symlink()}
    takes_links = any(video in is_linked for video in videos)
    files = sorted(Path(entry.path) for entry in entries)
    there = {file.stem for file in files if _is_video(file)}
    stems = defaultdict(list)
    extras = {}
    for file in filter(_is_video, files):
        # "Movie-trailer.mkv" is an extra of "Movie.mkv", and a video like any other when there is none.
        video = extra_of(file.stem, there)
        if video:
            extras[file.stem] = video
        else:
            stems[file.stem].append(file)
    # The longest first: it is the one a file goes with.
    names = sorted(stems, key=len, reverse=True)
    for file in files:
        if file.stem in stems and _is_video(file):
            continue
        # A name that is no text cannot be written down, nor put back.
        some = names if is_text(file.name) else ()
        owner = next((name for name in some if file.name.startswith(name) and _goes_with(name, file)), None)
        if owner is None and some:
            # The subtitle of an extra goes where the extra does.
            owner = next((video for extra, video in extras.items() if is_subtitle_of(extra, file)), None)
        if owner is not None and (takes_links or file not in is_linked):
            versions = frozenset(stems[owner])
            for video in versions & found.keys():
                if len(versions) == 1:
                    found[video].own.append(file)
                else:
                    found[video].shared.append((file, versions))
            continue
        closest = next((name for name in names if file.name.startswith(name) and not file.name[len(name)].isalnum()), None)
        for video in found.keys() & stems.get(closest or "", ()):
            found[video].left.append(file)
    return found
