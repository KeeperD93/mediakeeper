"""A line of a gesture: one file, or one folder, with all that goes with it, from where to where."""
import os
import stat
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


@dataclass
class Line:
    rank: int
    # The video, or the folder, first; then what goes with it.
    files: list[Carried] = field(default_factory=list)
    is_folder: bool = False
    # An empty folder, which goes as long as nothing was put in it.
    is_husk: bool = False
    # Files that start with its name and stay, as nothing says that they are its own.
    left: list[str] = field(default_factory=list)
    # Files it takes the place of, as was agreed: the video, then those whose name what goes with it needs.
    replaced: list[Carried] = field(default_factory=list)
    # The folders made for it, the outermost first.
    made: list[Path] = field(default_factory=list)
    # The numbers of the folders around its first place: whether that disk is still there.
    around: list[int] = field(default_factory=list)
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
        return [path for one in self.files for path in (one.before, one.after, one.via) if path] + [one.before for one in self.replaced]

    def would_replace(self) -> list[str]:
        """What has the names it asks for: to say it before anybody agrees to lose it."""
        return [one.after.name for one in self.files if one.after and is_there(one.after)]

    def to_json(self) -> dict:
        def told(mark: Mark | None) -> list | None:
            return None if mark is None else [mark.size, mark.mtime]

        return {
            "files": [
                {"before": str(one.before), "after": one.after and str(one.after), "via": one.via and str(one.via), "was": told(one.was), "now": told(one.now)}
                for one in self.files
            ],
            "is_folder": self.is_folder, "is_husk": self.is_husk, "left": self.left, "replaced": [[str(one.before), told(one.was)] for one in self.replaced],
            "made": [str(path) for path in self.made], "around": self.around, "blocker": self.blocker, "asked": self.asked, "of_rank": self.of_rank,
            "leaves": [str(path) for path in self.leaves],
        }

    @classmethod
    def from_json(cls, rank: int, told: dict, result: str | None) -> "Line":
        def path(text: str | None) -> Path | None:
            return Path(text) if text else None

        def mark(one: list | None) -> Mark | None:
            return Mark(*one) if one else None

        return cls(
            rank=rank, result=result, is_folder=told["is_folder"], is_husk=told["is_husk"], left=told["left"], blocker=told["blocker"], asked=told["asked"],
            of_rank=told["of_rank"], leaves=[Path(one) for one in told["leaves"]],
            files=[
                Carried(Path(one["before"]), path(one["after"]), mark(one["was"]), path(one["via"]), mark(one["now"]))
                for one in told["files"]
            ],
            replaced=[Carried(Path(one), None, mark(was)) for one, was in told["replaced"]], made=[Path(one) for one in told["made"]], around=told["around"],
        )


def is_there(path: Path) -> bool:
    """Whether something has this name, a link that leads nowhere included."""
    return os.path.lexists(path)
