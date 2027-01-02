"""Two folders of one name put together: what one holds goes to its place in the other, a line for each file."""
import os
from collections.abc import Iterator, Sequence
from pathlib import Path

from services.media_manager._io import _REBUILT_BY_THE_SYSTEM, _is_link
from services.media_manager._paths import _entry_within_media_roots, _must_stay

from ._line import mark_of
from ._wanted import Wanted


def can_join(folder: Path, other: Path) -> bool:
    """Whether what a folder holds can go in another one: two real folders, neither of them in the other."""
    if not (folder.is_dir() and other.is_dir()) or _is_link(folder) or _is_link(other):
        return False
    return not folder.is_relative_to(other) and not other.is_relative_to(folder)


def spread(wanted: Sequence[Wanted]) -> list[Wanted]:
    """These lines, a folder that joins another one told as the files it holds: each has its own end, and its name
    can be taken there as any other. Nothing is touched here."""
    return [line for one in wanted for line in (_files_of(one) if one.merges else (one,))]


def _files_of(one: Wanted) -> Iterator[Wanted]:
    src = _entry_within_media_roots(one.path)
    target = src and _entry_within_media_roots(str(Path(one.folder or src.parent) / (one.name or src.name)))
    if src is None or target is None or _must_stay(src) or not can_join(src, target):
        # Nothing to join there any more: it is moved as a whole, or refused as any other.
        yield one
        return
    for root, folders, names in os.walk(src):
        place = Path(root)
        inside = place.relative_to(src)
        left = [str(folder) for folder in (*reversed(place.parents), place) if folder.is_relative_to(src)]
        # A link goes as it is: what it leads to stays where it is.
        links = [name for name in folders if _is_link(place / name)]
        if not (folders or set(names) - _REBUILT_BY_THE_SYSTEM):
            yield Wanted(str(place), is_husk=True, made=tuple(left))
        for name in sorted([*names, *links]):
            if name not in _REBUILT_BY_THE_SYSTEM:
                file = place / name
                yield Wanted(
                    str(file), str(target / inside), name, seen=mark_of(file), is_exact=True, made=tuple(left),
                )
