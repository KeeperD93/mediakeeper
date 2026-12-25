"""Polls asked, answered and closed at the same moment, each on a connection of its own.

In-memory SQLite has one connection for everyone and takes no lock: only PostgreSQL tells.
"""
import asyncio

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.portal.poll import Poll
from services.portal.polls import PollRefused, create_poll
from tests._polls_helpers import poll_body
from tests._portal_profile_helpers import make_portal_user
from tests._postgres_database import needs_postgres

pytestmark = needs_postgres


@pytest.fixture
def at_once(db_session):
    """Run each of the given calls in a session of its own, all started together. A refusal is its code."""
    async def alone(call):
        async with AsyncSession(db_session.bind, expire_on_commit=False) as session:
            try:
                return await call(session)
            except PollRefused as refusal:
                await session.rollback()
                return refusal.code

    async def run(*calls):
        async with asyncio.timeout(30):
            return await asyncio.gather(*map(alone, calls))
    return run


async def test_polls_asked_at_the_same_moment_keep_the_two_limits(db_session, at_once):
    ada, _ = await make_portal_user(db_session, username="ada", role="admin")

    def ask(question: str):
        async def call(db):
            await create_poll(db, ada.id, poll_body(question=question))
            await db.commit()
            return "asked"
        return call

    assert sorted(await at_once(*[ask("Which movie?")] * 6)) == ["asked"] + ["poll_already_open"] * 5
    others = await at_once(*(ask(f"Number {n}?") for n in range(6)))
    assert sorted(others) == ["asked"] * 2 + ["poll_too_many_open"] * 4
    assert await db_session.scalar(select(func.count(Poll.id))) == 3
