"""The gestures in the database: written before anything is done, then line by line as they end."""
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import NamedTuple

from sqlalchemy import case, delete, func, insert, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession

from constants.file_gestures import (
    DONE,
    KEPT_GESTURES,
    KEPT_LINES,
    OPEN_STATUSES,
    SAME,
    Kind,
    Status,
)
from models.file_gesture import FileGesture, FileGestureLine
from models.portal.audit import AdminAuditLog
from models.user import User

from ._line import Line
from ._wanted import Wanted

# The names an entry of the audit holds: the lines tell the others, as long as they are kept.
_AUDIT_NAMES = 50


def _now() -> datetime:
    return datetime.now(UTC)


async def write_asked(
    db: AsyncSession, gesture_id: str, kind: Kind, wanted: Sequence[Wanted], *, user_id: int | None,
    expected_files: int | None = None, undoes: str | None = None,
) -> bool:
    """Write a gesture to do, ``False`` when it is already there: the same one was sent twice."""
    if await db.get(FileGesture, gesture_id):
        return False
    db.add(FileGesture(
        id=gesture_id, user_id=user_id, kind=kind, status=Status.ASKED, asked_at=_now(), undoes=undoes,
        total=len(wanted), done=0, expected_files=expected_files,
    ))
    await db.flush()
    await db.execute(
        insert(FileGestureLine),
        [{"gesture_id": gesture_id, "rank": rank, "line": {"wanted": one.to_json()}} for rank, one in enumerate(wanted)],
    )
    db.add(AdminAuditLog(
        admin_user_id=user_id, action=f"files.{kind}",
        payload={"gesture": gesture_id, "lines": len(wanted), "paths": [one.path for one in wanted[:_AUDIT_NAMES]]},
    ))
    await db.commit()
    return True


class Taken(NamedTuple):
    kind: Kind
    expected_files: int | None
    undoes: str | None
    wanted: list[Wanted]


async def take(db: AsyncSession, gesture_id: str) -> Taken | None:
    """Start a gesture: only one may."""
    taken = await db.execute(
        update(FileGesture).where(FileGesture.id == gesture_id, FileGesture.status == Status.ASKED).values(status=Status.RUNNING)
    )
    if not isinstance(taken, CursorResult) or not taken.rowcount:
        await db.rollback()
        return None
    lines = (await db.execute(
        select(FileGestureLine.line).where(FileGestureLine.gesture_id == gesture_id).order_by(FileGestureLine.rank)
    )).scalars().all()
    kind, expected, undoes = (await db.execute(
        select(FileGesture.kind, FileGesture.expected_files, FileGesture.undoes).where(FileGesture.id == gesture_id)
    )).one()
    await db.commit()
    return Taken(Kind(kind), expected, undoes, [Wanted.from_json(line["wanted"]) for line in lines])


async def write_lines(db: AsyncSession, gesture_id: str, lines: Sequence[Line]) -> None:
    """Write these lines as they now are, and how many are done."""
    for line in lines:
        await db.execute(
            update(FileGestureLine)
            .where(FileGestureLine.gesture_id == gesture_id, FileGestureLine.rank == line.rank)
            .values(line=line.to_json(), result=line.result)
        )
    done = select(func.count()).where(FileGestureLine.gesture_id == gesture_id, FileGestureLine.result.in_((DONE, SAME)))
    await db.execute(update(FileGesture).where(FileGesture.id == gesture_id).values(done=done.scalar_subquery()))
    await db.commit()


async def finish(db: AsyncSession, gesture_id: str, status: Status) -> None:
    await db.execute(update(FileGesture).where(FileGesture.id == gesture_id).values(status=status, ended_at=_now()))
    await _prune(db)
    await db.commit()


async def _prune(db: AsyncSession) -> None:
    """Forget the oldest gestures once there are too many lines; the last ones stay whole whatever they hold."""
    sizes = (await db.execute(
        select(FileGesture.id, FileGesture.total)
        .where(FileGesture.status.not_in(OPEN_STATUSES)).order_by(FileGesture.asked_at.desc())
    )).all()
    lines, old = 0, []
    for rank, (gesture_id, total) in enumerate(sizes):
        lines += total
        if rank >= KEPT_GESTURES and lines > KEPT_LINES:
            old.append(gesture_id)
    await _forget(db, old)


