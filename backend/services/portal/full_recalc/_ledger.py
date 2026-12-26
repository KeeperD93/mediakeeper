"""The rows of the ledger a recalculation takes away and writes, as they really were and are."""
from collections.abc import Collection, Iterable, Mapping
from datetime import datetime
from itertools import batched
from typing import NamedTuple

from sqlalchemy import ColumnElement, and_, delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import insert_into
from core.datetimes import to_utc
from models.portal.xp_ledger import XpLedger
from services.portal.xp import (
    ACHIEVEMENT_XP_ACTION,
    WATCH_XP_ACTIONS,
    achievement_xp_reference,
)

# PostgreSQL takes 32 767 parameters at most in one question.
_AT_ONCE = 5000
_COLUMNS = (XpLedger.id, XpLedger.action, XpLedger.reference, XpLedger.xp, XpLedger.created_at)


class Row(NamedTuple):
    id: int
    action: str
    reference: str
    xp: int
    created_at: datetime | None

    def named(self, renamed: Mapping[str, str]) -> "Row":
        """A gain names the title it was for: by its id of today, or its play would seem to be gone."""
        item, mark, which = self.reference.partition(":")
        return self._replace(reference=f"{renamed[item]}{mark}{which}") if self.action in WATCH_XP_ACTIONS.values() and item in renamed else self

    def told(self) -> list:
        """For the copy."""
        return [*self[:4], self.created_at.isoformat() if self.created_at else None]


def as_row(row: Iterable) -> Row:
    number, action, reference, xp, created_at = row
    return Row(number, action, reference, xp, to_utc(created_at))


def from_the_copy(rows: Iterable[list]) -> list[Row]:
    return [Row(number, action, reference, xp, at and datetime.fromisoformat(at)) for number, action, reference, xp, at in rows]


async def remove_rows(db: AsyncSession, user_id: int, ids: Iterable[int], trophies: Iterable[str] = ()) -> list[Row]:
    """Those of these numbers, and those these trophies brought: what really went."""
    which: list[ColumnElement[bool]] = [XpLedger.id.in_(some) for some in batched(ids, _AT_ONCE, strict=False)]
    if references := [achievement_xp_reference(trophy_id) for trophy_id in trophies]:
        which.append(and_(XpLedger.action == ACHIEVEMENT_XP_ACTION, XpLedger.reference.in_(references)))
    gone: list[Row] = []
    for some in which:
        rows = await db.execute(
            delete(XpLedger).where(XpLedger.user_id == user_id, some).returning(*_COLUMNS).execution_options(synchronize_session=False)
        )
        gone += map(as_row, rows)
    return gone


async def remove_as_written(db: AsyncSession, user_id: int, rows: Iterable[Row]) -> tuple[list[Row], int]:
    """Those still as they were written, and how many are there and are not. A title the media server made again bears
    another name in the same row."""
    written = {row.id: row for row in rows}
    found: list[Row] = []
    for some in batched(written, _AT_ONCE, strict=False):
        found += map(as_row, await db.execute(select(*_COLUMNS).where(XpLedger.user_id == user_id, XpLedger.id.in_(some))))
    same = [row.id for row in found if (row.action, row.xp, row.created_at) == (written[row.id].action, written[row.id].xp, written[row.id].created_at)]
    return await remove_rows(db, user_id, same), len(found) - len(same)


async def add_rows(db: AsyncSession, user_id: int, rows: Collection[dict]) -> list[Row]:
    """Those nothing had paid yet: what was really added. A title counted as watched just before is paid meanwhile."""
    if not rows:
        return []
    added = await db.execute(
        insert_into(db, XpLedger).on_conflict_do_nothing().returning(*_COLUMNS), [{"user_id": user_id, **row} for row in rows],
    )
    return [as_row(row) for row in added]
