"""What the media server reads of the places of the media: titles are kept where it does, and only go through elsewhere."""
import unicodedata
from collections.abc import Mapping, Sequence
from pathlib import Path

from services.emby.library import LibraryFolder
from services.emby.paths import path_names


def kinds_of(places: Mapping[str, Path], libraries: Sequence[LibraryFolder]) -> dict[str, frozenset[bool]] | None:
    """The kinds of titles the media server finds in each place, ``True`` for shows, and none where it does not look.

    It may see them under another root, or hold several in one: names are compared from the end. ``None`` when nothing
    can be said: no library, or one that is like no place, which could be any of those left.
    """
    names = {key: _names_of(root.as_posix()) for key, root in places.items()}
    found: dict[str, set[bool]] = {key: set() for key in places}
    for library in libraries:
        keys = _places_of(names, _names_of(library.path))
        if not keys:
            return None
        for key in keys:
            found[key] |= {True, False} if library.is_series is None else {library.is_series}
    return {key: frozenset(kinds) for key, kinds in found.items()} if libraries else None


def _names_of(path: str) -> tuple[str, ...]:
    return tuple(unicodedata.normalize("NFC", name).casefold() for name in path_names(path))


def _places_of(places: Mapping[str, tuple[str, ...]], library: tuple[str, ...]) -> list[str]:
    """The place that is this library, as far as the end of their paths tells, else those that hold it, or are in it."""
    tails = {key: _common_tail(names, library) for key, names in places.items()}
    longest = max(tails.values(), default=0)
    if longest:
        return [key for key, tail in tails.items() if tail == longest]
    return [
        key for key, names in places.items()
        if names and library and (names[-1] in library[1:-1] or library[-1] in names[1:-1])
    ]


def _common_tail(one: Sequence[str], other: Sequence[str]) -> int:
    count = 0
    for left, right in zip(reversed(one), reversed(other), strict=False):
        if left != right:
            break
        count += 1
    return count


__all__ = ["kinds_of"]
