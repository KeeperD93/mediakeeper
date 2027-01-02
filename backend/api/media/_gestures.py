"""What is done to the files from the new media manager: asked as a whole, followed, stopped and taken back."""
import asyncio
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal, Self, cast
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from api.auth import admin_at_the_files, get_current_user
from constants.file_gestures import (
    ARRIVED,
    DESTINATION_EXISTS,
    DONE,
    LINES_MAX,
    OPEN_STATUSES,
    Kind,
    Status,
)
from core.database import get_db, release_connection
from models.user import User
from services import file_gestures as gestures
from services.media_manager._paths import _media_roots

router = APIRouter(prefix="/gestures")

# A gesture of a few files is over by then: the page shows it done at once.
_WAIT_S = 3.0
_SHOWN = 50

type Path_ = Annotated[str, Field(min_length=1, max_length=4096)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SeenFile(_Strict):
    """A file as the page showed it, to tell it from one that took its place since."""
    size: int = Field(ge=0)
    mtime: float

    def mark(self) -> gestures.Mark:
        return gestures.Mark(self.size, self.mtime)

    @classmethod
    def of(cls, mark: gestures.Mark | None) -> Self | None:
        return mark and cls(size=mark.size, mtime=mark.mtime)


class SeenBeside(SeenFile):
    """A file that goes with a video, and has its name there already."""
    name: str = Field(min_length=1, max_length=255)


class AskedLine(_Strict):
    """Without a folder it stays where it is, without a name it keeps its own."""
    path: Path_
    folder: Path_ | None = None
    name: str | None = Field(None, min_length=1, max_length=255)
    seen: SeenFile | None = None
    # The file of this name that the person agreed to replace.
    replaces: SeenFile | None = None
    # The same for its subtitles and pictures: those of the same names that were shown.
    replaces_beside: list[SeenBeside] = Field(default_factory=list, max_length=LINES_MAX)
    # For a folder: the one of this name that the person agreed to join.
    merges: bool = False
    # For a folder that was emptied, to delete it: the files the person was told that it still held.
    left: list[str] | None = Field(None, max_length=LINES_MAX)

    def wanted(self, *, for_good: bool) -> gestures.Wanted:
        return gestures.Wanted(
            self.path, self.folder, self.name, self.seen and self.seen.mark(), self.replaces and self.replaces.mark(),
            tuple((one.name, one.mark()) for one in self.replaces_beside), merges=self.merges, for_good=for_good,
            left=None if self.left is None else tuple(self.left),
        )


class AskedGesture(_Strict):
    # Given by the page: sent again when its answer was lost, it is the same one.
    id: UUID
    kind: Literal[Kind.RENAME, Kind.MOVE, Kind.EXTRACT, Kind.DELETE, Kind.TRASH]
    lines: list[AskedLine] = Field(min_length=1, max_length=LINES_MAX)
    # The files the question said would be deleted.
    expected_files: int | None = Field(None, ge=0)
    # What the files of these lines take the place of is lost, and not put in the trash.
    for_good: bool = False


class AskedUndo(_Strict):
    id: UUID


class AskedPaths(_Strict):
    paths: list[Path_] = Field(min_length=1, max_length=LINES_MAX)


class ToldLine(BaseModel):
    path: str
    after: str | None
    # How many files went with it, the names of those that stayed, and of those it takes the place of.
    beside: int
    left: list[str]
    # It came out of the trash: what stayed is in there.
    returns: bool
    replaced: list[str]
    # Of these, or of a deletion, what an undo cannot give back: it is not in the trash, or no longer.
    lost: list[str]
    result: str | None
    blocker: str | None
    is_undone: bool
    # The file as it was, and the one that has its place there: to compare them, and replace the second.
    was: SeenFile | None
    existing: SeenFile | None
    # The same for what goes with it.
    existing_beside: list[SeenBeside]
    # Two folders of one name: what one holds can go in the other.
    can_join: bool

    @classmethod
    def of(cls, line: gestures.Line, is_undone: bool, roots: list[Path]) -> Self:
        main = line.main
        after = main and main.after
        is_taken = line.result == DESTINATION_EXISTS
        # One whose place was not taken after all is at home.
        replaced = [one for one in line.replaced if not gestures.is_home(one)] if line.result in ARRIVED else []
        gone = [
            (main, line.around)
        ] if main and main.trashed and after is None and line.result == DONE else [(one, one.around) for one in replaced]
        return cls(
            path=line.asked, after=after and str(after), beside=max(0, len(line.files) - 1), left=line.left,
            returns=line.returns,
            replaced=[one.before.name for one in replaced],
            lost=[one.before.name for one, around in gone if not is_undone and gestures.is_gone(one, around, roots)],
            existing_beside=[
                SeenBeside(name=name, size=mark.size, mtime=mark.mtime) for name, mark in (line.in_the_way() if is_taken else ())
            ],
            result=line.result, blocker=line.blocker, is_undone=is_undone,
            # It may have gone since: the plan then tells what it was.
            was=SeenFile.of(main and (is_taken and gestures.seen_at(main.before) or main.was)),
            # A whole folder is never replaced.
            existing=SeenFile.of(gestures.seen_at(after)) if after and is_taken and not line.is_folder else None,
            can_join=bool(main and after and is_taken and line.is_folder and gestures.can_join(main.before, after)),
        )


class ToldGesture(BaseModel):
    id: str
    kind: Kind
    status: Status
    origin: str
    by: str | None
    asked_at: datetime
    ended_at: datetime | None
    total: int
    done: int
    undoes: str | None
    # How many of its lines can still be taken back.
    undoable: int = 0


@router.post("")
async def ask(req: AskedGesture, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)) -> ToldGesture:
    """Write a gesture, begin it, and say where it is: over, when it is a short one."""
    gesture_id, user_id = str(req.id), cast(int, user.id)
    wanted = [line.wanted(for_good=req.for_good) for line in req.lines]
    if any(line.merges for line in wanted):
        await release_connection(db)
        wanted = await asyncio.to_thread(gestures.spread, wanted)
    if await gestures.write_asked(db, gesture_id, req.kind, wanted, user_id=user_id, expected_files=req.expected_files):
        await _begin(db, gesture_id)
    return await _told(db, gesture_id)


