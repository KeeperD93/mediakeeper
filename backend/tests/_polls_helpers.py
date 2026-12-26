"""Polls, whoever asks them and whoever answers them."""
import hashlib
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import undefer

from models.portal.poll import Poll
from services.portal.polls import settle_polls
from services.portal.polls._ballots import nameless_answers
from tests._portal_profile_helpers import PORTAL_COOKIE, portal_token

POLLS = "/api/portal/polls"
# Everybody reads the names: the only kind that pays at once.
NAMED = {"anonymous": False, "names_visible": True}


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


async def ended(db: AsyncSession, *poll_ids: int) -> int:
    """These polls reach their end, and the task that comes by next pays what they owe. Returns how
    many members it paid."""
    await db.execute(update(Poll).where(Poll.id.in_(poll_ids)).values(ends_at=datetime.now(UTC) - timedelta(seconds=1)))
    await db.commit()
    return await settle_polls(db)


def signed_in(client, name: str):
    client.cookies.set(PORTAL_COOKIE, portal_token(name))
    return client


def key_of(name: str) -> str:
    """The key the browser of this member draws once and keeps."""
    return hashlib.sha256(name.encode()).hexdigest()[:32]


_OWN_KEY = object()


async def answered(client, name: str, poll_id: int, picks: list[int], *, revision: int = 1, key=_OWN_KEY, **more) -> tuple[int, dict]:
    """What the server says to ``name`` answering from their own browser. ``key=None``: a poll with names."""
    member = (await signed_in(client, name).get(POLLS)).json()["member"]
    sent = {"member": member, "revision": revision, "picks": picks, "key": key_of(name) if key is _OWN_KEY else key} | more
    answer = await client.post(f"{POLLS}/{poll_id}/answer", json=sent)
    return answer.status_code, answer.json()


async def bundle(db: AsyncSession, poll_id: int) -> list[dict]:
    """The answers of an anonymous poll, as anyone may read them."""
    return nameless_answers(await stored_poll(db, poll_id))
