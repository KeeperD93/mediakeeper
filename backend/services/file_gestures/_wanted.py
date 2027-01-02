"""A line of a gesture as it was asked, kept as such until it is planned."""
from dataclasses import dataclass
from typing import Self

from ._line import Mark


@dataclass(frozen=True)
class Wanted:
    """Without a folder it stays where it is, without a name it keeps its own."""
    path: str
    folder: str | None = None
    name: str | None = None
    # What the page saw there, and the file it agreed to replace.
    seen: Mark | None = None
    replaces: Mark | None = None
    # To take a gesture back: what went with it and the very name of each, on the disk they came from.
    is_undo: bool = False
    files: tuple[tuple[str, str, Mark | None], ...] = ()
    around: tuple[int, ...] = ()
    # The folders made for it then, to remove once they are empty.
    made: tuple[str, ...] = ()
    of_rank: int | None = None

    def to_json(self) -> dict:
        return {
            "path": self.path, "folder": self.folder, "name": self.name, "seen": _told(self.seen),
            "replaces": _told(self.replaces), "is_undo": self.is_undo,
            "files": [[path, name, _told(mark)] for path, name, mark in self.files], "around": list(self.around),
            "made": list(self.made), "of_rank": self.of_rank,
        }

    @classmethod
    def from_json(cls, told: dict) -> Self:
        return cls(
            told["path"], told["folder"], told["name"], _mark(told["seen"]), _mark(told["replaces"]), told["is_undo"],
            tuple((path, name, _mark(mark)) for path, name, mark in told["files"]), tuple(told["around"]),
            tuple(told["made"]), told["of_rank"],
        )


def _told(mark: Mark | None) -> list | None:
    return None if mark is None else [mark.size, mark.mtime]


def _mark(told: list | None) -> Mark | None:
    return Mark(*told) if told else None
