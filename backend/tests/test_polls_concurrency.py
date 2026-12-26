"""Polls asked, answered and closed at the same moment, each on a connection of its own.

In-memory SQLite has one connection for everyone and takes no lock: only PostgreSQL tells.
"""
import asyncio
from datetime import UTC, datetime, timedelta
from functools import partial

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from constants.notifications import POLL_LINES
from models.portal.event import MKNotification
from models.portal.poll import Poll, PollAnswer
from models.portal.profile import UserProfile
from models.portal.xp_ledger import XpLedger
from models.user import User
from services.portal.gdpr_erased import prepare_erasure
from services.portal.polls import (
    PollRefused,
    _announce,
    _store,
    announce_polls,
    answer_poll,
    close_poll,
    correct_poll,
    create_poll,
    delete_poll,
    remove_text,
    settle_polls,
)
from tests._polls_helpers import NAMED, add_poll, bundle, ended, key_of, poll_body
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
    poll_id, alice = await add_poll(db_session, **({} if anonymous else NAMED)), members[0]
    key = key_of("alice") if anonymous else None
    paid = await at_once(*(partial(_answer, member=alice, poll_id=poll_id, picks=[n % 2], key=key) for n in range(5)))

    assert sorted(paid) == [0, 0, 0, 0, 0 if anonymous else 100]
    if anonymous:
        assert await db_session.scalar(select(func.count(PollAnswer.id))) == 1
        await ended(db_session, poll_id)
    assert await _paid(db_session, alice) == (100, 1)
    assert await db_session.scalar(select(func.count(PollAnswer.id))) == int(not anonymous)
    assert len(await bundle(db_session, poll_id)) == int(anonymous)


async def test_of_two_devices_answering_together_one_wins(db_session, at_once, members):
    poll_id, alice = await add_poll(db_session), members[0]
    said = await at_once(*(
        partial(_answer, member=alice, poll_id=poll_id, picks=[n], key=key_of(f"device {n}")) for n in range(2)
    ))
    assert sorted(map(str, said)) == ["0", "poll_answered_elsewhere"]
    assert len(await bundle(db_session, poll_id)) == 1


async def test_everybody_answering_at_once_is_heard(db_session, at_once, members):
    poll_id = await add_poll(db_session)
    paid = await at_once(*(
        partial(_answer, member=member, poll_id=poll_id, picks=[n % 2], key=key_of(str(member))) for n, member in enumerate(members)
    ))
    assert paid == [0] * len(members)
    picks = [ballot["picks"] for ballot in await bundle(db_session, poll_id)]
    assert (picks.count([0]), picks.count([1])) == (10, 10)


@pytest.mark.parametrize("anonymous", [True, False])
async def test_everybody_is_paid_once_whoever_pays(db_session, at_once, members, anonymous):
    """Two rounds of the task, and an administrator who deletes the poll, over each other."""
    poll_id = await add_poll(db_session, anonymous=anonymous, ends_in=timedelta(seconds=-1))
    db_session.add_all([
        PollAnswer(poll_id=poll_id, user_id=member, xp_due=True, **({"proof": "x" * 64} if anonymous else {"value": {"picks": [0]}}))
        for member in reversed(members)
    ])
    await db_session.commit()

    async def delete(db):
        await delete_poll(db, poll_id)
        await db.commit()
        return 0

    paid = await at_once(settle_polls, settle_polls, delete)
    assert sum(paid[:2]) <= len(members)  # the administrator paid the others
    assert [await _paid(db_session, member) for member in members] == [(100, 1)] * len(members)


async def test_a_poll_deleted_as_its_result_goes_out_leaves_no_line(db_session, at_once, members):
    for _ in range(5):
        poll_id = await add_poll(db_session, **NAMED, ends_in=timedelta(seconds=-1))
        db_session.add_all([PollAnswer(poll_id=poll_id, user_id=member, value={"picks": [0]}) for member in members[:5]])
        await db_session.commit()

        async def delete(db, poll_id=poll_id):
            await delete_poll(db, poll_id)
            await db.commit()

        await at_once(announce_polls, delete, announce_polls)
        assert await db_session.scalar(select(func.count(MKNotification.id))) == 0


