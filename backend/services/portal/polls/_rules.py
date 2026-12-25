"""Who a poll asks, whether it is still open, and how anything it refuses is told."""
from datetime import UTC, datetime
from typing import cast

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import undefer

from constants.polls import (
    AUDIENCE_ADMINS,
    AUDIENCE_EVERYONE,
    AUDIENCE_MODERATORS,
    AUDIENCE_STAFF,
    POLL_NOT_FOUND,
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


def in_audience(role: str | None, audience: str) -> bool:
    return role in _ASKED[audience]


def audiences_of(role: str | None) -> list[str]:
    return [audience for audience in _ASKED if in_audience(role, audience)]


def end_of(poll: Poll) -> datetime:
    return cast(datetime, assume_utc(poll.ends_at))  # the column is never empty


def is_open(poll: Poll, now: datetime | None = None) -> bool:
    """Read from the time alone: a poll is over even if no task ran since."""
    return end_of(poll) > (now or datetime.now(UTC))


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
