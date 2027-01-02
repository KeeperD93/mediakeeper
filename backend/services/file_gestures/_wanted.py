"""A line of a gesture as it was asked, kept as such until it is planned."""
from dataclasses import dataclass
from typing import NamedTuple, Self

from ._line import Mark


class GivenBack(NamedTuple):
    """A file of the trash: the place it had, its entry, what it was, and the numbers of the folders around it."""
    place: str
    entry_id: str
    was: Mark | None
    around: tuple[int, ...]


@dataclass(frozen=True)
class Wanted:
    """Without a folder it stays where it is, without a name it keeps its own."""
    path: str
    folder: str | None = None
    name: str | None = None
    # What the page saw there, and the file it agreed to replace.
    seen: Mark | None = None
    replaces: Mark | None = None
    # The same for what goes with it: the names it agreed to take there, and what bears them.
    replaces_beside: tuple[tuple[str, Mark], ...] = ()
    # This folder joins the one that has its name there: the person agreed to it.
    merges: bool = False
    # The very name it says, and no other file with it than those said: for what is taken back, or put together.
    is_exact: bool = False
    # A folder that holds nothing, left by one that joined another: it goes, as long as it is still empty.
    is_husk: bool = False
    # To take a gesture back: what went with it, and the disk they came from.
    files: tuple[tuple[str, str, Mark | None], ...] = ()
    around: tuple[int, ...] = ()
    # The folders to remove once they are empty, the outermost first: those made for it then, or those it leaves.
    made: tuple[str, ...] = ()
    of_rank: int | None = None
    # What it replaces is lost, and not put in the trash.
    for_good: bool = False
    # To take out of the trash: the entry that holds what was at ``path``.
    entry_id: str | None = None
    # What comes back from the trash as this file leaves the place it had taken.
    gives_back: tuple["GivenBack", ...] = ()
    # To delete a folder that was emptied: what it still held when the person agreed.
    left: tuple[str, ...] | None = None

    def to_json(self) -> dict:
        return {
            "path": self.path, "folder": self.folder, "name": self.name, "seen": _told(self.seen),
            "replaces": _told(self.replaces), "replaces_beside": [[name, _told(mark)] for name, mark in self.replaces_beside],
            "merges": self.merges, "is_exact": self.is_exact, "is_husk": self.is_husk,
            "files": [[path, name, _told(mark)] for path, name, mark in self.files], "around": list(self.around),
            "made": list(self.made), "of_rank": self.of_rank, "for_good": self.for_good, "entry_id": self.entry_id,
            "gives_back": [[one.place, one.entry_id, _told(one.was), one.around] for one in self.gives_back],
            "left": None if self.left is None else list(self.left),
        }

    @classmethod
    def from_json(cls, told: dict) -> Self:
        return cls(
            told["path"], told["folder"], told["name"], _mark(told["seen"]), _mark(told["replaces"]),
            tuple((name, Mark(*mark)) for name, mark in told["replaces_beside"]),
            merges=told["merges"], is_exact=told["is_exact"], is_husk=told["is_husk"],
            files=tuple((path, name, _mark(mark)) for path, name, mark in told["files"]), around=tuple(told["around"]),
            made=tuple(told["made"]), of_rank=told["of_rank"], for_good=told.get("for_good", False), entry_id=told.get("entry_id"),
            gives_back=tuple(
                GivenBack(place, entry_id, _mark(was), tuple(around)) for place, entry_id, was, around in told.get("gives_back", ())
            ),
            left=None if told.get("left") is None else tuple(told["left"]),
        )


def _told(mark: Mark | None) -> list | None:
    return None if mark is None else [mark.size, mark.mtime]


def _mark(told: list | None) -> Mark | None:
    return Mark(*told) if told else None
