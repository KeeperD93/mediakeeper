"""Polls asked, answered and closed at the same moment, each on a connection of its own.

In-memory SQLite has one connection for everyone and takes no lock: only PostgreSQL tells.
"""
import asyncio
from functools import partial

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.portal.poll import Poll, PollAnswer
from models.portal.profile import UserProfile
from models.portal.xp_ledger import XpLedger
from models.user import User
from services.portal.gdpr_erased import prepare_erasure
from services.portal.polls import (
    PollRefused,
    answer_poll,
    close_poll,
    correct_poll,
    create_poll,
    delete_poll,
    remove_text,
)
from tests._polls_helpers import add_poll, bundle, key_of, poll_body
from tests._portal_profile_helpers import make_portal_user
from tests._postgres_database import needs_postgres, somebody_waits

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


async def _answer(db, member: int, poll_id: int, picks: list[int], key: str | None):
    return await answer_poll(db, member, poll_id, revision=1, picks=picks, text=None, key=key)


@pytest.fixture
async def members(db_session) -> list[int]:
    return [(await make_portal_user(db_session, username=f"member{n:02}"))[0].id for n in range(20)]


async def _paid(db_session, member: int) -> tuple[int, int]:
    """The XP of a member, and in how many rows they earned it."""
    xp = await db_session.scalar(select(UserProfile.xp).where(UserProfile.user_id == member))
    return xp, await db_session.scalar(select(func.count(XpLedger.id)).where(XpLedger.user_id == member))


@pytest.mark.parametrize("anonymous", [True, False])
async def test_five_clicks_make_one_answer_paid_once(db_session, at_once, members, anonymous):
    poll_id, alice = await add_poll(db_session, anonymous=anonymous), members[0]
    key = key_of("alice") if anonymous else None
    paid = await at_once(*(partial(_answer, member=alice, poll_id=poll_id, picks=[n % 2], key=key) for n in range(5)))

    assert sorted(paid) == [0, 0, 0, 0, 100]
    assert await _paid(db_session, alice) == (100, 1)
    assert await db_session.scalar(select(func.count(PollAnswer.id))) == 1
    assert len(await bundle(db_session, poll_id)) == int(anonymous)


async def test_of_two_devices_answering_together_one_wins(db_session, at_once, members):
    poll_id, alice = await add_poll(db_session), members[0]
    said = await at_once(*(
        partial(_answer, member=alice, poll_id=poll_id, picks=[n], key=key_of(f"device {n}")) for n in range(2)
    ))
    assert sorted(map(str, said)) == ["100", "poll_answered_elsewhere"]
    assert len(await bundle(db_session, poll_id)) == 1


async def test_everybody_answering_at_once_is_heard(db_session, at_once, members):
    poll_id = await add_poll(db_session)
    paid = await at_once(*(
        partial(_answer, member=member, poll_id=poll_id, picks=[n % 2], key=key_of(str(member))) for n, member in enumerate(members)
    ))
    assert paid == [100] * len(members)
    picks = [ballot["picks"] for ballot in await bundle(db_session, poll_id)]
    assert (picks.count([0]), picks.count([1])) == (10, 10)


@pytest.mark.parametrize(("change", "refused"), [
    (partial(close_poll), "poll_over"),
    (partial(delete_poll), "poll_not_found"),
    (partial(correct_poll, revision=1, asked=poll_body(question="Corrected?")), "poll_changed"),
])
async def test_an_answer_waits_for_what_the_administrator_is_doing(db_session, members, change, refused):
    poll_id, engine = await add_poll(db_session), db_session.bind

    async def late_answer():
        async with AsyncSession(engine, expire_on_commit=False) as db:
            with pytest.raises(PollRefused) as told:
                await _answer(db, members[0], poll_id, [0], key_of("alice"))
            return told.value.code

    async with asyncio.timeout(30), AsyncSession(engine, expire_on_commit=False) as admin:
        await change(admin, poll_id)
        waiting = asyncio.create_task(late_answer())
        await somebody_waits(engine)
        await admin.commit()
        assert await waiting == refused
    assert await _paid(db_session, members[0]) == (0, 0)


async def test_an_answer_given_while_a_text_is_removed_is_kept(db_session, members):
    poll_id, engine = await add_poll(db_session, options=[], free_text=True), db_session.bind

    async def write(member: int, text: str):
        async with AsyncSession(engine, expire_on_commit=False) as db:
            await answer_poll(db, member, poll_id, revision=1, picks=[0], text=text, key=key_of(str(member)))

    await write(members[0], "Rude")
    async with asyncio.timeout(30), AsyncSession(engine, expire_on_commit=False) as admin:
        await remove_text(admin, poll_id, "Rude")
        waiting = asyncio.create_task(write(members[1], "A western"))
        await somebody_waits(engine)
        await admin.commit()
        await waiting
    assert await bundle(db_session, poll_id) == [{"picks": [0], "text": "A western"}]


async def test_an_account_deleted_while_it_answers_leaves_a_voice_or_none(db_session, at_once, members):
    async def erase(db, member: int):
        user = await db.get(User, member)
        await prepare_erasure(db, user)
        await db.delete(user)
        await db.commit()

    for member in members[:8]:
        poll_id = await add_poll(db_session)
        await at_once(partial(_answer, member=member, poll_id=poll_id, picks=[0], key=key_of("x")), partial(erase, member=member))
        rows = (await db_session.scalars(select(PollAnswer.user_id).where(PollAnswer.poll_id == poll_id))).all()
        assert rows == [None] * len(await bundle(db_session, poll_id))
    assert await db_session.scalar(select(func.count(User.id))) == len(members) - 8