async def test_a_poll_deleted_while_everybody_answers_pays_those_it_heard(db_session, at_once, members):
    poll_id = await add_poll(db_session)

    async def delete(db):
        await delete_poll(db, poll_id)
        await db.commit()

    answers = [partial(_answer, member=member, poll_id=poll_id, picks=[0], key=key_of("x")) for member in members]
    said = [*await at_once(answers[0]), *await at_once(*answers[1:10], delete, *answers[10:])]
    heard = [told for told in said if told is not None]
    assert heard[0] == 0 and set(heard) <= {0, "poll_over", "poll_not_found"}
    assert [await _paid(db_session, member) for member in members] == [(100, 1) if told == 0 else (0, 0) for told in heard]


async def test_an_answer_still_on_its_way_at_the_end_is_paid_by_the_next_round(db_session, members):
    poll_id, engine = await add_poll(db_session, ends_in=timedelta(seconds=-1)), db_session.bind
    db_session.add(PollAnswer(poll_id=poll_id, user_id=members[0], proof="x" * 64, xp_due=True))
    await db_session.commit()
    async with asyncio.timeout(30), AsyncSession(engine, expire_on_commit=False) as late:
        late.add(PollAnswer(poll_id=poll_id, user_id=members[1], proof="x" * 64, xp_due=True))
        await late.flush()
        assert await settle_polls(db_session) == 1
        await late.commit()
        assert await settle_polls(db_session) == 1
    assert [await _paid(db_session, member) for member in members[:2]] == [(100, 1)] * 2


async def test_an_account_being_deleted_is_left_out_of_the_announcement_and_not_waited_for(db_session, members):
    await add_poll(db_session)
    async with asyncio.timeout(30), AsyncSession(db_session.bind, expire_on_commit=False) as leaving:
        user = await leaving.get(User, members[0])
        await prepare_erasure(leaving, user)
        await leaving.delete(user)
        await leaving.flush()
        async with asyncio.timeout(5):
            assert await announce_polls(db_session) == 1
        await leaving.commit()
    assert await _asked(db_session) == members[1:]


async def test_an_account_deleted_while_it_is_paid_blocks_nobody(db_session, at_once, members):
    poll_id = await add_poll(db_session, ends_in=timedelta(seconds=-1))
    db_session.add_all([PollAnswer(poll_id=poll_id, user_id=member, proof="x" * 64, xp_due=True) for member in members])
    await db_session.commit()
    await at_once(settle_polls, *(partial(_erase, member=member) for member in members[:8]), settle_polls)
    await settle_polls(db_session)
    assert await db_session.scalar(select(func.count(PollAnswer.id))) == 0
    assert [await _paid(db_session, member) for member in members[8:]] == [(100, 1)] * 12


async def test_a_line_being_read_as_its_poll_is_deleted_goes_all_the_same(db_session, members, monkeypatch):
    poll_id, engine, settle = await add_poll(db_session), db_session.bind, _store.settle_polls
    await announce_polls(db_session)
    async with asyncio.timeout(30), AsyncSession(engine) as reader, AsyncSession(engine, expire_on_commit=False) as admin:
        await reader.scalars(select(MKNotification).where(MKNotification.user_id == members[0]).with_for_update())
        left = []

        async def once_it_is_read(db, one):
            left.extend(await _asked(db))
            await reader.rollback()
            return await settle(db, one)

        monkeypatch.setattr(_store, "settle_polls", once_it_is_read)
        await delete_poll(admin, poll_id)
        await admin.commit()
    assert (left, await _asked(db_session)) == ([members[0]], [])


