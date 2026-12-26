"""The polls as the news tab of the administration lists them."""
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import undefer

from constants.polls import POLL_AUDIENCES
from core.pagination import build_cursor_response, decode_cursor
from models.portal.poll import Poll, PollAnswer
from services.instance_time import get_instance_zone
from services.portal.notification_audience import open_accounts_by_role

from ._read import answers_of, described
from ._rules import in_audience, is_open


async def list_polls_to_manage(db: AsyncSession, cursor: str | None, limit: int) -> dict:
    """The open polls, on the first page only, then those that are over, the last asked first.
    ``audiences``: how many accounts each choice of the form would ask."""
    now = datetime.now(UTC)
    polls = select(Poll).options(undefer(Poll.ballots)).order_by(Poll.id.desc())
    after = (decode_cursor(cursor) or {}).get("id") if cursor else None
    over = polls.where(Poll.ends_at <= now)
    past = list(await db.scalars((over.where(Poll.id < after) if after else over).limit(limit)))
    still_open = [] if after else list(await db.scalars(polls.where(Poll.ends_at > now)))
    total = await db.scalar(select(func.count(Poll.id)).where(Poll.ends_at <= now))

    answers, zone = await answers_of(db, [*still_open, *past]), await get_instance_zone(db)
    # Not ``voters``: one whose answer was removed did answer, and may again.
    answered = set(await db.scalars(
        select(PollAnswer.poll_id).where(PollAnswer.poll_id.in_([poll.id for poll in still_open])).distinct()
    ))

    def managed(poll: Poll) -> dict:
        return described(poll, answers[poll.id], now=now, zone=zone, manages=True) | {
            "audience": poll.audience,
            "result_days": poll.result_days,
            "can_be_corrected": is_open(poll, now) and poll.id not in answered,
        }

    accounts = await open_accounts_by_role(db)
    return {
        "open": [managed(poll) for poll in still_open],
        "audiences": {
            audience: sum(count for role, count in accounts.items() if in_audience(role, audience))
            for audience in POLL_AUDIENCES
        },
        **build_cursor_response([managed(poll) for poll in past], total or 0, limit),
    }
