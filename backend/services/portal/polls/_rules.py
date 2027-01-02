"""Who a poll asks, whether it is still open, when its result shows, and how anything it refuses is told."""
from datetime import UTC, datetime, timedelta
from typing import cast

from sqlalchemy import ColumnElement, and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import undefer

from constants.polls import (
    AUDIENCE_ADMINS,
    AUDIENCE_EVERYONE,
    AUDIENCE_MODERATORS,
    AUDIENCE_STAFF,
    POLL_NOT_FOUND,
    RESULT_DAYS,
)
from core.datetimes import assume_utc
from core.errors import CodedError
from models.portal.poll import Poll
from services.portal.admin_users_constants import ROLE_ADMIN, ROLE_MODERATOR, ROLES

_ASKED: dict[str, tuple[str, ...]] = {
    AUDIENCE_EVERYONE: ROLES,
    AUDIENCE_STAFF: (ROLE_MODERATOR, ROLE_ADMIN),
    AUDIENCE_ADMINS: (ROLE_ADMIN,),
    AUDIENCE_MODERATORS: (ROLE_MODERATOR,),
}


class PollRefused(CodedError):
    """``code`` is safe to send to the client."""


def roles_asked(audience: str) -> tuple[str, ...]:
    return _ASKED[audience]


def in_audience(role: str | None, audience: str) -> bool:
    return role in roles_asked(audience)


def audiences_of(role: str | None) -> list[str]:
    return [audience for audience in _ASKED if in_audience(role, audience)]


# Neither column is ever empty.
def asked_at(poll: Poll) -> datetime:
    return cast(datetime, assume_utc(poll.created_at))


def end_of(poll: Poll) -> datetime:
    return cast(datetime, assume_utc(poll.ends_at))


def is_open(poll: Poll, now: datetime | None = None) -> bool:
    """Read from the time alone: a poll is over even if no task ran since."""
    return end_of(poll) > (now or datetime.now(UTC))


def result_on_show(now: datetime) -> ColumnElement[bool]:
    """The clause keeping the polls that are over and whose result the members can still see."""
    return and_(Poll.ends_at <= now, Poll.results_visible, or_(*(
        and_(Poll.result_days == days, Poll.ends_at > now - timedelta(days=days)) for days in RESULT_DAYS
    )))


def result_was_shown(now: datetime) -> ColumnElement[bool]:
    """The clause keeping the polls that are over and whose result the members were shown, for
    however long: the history keeps it."""
    return and_(Poll.ends_at <= now, Poll.results_visible, Poll.result_days.is_not(None))


def pays_xp(poll: Poll) -> bool:
    return poll.audience == AUDIENCE_EVERYONE


def pays_at_once(poll: Poll) -> bool:
    """Only when everybody can read the names. The XP of a member is on show: moving with the numbers
    of the poll, it would name whoever just answered. The others are paid together once it is over."""
    return pays_xp(poll) and poll.names_visible


def place_to_write(poll: Poll) -> int | None:
    """Where the answer to write stands among the others: right after the last one to choose."""
    return len(poll.options) if poll.free_text else None


async def locked_poll(db: AsyncSession, poll_id: int) -> Poll:
    """The poll with its ballots, held until the transaction ends: its end, its content and its
    answers change one at a time."""
    poll = await db.scalar(
        select(Poll).where(Poll.id == poll_id).options(undefer(Poll.ballots))
        .with_for_update().execution_options(populate_existing=True)
    )
    if poll is None:
        raise PollRefused(POLL_NOT_FOUND)
    return poll
