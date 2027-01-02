"""A line of a gesture: one file, or one folder, with all that goes with it, from where to where."""
import os
import stat
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

# Some network shares round the dates they keep.
_SAME_DATE_S = 2


@dataclass(frozen=True)
class Mark:
    """What a file is known by. A folder has nothing of the kind: its date changes with what is put in it."""
    size: int
    mtime: float

    def fits(self, other: "Mark | None") -> bool:
        return other is not None and self.size == other.size and abs(self.mtime - other.mtime) <= _SAME_DATE_S


def mark_of(path: Path) -> Mark | None:
    """That of the file at ``path`` itself, a link included; ``None`` for a folder, and for what is not there."""
    try:
        found = path.lstat()
    except OSError:
        return None
    return None if stat.S_ISDIR(found.st_mode) else Mark(found.st_size, found.st_mtime)


def seen_at(path: Path) -> Mark | None:
    """What a list tells of the file at ``path``: of a link, that of the file it leads to."""
    try:
        found = path.stat()
    except OSError:
        return mark_of(path)
    return None if stat.S_ISDIR(found.st_mode) else Mark(found.st_size, found.st_mtime)


def is_as_seen(path: Path, seen: Mark) -> bool:
    return seen.fits(mark_of(path)) or seen.fits(seen_at(path))


@dataclass
class Carried:
    """One file of a line. ``after`` is ``None`` when it is to be deleted."""
    before: Path
    after: Path | None
    was: Mark | None
    # Where it waits for its place to be free, when two lines exchange theirs: written before it is used.
    via: Path | None = None
    # What it is once there: a share may not keep its date.
    now: Mark | None = None
    # The entry of the trash that takes it, or gives it back: written before anything is done.
    trashed: str | None = None
    # Of a file to replace, the numbers of the folders around it: whether its disk, and its trash, are still there.
    around: tuple[int, ...] = ()


@dataclass
class Line:
    rank: int
    # The video, or the folder, first; then what goes with it.
    files: list[Carried] = field(default_factory=list)
    is_folder: bool = False
    # An empty folder, which goes as long as nothing was put in it.
    is_husk: bool = False
    # It comes back from the trash.
    returns: bool = False
    # Files that start with its name and stay, as nothing says that they are its own.
    left: list[str] = field(default_factory=list)
    # Files it takes the place of, as was agreed: that of the video, and those whose names what goes with it needs.
    replaced: list[Carried] = field(default_factory=list)
    # Files that had its place, when it is taken back: they leave the trash as soon as it leaves.
    give_way: list[Carried] = field(default_factory=list)
    # The folders made for it, the outermost first.
    made: list[Path] = field(default_factory=list)
    # The numbers of the folders around its first place: whether that disk is still there.
    around: list[int] = field(default_factory=list)
    # The place it goes to, and its number when the gesture was planned. Not written: it is for the time of the gesture.
    place: tuple[Path, int] | None = None
    # How it ended, and the file in the way, if one was.
    result: str | None = None
    blocker: str | None = None
    # What was asked, for a line that could not even be read.
    asked: str = ""
    # The line of another gesture this one takes back, and the folders that one made: they go once empty.
    of_rank: int | None = None
    leaves: list[Path] = field(default_factory=list)

    @property
    def main(self) -> Carried | None:
        return self.files[0] if self.files else None

    def paths(self) -> list[Path]:
        """Everything it touches."""
        return [path for one in self.files for path in (one.before, one.after, one.via) if path] + [
            one.before for one in (*self.replaced, *self.give_way)
        ]

    def in_the_way(self) -> list[tuple[str, Mark]]:
        """What has the names that go with it: to say it before anybody agrees to lose it."""
        found = ((one.after.name, seen_at(one.after)) for one in self.files[1:] if one.after)
        return [(name, mark) for name, mark in found if mark]

    def leave(self, one: Carried, at: Path) -> None:
        """Tell that a file did not go with the others, and that nothing was replaced for it, unless the old one could
        not have its place back: it is in the trash, and an undo takes it out."""
        self.files.remove(one)
        self.left.append(at.name)
        self.replaced = [old for old in self.replaced if old.before != one.after or old.trashed and not is_there(old.before)]

    @property
    def is_back(self) -> bool:
        """Whether its file is back already, and only those it gives way to are to come."""
        main = self.main
        return bool(self.give_way and main and str(main.before) == str(main.after))

    def agreed_at(self, place: Path) -> Carried | None:
        """The file somebody agreed to replace there, as long as it is still that one."""
        return next((old for old in self.replaced if old.before == place and is_as_agreed(old)), None)

    def to_json(self) -> dict:
        def told(mark: Mark | None) -> list | None:
            return None if mark is None else [mark.size, mark.mtime]

        return {
            "files": [
                {"before": str(one.before), "after": one.after and str(one.after), "via": one.via and str(one.via), "was": told(one.was), "now": told(one.now), "trashed": one.trashed}
                for one in self.files
            ],
            "is_folder": self.is_folder, "is_husk": self.is_husk, "returns": self.returns, "left": self.left,
            "replaced": [[str(one.before), told(one.was), one.trashed, one.around] for one in self.replaced],
            "give_way": [[str(one.before), told(one.was), one.trashed, one.around] for one in self.give_way],
            "made": [str(path) for path in self.made], "around": self.around, "blocker": self.blocker, "asked": self.asked, "of_rank": self.of_rank,
            "leaves": [str(path) for path in self.leaves],
        }

    @classmethod
    def from_json(cls, rank: int, told: dict, result: str | None) -> "Line":
        def path(text: str | None) -> Path | None:
            return Path(text) if text else None

        def mark(one: list | None) -> Mark | None:
            return Mark(*one) if one else None

        def old(at: str, was: list | None, trashed: str | None = None, around: Sequence[int] = ()) -> Carried:
            # A line written before the trash was there has nothing of it.
            return Carried(Path(at), None, mark(was), trashed=trashed, around=tuple(around))

        return cls(
            rank=rank, result=result, is_folder=told["is_folder"], is_husk=told["is_husk"], returns=told.get("returns", False), left=told["left"], blocker=told["blocker"], asked=told["asked"],
            of_rank=told["of_rank"], leaves=[Path(one) for one in told["leaves"]],
            files=[
                Carried(Path(one["before"]), path(one["after"]), mark(one["was"]), path(one["via"]), mark(one["now"]), one.get("trashed"))
                for one in told["files"]
            ],
            give_way=[old(*one) for one in told.get("give_way", ())], replaced=[old(*one) for one in told["replaced"]],
            made=[Path(one) for one in told["made"]], around=told["around"],
        )


def is_disk_there(folder: Path, around: Sequence[int]) -> bool:
    """Whether the disk this folder was on is mounted: an empty mount point looks like a folder to fill, and the
    disk mounted later would hide what went there. ``around``: the numbers of the folder and of those above it, as
    far as that disk went."""
    top = [folder, *folder.parents][len(around) - 1]
    try:
        return top.stat().st_ino == around[-1]
    except OSError:
        return False


def is_as_agreed(old: Carried) -> bool:
    """Whether the file to replace is the one somebody agreed to lose, or is gone."""
    return not is_there(old.before) or old.was is not None and old.was.fits(mark_of(old.before))


def is_there(path: Path) -> bool:
    """Whether something has this name, a link that leads nowhere included."""
    return os.path.lexists(path)
