"""A window that goes wrong costs what it holds, and nobody else their messages."""
from datetime import timedelta

import pytest
from sqlalchemy import delete, select

from constants.notifications import (
    NOTIF_CHAT_MENTION,
    NOTIF_MAINTENANCE_STARTED,
    NOTIF_XP_BOOST_STARTED,
)
from models.portal.push_window import PushWindow
from models.user import User
from services.portal import notifications as bell
from services.portal.push import _dispatch, close_windows
from tests._push_bench import PushBench

BY_BOB = {"from": "Bob"}
NAMED = "Bob a écrit votre pseudo."


@pytest.fixture
async def bench(db_session, monkeypatch) -> PushBench:
    return await PushBench(db_session, monkeypatch).open()


@pytest.fixture
async def members(bench, make_user) -> list[int]:
    ids = [(await make_user(name, role="user")).id for name in ("alice", "bob", "carol")]
    for member in ids:
        await bench.give_phone(member, f"phone{member}")
    return ids


async def test_a_damaged_line_costs_its_own_group_and_no_other(bench, members, caplog):
    """A boost is only worth telling until its end, which this one lacks."""
    alice, bob, _ = members
    for _ in range(2):
        await bench.tell(alice, NOTIF_XP_BOOST_STARTED, {"name": "Test boost"})
    for _ in range(3):
        await bench.tell(bob, NOTIF_CHAT_MENTION, BY_BOB)
    bench.restart()
    bench.now += timedelta(minutes=6)

    assert await close_windows() == 2

    assert bench.bodies == [NAMED, "Et 2 autres, à retrouver dans la cloche."]
    assert NOTIF_XP_BOOST_STARTED in caplog.text
    # Emptied all the same: it does not come back every minute.
    assert (await bench.db.scalars(select(PushWindow.waiting))).all() == [None, None]
    assert await close_windows() == 0


async def test_an_account_deleted_as_a_batch_leaves_costs_the_others_nothing(
    bench, members, monkeypatch, caplog,
):
    """Its window cannot be written, nor any other of the same request."""
    alice, bob, carol = members
    read = _dispatch.audience_of

    async def audience_of(db, user_ids):
        audience = await read(db, user_ids)
        await db.execute(delete(User).where(User.id == carol))
        return audience

    monkeypatch.setattr(_dispatch, "audience_of", audience_of)
    await bell.create_many(bench.db, members, NOTIF_CHAT_MENTION, BY_BOB)
    await bell.create(bench.db, alice, NOTIF_MAINTENANCE_STARTED)
    await bench.db.commit()
    await bench.let_go()

    told = [endpoint.rsplit("/", 1)[1] for endpoint, _ in bench.got]
    assert told.count(f"phone{alice}") == 2
    assert told.count(f"phone{bob}") == 1
    assert "without grouping" in caplog.text
    # Nothing was left half open.
    assert (await bench.db.scalars(select(PushWindow))).all() == []
    assert bench.waits == 0
