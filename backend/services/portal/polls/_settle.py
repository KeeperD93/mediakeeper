"""What a poll still owes once it is over: the XP of those whose name is kept from the others, then, for
an anonymous one, to forget who answered.

Paid to all of them together, it says that they answered, and nothing of when nor what.
"""
from datetime import UTC, datetime
from functools import partial
from typing import cast

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.async_utils import each_in_turn
from core.datetimes import assume_utc
from models.portal.poll import Poll, PollAnswer
from services.portal.xp import grant_poll_xp, locked_profile


async def settle_polls(db: AsyncSession, poll_id: int | None = None) -> int:
    """Every poll that is over, or this one. Returns how many members were paid. Whatever the task was
    late, the bonus is the one of the hour it ended.

    One transaction for each member: cut short, it goes on where it stopped, nobody is held for
    all the others, and one who cannot be paid keeps none of them waiting. In the order of the accounts,
    never in the order they answered: the history of the XP would keep it.
    """
    owed = (
        select(PollAnswer.id, PollAnswer.user_id, Poll.anonymous, Poll.ends_at).join(Poll, Poll.id == PollAnswer.poll_id)
        .where(Poll.ends_at <= datetime.now(UTC), or_(Poll.anonymous, PollAnswer.xp_due))
        .order_by(PollAnswer.user_id, PollAnswer.id)
    )
    if poll_id is not None:
        owed = owed.where(Poll.id == poll_id)
    paid = await each_in_turn(db, [
        (f"[POLLS] answer {answer_id}", partial(
            _settle_one, answer_id=answer_id, user_id=user_id, anonymous=anonymous,
            ended=cast(datetime, assume_utc(ends_at)),
        ))
        for answer_id, user_id, anonymous, ends_at in (await db.execute(owed)).all()
    ])
    return sum(paid.values())


async def _settle_one(
    db: AsyncSession, answer_id: int, user_id: int | None, anonymous: bool, ended: datetime,
) -> bool:
    # The profile first, like every XP writer, then the row again: another pass may have settled it.
    profile = await locked_profile(db, user_id) if user_id else None
    row = await db.scalar(
        select(PollAnswer).where(PollAnswer.id == answer_id)
        .with_for_update().execution_options(populate_existing=True)
    )
    paid = False
    if row is not None:
        due = row.xp_due
        if anonymous:
            await db.delete(row)
        else:
            row.xp_due = False
        if due and profile is not None:
            paid = await grant_poll_xp(db, profile, ended) > 0  # commits them together
    await db.commit()
    return paid
