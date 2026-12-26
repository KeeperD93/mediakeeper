"""The lines of the bell about a poll: the first or a reminder, one for each member still expected as
long as it is open, then its result. One that somebody else holds is left alone, its member being
deleted or reading it this very moment: the two could wait for each other.
"""
from typing import cast

from sqlalchemy import ColumnElement, delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.notifications import NOTIF_POLL_RESULT, POLL_LINES
from models.portal.event import MKNotification


async def lines_of(db: AsyncSession, poll_id: int, *whose: ColumnElement[bool]) -> list[int]:
    return list(await db.scalars(select(MKNotification.id).where(
        MKNotification.type.in_((*POLL_LINES, NOTIF_POLL_RESULT)),
        MKNotification.payload["poll_id"].as_integer() == poll_id, *whose,
    )))


async def take_back(db: AsyncSession, lines: list[int]) -> None:
    if lines:
        free = await db.scalars(
            select(MKNotification.id).where(MKNotification.id.in_(lines)).with_for_update(skip_locked=True)
        )
        await db.execute(delete(MKNotification).where(MKNotification.id.in_(free.all())))


async def retitle(db: AsyncSession, lines: list[int], question: str) -> None:
    for line in await db.scalars(
        select(MKNotification).where(MKNotification.id.in_(lines)).with_for_update(skip_locked=True)
    ):
        # A new value: a JSON one changed in place would not be written.
        line.payload = cast(dict, line.payload) | {"title": question}
