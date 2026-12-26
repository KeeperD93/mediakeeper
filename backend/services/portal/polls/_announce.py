"""What the members are told of a poll: that it opens, every day that they have not answered it, and
that its result is out.
"""
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

from sqlalchemy import ColumnElement, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import undefer

from constants.leaderboard import LeaderboardPeriod
from constants.notifications import (
    NOTIF_POLL_OPENED,
    NOTIF_POLL_REMINDER,
    NOTIF_POLL_RESULT,
)
from constants.polls import REMINDED_FROM_DAYS, REMINDER_HOUR
from models.portal.event import MKNotification
from models.portal.poll import Poll, PollAnswer
from models.user import User
from services.instance_time import get_instance_zone
from services.portal import notifications as notifs
from services.portal._leaderboard_periods import period_bounds
from services.portal.notification_audience import members_among
from services.portal.notification_prefs import readers_of

from ._bell import lines_of, take_back
from ._read import answers_of
from ._rules import asked_at, end_of, result_on_show, roles_asked


async def _each(db: AsyncSession, *due: ColumnElement[bool]) -> AsyncIterator[Poll]:
    """These polls one after the other, each held until the caller commits: whoever answers one waits
    for that one alone. ``due`` is read again once a poll is held: another pass may have told it."""
    for poll_id in (await db.scalars(select(Poll.id).where(*due).order_by(Poll.id))).all():
        poll = await db.scalar(
            select(Poll).where(Poll.id == poll_id, *due).options(undefer(Poll.ballots))
            .with_for_update().execution_options(populate_existing=True)
        )
        if poll is not None:
            yield poll
        else:
            await db.commit()  # told while it was waited for: it is held all the same


async def _readers(db: AsyncSession, poll: Poll, *, but: int | None = None) -> list[int]:
    """Those the poll asks, held until the commit. An account being deleted this very moment is left out
    and not waited for: with the poll in hand, its deletion might be waiting for it."""
    readers = await members_among(db, roles_asked(poll.audience), but=but)
    return list(await db.scalars(
        select(User.id).where(User.id.in_(readers)).order_by(User.id)
        .with_for_update(read=True, key_share=True, skip_locked=True)
    ))


async def announce_polls(db: AsyncSession) -> int:
    """Returns how many polls something was told of. The author of one never hears of it opening."""
    now = datetime.now(UTC)
    return await _tell_new_ones(db, now) + await _remind(db, now) + await _tell_results(db, now)


def _to_answer(poll: Poll) -> dict:
    return {"poll_id": poll.id, "title": poll.question, "ends_at": end_of(poll).isoformat()}


async def _tell_new_ones(db: AsyncSession, now: datetime) -> int:
    told = 0
    async for poll in _each(db, Poll.ends_at > now, Poll.announced_at.is_(None)):
        await notifs.create_many(db, await _readers(db, poll, but=poll.author_id), NOTIF_POLL_OPENED, _to_answer(poll))
        poll.announced_at = now
        await db.commit()
        told += 1
    return told


async def _remind(db: AsyncSession, now: datetime) -> int:
    """Once a day, the long ones only, from the day after they were announced. The reminder takes the
    place of the line before it: one line for each poll, however long nobody looks. Whoever turned the
    reminders off keeps the line that announced it."""
    here = now.astimezone(await get_instance_zone(db))
    if here.hour < REMINDER_HOUR:
        return 0
    today, midnight = here.date(), period_bounds(LeaderboardPeriod.TODAY, here).start
    told = 0
    async for poll in _each(
        db, Poll.ends_at > now, Poll.announced_at < midnight, or_(Poll.reminded_on.is_(None), Poll.reminded_on < today),
    ):
        if end_of(poll) - asked_at(poll) >= timedelta(days=REMINDED_FROM_DAYS):
            answered = set(await db.scalars(select(PollAnswer.user_id).where(PollAnswer.poll_id == poll.id)))
            expected = [r for r in await _readers(db, poll, but=poll.author_id) if r not in answered]
            recalled = await readers_of(db, expected, NOTIF_POLL_REMINDER)
            left_alone = set(expected) - set(recalled)
            await take_back(db, await lines_of(db, poll.id, MKNotification.user_id.not_in(left_alone)))
            await notifs.create_many(db, recalled, NOTIF_POLL_REMINDER, _to_answer(poll))
            told += 1
        poll.reminded_on = today
        await db.commit()
    return told


async def _tell_results(db: AsyncSession, now: datetime) -> int:
    """Whatever ended is looked at once: nobody is asked to answer it any more, and its result is told
    when there is one to show, its author included."""
    told = 0
    async for poll in _each(db, Poll.ends_at <= now, Poll.end_announced_at.is_(None)):
        await take_back(db, await lines_of(db, poll.id))
        shown = await db.scalar(select(Poll.id).where(Poll.id == poll.id, result_on_show(now)))
        if shown and (await answers_of(db, [poll]))[poll.id]:
            await notifs.create_many(
                db, await _readers(db, poll), NOTIF_POLL_RESULT, {"poll_id": poll.id, "title": poll.question},
            )
            told += 1
        poll.end_announced_at = now
        await db.commit()
    return told