async def _forget(db: AsyncSession, ids: Sequence[str]) -> None:
    if ids:
        # Said here as well: the SQLite of the tests does not always follow the keys.
        await db.execute(delete(FileGestureLine).where(FileGestureLine.gesture_id.in_(ids)))
        await db.execute(update(FileGesture).where(FileGesture.undoes.in_(ids)).values(undoes=None))
        await db.execute(delete(FileGesture).where(FileGesture.id.in_(ids)))


async def forget_all(db: AsyncSession) -> int:
    """Empty the list of the gestures that are over. Nobody can take them back any more."""
    ids = (await db.execute(select(FileGesture.id).where(FileGesture.status.not_in(OPEN_STATUSES)))).scalars().all()
    await _forget(db, ids)
    await db.commit()
    return len(ids)


async def read_lines(db: AsyncSession, gesture_id: str) -> list[tuple[Line, datetime | None]]:
    """The lines of a gesture that was planned, with when each was taken back."""
    rows = await db.execute(
        select(FileGestureLine.rank, FileGestureLine.line, FileGestureLine.result, FileGestureLine.undone_at)
        .where(FileGestureLine.gesture_id == gesture_id).order_by(FileGestureLine.rank)
    )
    return [(Line.from_json(rank, line, result), undone_at) for rank, line, result, undone_at in rows if "files" in line]


async def mark_undone(db: AsyncSession, gesture_id: str, ranks: Sequence[int]) -> None:
    await db.execute(
        update(FileGestureLine)
        .where(FileGestureLine.gesture_id == gesture_id, FileGestureLine.rank.in_(ranks))
        .values(undone_at=_now())
    )
    await db.commit()


class Told(NamedTuple):
    """A gesture as a page shows it, without its lines."""
    id: str
    kind: Kind
    status: Status
    origin: str
    asked_at: datetime
    ended_at: datetime | None
    total: int
    done: int
    undoes: str | None
    # ``None`` once the account is gone.
    by: str | None


_TOLD = (
    select(
        FileGesture.id, FileGesture.kind, FileGesture.status, FileGesture.origin, FileGesture.asked_at,
        FileGesture.ended_at, FileGesture.total, FileGesture.done, FileGesture.undoes, User.username,
    ).outerjoin(User, User.id == FileGesture.user_id)
)


async def read_gesture(db: AsyncSession, gesture_id: str) -> Told | None:
    row = (await db.execute(_TOLD.where(FileGesture.id == gesture_id))).one_or_none()
    return Told(*row) if row else None


async def list_gestures(db: AsyncSession, limit: int) -> list[Told]:
    """The last ones first."""
    rows = await db.execute(_TOLD.order_by(FileGesture.asked_at.desc(), FileGesture.id).limit(limit))
    return [Told(*row) for row in rows]


async def left_to_undo(db: AsyncSession, ids: Sequence[str]) -> Mapping[str, int]:
    """How many lines of each of these gestures were done, and not taken back since."""
    rows = await db.execute(
        select(
            FileGestureLine.gesture_id,
            func.sum(case((FileGestureLine.result == DONE, 1), else_=0)),
        )
        .where(FileGestureLine.gesture_id.in_(ids), FileGestureLine.undone_at.is_(None))
        .group_by(FileGestureLine.gesture_id)
    )
    return {gesture_id: count for gesture_id, count in rows}


async def undoes_of(db: AsyncSession, gesture_id: str) -> str | None:
    return await db.scalar(select(FileGesture.undoes).where(FileGesture.id == gesture_id))


async def open_gestures(db: AsyncSession) -> list[tuple[str, str]]:
    """Those a stop left behind, with their status."""
    rows = await db.execute(select(FileGesture.id, FileGesture.status).where(FileGesture.status.in_(OPEN_STATUSES)))
    return [(gesture_id, status) for gesture_id, status in rows]