async def _begin(db: AsyncSession, gesture_id: str) -> None:
    await release_connection(db)
    await asyncio.wait({gestures.start(gesture_id)}, timeout=_WAIT_S)


async def _told(db: AsyncSession, gesture_id: str) -> ToldGesture:
    found = await gestures.read_gesture(db, gesture_id)
    if found and found.status in OPEN_STATUSES:
        await _settle_left(db, [found])
        found = await gestures.read_gesture(db, gesture_id)
    if found is None:
        raise HTTPException(status_code=404, detail="gesture_not_found")
    return (await _all_told(db, [found]))[0]


async def _settle_left(db: AsyncSession, left: list) -> None:
    """One that an error stopped half way would else be under way for ever, and no other could begin."""
    await release_connection(db)
    for one in left:
        await gestures.settle_left(one)


async def _all_told(db: AsyncSession, found: list) -> list[ToldGesture]:
    left = await gestures.left_to_undo(db, [one.id for one in found if one.kind not in {Kind.DELETE, Kind.UNDO}])
    return [
        ToldGesture(**one._asdict(), undoable=0 if one.status in OPEN_STATUSES else left.get(one.id, 0)) for one in found
    ]


@router.get("")
async def last(db: AsyncSession = Depends(get_db), _: User = Depends(get_current_user)) -> list[ToldGesture]:
    found = await gestures.list_gestures(db, _SHOWN)
    left = [one for one in found if one.status in OPEN_STATUSES]
    if left:
        await _settle_left(db, left)
        found = await gestures.list_gestures(db, _SHOWN)
    return await _all_told(db, found)


@router.delete("")
async def forget(db: AsyncSession = Depends(get_db), _: User = Depends(get_current_user)) -> dict[str, int]:
    """Empty the list of those that are over: nobody can take them back any more."""
    return {"forgotten": await gestures.forget_all(db)}


@router.post("/count")
async def count(req: AskedPaths, db: AsyncSession = Depends(get_db), _: User = Depends(get_current_user)) -> dict:
    """What deleting these files and folders would take away."""
    await release_connection(db)
    return await gestures.count_going([gestures.Wanted(path) for path in req.paths])


@router.get("/{gesture_id}")
async def one(gesture_id: UUID, db: AsyncSession = Depends(get_db), _: User = Depends(get_current_user)) -> ToldGesture:
    return await _told(db, str(gesture_id))


@router.get("/{gesture_id}/lines")
async def lines(gesture_id: UUID, db: AsyncSession = Depends(get_db), _: User = Depends(get_current_user)) -> list[ToldLine]:
    """What became of each file."""
    found = await gestures.read_lines(db, str(gesture_id))
    await release_connection(db)

    def tell() -> list[ToldLine]:
        # Read once: each look at them asks the disks.
        roots = _media_roots()
        return [ToldLine.of(line, undone_at is not None, roots) for line, undone_at in found]

    return await asyncio.to_thread(tell)


@router.get("/{gesture_id}/emptied")
async def emptied(
    gesture_id: UUID, db: AsyncSession = Depends(get_db), _: User = Depends(get_current_user),
) -> list[gestures.Emptied]:
    """The folders it took the last video of, with what is still in them."""
    told = await _told(db, str(gesture_id))
    if told.status in OPEN_STATUSES or told.kind not in {Kind.MOVE, Kind.EXTRACT, Kind.DELETE, Kind.TRASH}:
        return []
    found = [line for line, undone_at in await gestures.read_lines(db, told.id) if undone_at is None]
    await release_connection(db)
    return await asyncio.to_thread(gestures.find_emptied, found)


@router.post("/{gesture_id}/stop")
async def stop(gesture_id: UUID, _: User = Depends(admin_at_the_files)) -> dict[str, bool]:
    """Stop between two files: a copy under way goes to its end."""
    return {"is_stopping": gestures.ask_to_stop(str(gesture_id))}


@router.post("/{gesture_id}/undo")
async def undo(
    gesture_id: UUID, req: AskedUndo, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user),
) -> ToldGesture:
    """Put the files back where they were, under the very names they had."""
    first = await _told(db, str(gesture_id))
    if first.status in OPEN_STATUSES:
        raise HTTPException(status_code=409, detail="gesture_running")
    wanted = gestures.to_take_back(await gestures.read_lines(db, first.id)) if first.undoable else []
    if not wanted:
        raise HTTPException(status_code=409, detail="nothing_to_undo")
    if await gestures.write_asked(db, str(req.id), Kind.UNDO, wanted, user_id=cast(int, user.id), undoes=first.id):
        await _begin(db, str(req.id))
    return await _told(db, str(req.id))
