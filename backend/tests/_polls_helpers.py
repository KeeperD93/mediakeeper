"""Polls, whoever asks them and whoever answers them."""
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import undefer

from models.portal.poll import Poll
from tests._portal_profile_helpers import PORTAL_COOKIE, portal_token

POLLS = "/api/portal/polls"


def poll_body(**changes) -> dict:
    """What the form of an anonymous poll with two answers sends."""
    return {
        "question": "Which movie?", "description": None, "options": ["Comedy", "Drama"], "free_text": False,
        "multiple": False, "hours": 168, "audience": "everyone", "anonymous": True, "results_visible": True,
        "names_visible": False, "result_days": 7,
    } | changes


async def add_poll(db: AsyncSession, *, ends_in: timedelta = timedelta(days=1), **changes) -> int:
    now = datetime.now(UTC)
    fields: dict[str, Any] = {
        "question": "Which movie?", "options": ["Comedy", "Drama"], "free_text": False, "multiple": False,
        "anonymous": True, "results_visible": True, "names_visible": False, "audience": "everyone",
        "result_days": 7, "created_at": now - timedelta(days=1), "ends_at": now + ends_in, "ballots": [],
    }
    poll = Poll(**fields | changes)
    db.add(poll)
    await db.commit()
    return poll.id


async def stored_poll(db: AsyncSession, poll_id: int) -> Poll | None:
    return await db.scalar(
        select(Poll).where(Poll.id == poll_id).options(undefer(Poll.ballots)).execution_options(populate_existing=True)
    )


def signed_in(client, name: str):
    client.cookies.set(PORTAL_COOKIE, portal_token(name))
    return client