async def test_a_poll_deleted_while_its_author_leaves_blocks_neither(db_session, members, monkeypatch):
    """Written twice by one transaction, a poll holds its author too, whose deletion waits for the poll."""
    poll_id, engine = await add_poll(db_session, author_id=members[0]), db_session.bind
    take_back, leaving = _store.take_back, []

    async def leave():
        async with AsyncSession(engine, expire_on_commit=False) as db:
            await _erase(db, members[0])

    async def while_the_author_leaves(db, lines):
        await take_back(db, lines)
        if not leaving:
            leaving.append(asyncio.create_task(leave()))
            await somebody_waits(engine)

    monkeypatch.setattr(_store, "take_back", while_the_author_leaves)
    async with asyncio.timeout(30), AsyncSession(engine, expire_on_commit=False) as admin:
        await delete_poll(admin, poll_id)
        await admin.commit()
        await leaving[0]
    assert await db_session.scalar(select(func.count(Poll.id))) == 0
    assert await db_session.scalar(select(User.id).where(User.id == members[0])) is None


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


async def _asked(db_session) -> list[int]:
    """Whose bell asks to answer a poll, once for each line."""
    return list(await db_session.scalars(
        select(MKNotification.user_id).where(MKNotification.type.in_(POLL_LINES)).order_by(MKNotification.user_id)
    ))


async def test_two_rounds_at_once_tell_everybody_once(db_session, at_once, members):
    poll_id = await add_poll(db_session)
    assert sorted(await at_once(announce_polls, announce_polls, announce_polls)) == [0, 0, 1]
    assert await _asked(db_session) == members
    await at_once(partial(_answer, member=members[0], poll_id=poll_id, picks=[0], key=key_of("x")))
    await db_session.execute(update(Poll).values(ends_at=datetime.now(UTC)))
    await db_session.commit()
    assert sorted(await at_once(announce_polls, announce_polls)) == [0, 1]
    assert await _asked(db_session) == []
    assert await db_session.scalar(select(func.count(MKNotification.id)).where(MKNotification.type == "poll_result")) == len(members)


async def test_a_poll_told_by_another_round_meanwhile_is_let_go_of(db_session, members):
    """Held for nothing, it would keep whoever answers it waiting for as long as the next one takes."""
    first, second = [await add_poll(db_session, question=question, announced_at=None) for question in ("One?", "Two?")]
    async with asyncio.timeout(30), AsyncSession(db_session.bind) as other, AsyncSession(db_session.bind) as db:
        told = await other.get(Poll, first, with_for_update=True)
        polls = _announce._each(db, Poll.announced_at.is_(None))
        due = asyncio.create_task(anext(polls))
        await somebody_waits(db_session.bind)
        told.announced_at = datetime.now(UTC)
        await other.commit()
        assert (await due).id == second
        assert await other.scalar(select(Poll.id).where(Poll.id == first).with_for_update(nowait=True)) == first
        await polls.aclose()


async def test_whoever_answers_as_the_reminder_goes_out_is_not_asked_again(db_session, at_once, members, monkeypatch):
    monkeypatch.setattr(_announce, "REMINDER_HOUR", 0)
    asked = datetime.now(UTC) - timedelta(days=2)
    poll_id = await add_poll(db_session, created_at=asked, announced_at=asked, ends_in=timedelta(days=9))
    db_session.add_all([MKNotification(user_id=member, type="poll_opened", payload={"poll_id": poll_id}) for member in members])
    await db_session.commit()

    answers = [partial(_answer, member=member, poll_id=poll_id, picks=[0], key=key_of("x")) for member in members[:10]]
    assert await at_once(*answers[:5], announce_polls, *answers[5:]) == [0] * 5 + [1] + [0] * 5
    assert await _asked(db_session) == members[10:]


async def _erase(db, member: int):
    user = await db.get(User, member)
    await prepare_erasure(db, user)
    await db.delete(user)
    await db.commit()


async def test_an_account_deleted_while_it_answers_leaves_a_voice_or_none(db_session, at_once, members):
    for member in members[:8]:
        poll_id = await add_poll(db_session)
        await at_once(partial(_answer, member=member, poll_id=poll_id, picks=[0], key=key_of("x")), partial(_erase, member=member))
        rows = (await db_session.scalars(select(PollAnswer.user_id).where(PollAnswer.poll_id == poll_id))).all()
        assert rows == [None] * len(await bundle(db_session, poll_id))
    assert await db_session.scalar(select(func.count(User.id))) == len(members) - 8
