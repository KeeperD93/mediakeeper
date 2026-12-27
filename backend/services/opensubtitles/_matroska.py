"""What ffmpeg does not carry over from a Matroska file, read in the file itself.

ffmpeg 7.1 knows nothing of the element that holds a full language tag
("fr-CA" beside "fre"): it drops it, and ffprobe cannot tell. It also turns a
cover, an attached image, into a video track.
"""
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from ._tracks import one_code

_EBML = b"\x1a\x45\xdf\xa3"
_SEGMENT = 0x18538067
_TRACKS = 0x1654AE6B
_TRACK_ENTRY = 0xAE
_LANGUAGE = 0x22B59C
_LANGUAGE_TAG = 0x22B59D
_CLUSTER = 0x1F43B675  # the film itself: the tracks are described before it
_DEFAULT_LANGUAGE = "eng"  # what Matroska means by no language at all
_TRACKS_MAX_BYTES = 16 * 1024 * 1024


class _Unreadable(ValueError):
    pass


@dataclass(frozen=True)
class Loss:
    """What a remux would lose, for the journal.

    ``regions``: the full tags it comes down to, « fr-CA » left as « fre », when nothing else
    would go. Whoever asks may then accept it."""

    what: str
    regions: tuple[str, ...] = ()


def _number(file: BinaryIO, *, keep_marker: bool) -> int:
    """One variable-length number: the leading zeros of its first byte give its length."""
    first = file.read(1)
    if not first or first[0] == 0:
        raise _Unreadable
    length = 9 - first[0].bit_length()
    rest = file.read(length - 1)
    if len(rest) < length - 1:
        raise _Unreadable
    value = int.from_bytes(first + rest)
    return value if keep_marker else value & ((1 << 7 * length) - 1)


def _elements(file: BinaryIO, end: int | None = None) -> Iterator[tuple[int, int]]:
    """The identifier and size of each element, its content being next in *file*."""
    while end is None or file.tell() < end:
        yield _number(file, keep_marker=True), _number(file, keep_marker=False)


def _read_tracks(file: BinaryIO) -> list[tuple[str, str]]:
    for element, size in _elements(file):
        if element == _TRACKS:
            if size > _TRACKS_MAX_BYTES:
                raise _Unreadable
            end = file.tell() + size
            break
        if element == _CLUSTER:
            raise _Unreadable
        if element != _SEGMENT:  # the segment holds all the rest: go in
            file.seek(size, 1)
    languages = []
    for element, size in _elements(file, end):
        entry_end = file.tell() + size
        if element == _TRACK_ENTRY:
            texts = {_LANGUAGE: _DEFAULT_LANGUAGE, _LANGUAGE_TAG: ""}
            for field, length in _elements(file, entry_end):
                content = file.read(length)
                if field in texts:
                    texts[field] = content.rstrip(b"\0").decode("ascii", errors="replace")
            languages.append((texts[_LANGUAGE], texts[_LANGUAGE_TAG]))
        file.seek(entry_end)
    return languages


def lost_by_ffmpeg(path: Path, probe: dict, dropped: list[int]) -> Loss | None:
    """What a remux of *path* would lose besides the *dropped* tracks, ``None`` if nothing."""
    with path.open("rb") as file:
        if file.read(4) != _EBML:
            return None
        file.seek(0)
        try:
            languages = _read_tracks(file)
        except _Unreadable:
            return Loss("its description of the tracks, which could not be read")
    covers = [s for s in probe.get("streams", []) if s.get("disposition", {}).get("attached_pic")]
    tracks = [s for s in probe.get("streams", []) if s not in covers and s.get("codec_type") != "attachment"]
    # ffprobe skips a track of a kind it does not know: its numbers are then not
    # those of the file, and the track that leaves cannot be told from the others.
    leaving = dropped if len(tracks) == len(languages) else []
    # Only the plain language stays: "fre" says less than "fr-CA".
    shortened = {
        index: (language, tag) for index, (language, tag) in enumerate(languages)
        if index not in leaving and one_code(tag) not in ("", one_code(language))
    }
    for index, (language, tag) in shortened.items():
        # Said nowhere else, or as another one: more than its region would go.
        if one_code(tag.split("-")[0]) != one_code(language):
            return Loss(f"the language of track {index} ({tag})")
    if covers:
        return Loss("its cover")
    if not shortened:
        return None
    regions = tuple(dict.fromkeys(tag for _, tag in shortened.values()))
    return Loss(f"the region of tracks {', '.join(map(str, shortened))} ({', '.join(regions)})", regions)
