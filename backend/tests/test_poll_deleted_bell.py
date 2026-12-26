"""A deleted poll leaves nothing on the bells, its result included, and nobody hears of one on its way out."""
import pytest
from sqlalchemy import select

from models.portal.event import MKNotification
from services.portal.polls import _store, announce_polls
from tests._polls_helpers import POLLS, add_poll, answered, ended, signed_in
from tests._portal_profile_helpers import make_portal_user

pytestmark = pytest.mark.asyncio


@pytest.fixture
async def members(client, db_session):
    for name, role in (("alice", "viewer"), ("bob", "viewer"), ("ada", "admin")):
        await make_portal_user(db_session, username=name, role=role)


async def _lines(db_session) -> list[str]:
    return list(await db_session.scalars(select(MKNotification.type).where(MKNotification.type.like("poll%"))))


async def test_a_deleted_poll_takes_the_line_of_its_result_along(client, db_session, members):
    poll_id, other = await add_poll(db_session), await add_poll(db_session)
    for poll in (poll_id, other):
        await answered(client, "alice", poll, [0])
        await ended(db_session, poll)
    await announce_polls(db_session)
    assert await _lines(db_session) == ["poll_result"] * 6
    assert (await signed_in(client, "ada").delete(f"{POLLS}/{poll_id}")).status_code == 200
    left = (await db_session.scalars(select(MKNotification.payload))).all()
    assert [line["poll_id"] for line in left] == [other] * 3


async def test_nobody_hears_of_the_result_of_a_poll_being_deleted(client, db_session, members, monkeypatch):
    poll_id, settle, told = await add_poll(db_session), _store.settle_polls, []
    await answered(client, "alice", poll_id, [0])

    async def while_the_task_comes_by(db, one):
        paid = await settle(db, one)
        told.append(await announce_polls(db))
        return paid

    monkeypatch.setattr(_store, "settle_polls", while_the_task_comes_by)
    assert (await signed_in(client, "ada").delete(f"{POLLS}/{poll_id}")).status_code == 200
    assert (told, await _lines(db_session)) == ([0], [])


async def test_a_deletion_cut_short_leaves_nobody_asked(client, db_session, members, monkeypatch):
    """Over already, the task that takes the lines back had not come by yet, and will find nothing to tell."""
    poll_id = await add_poll(db_session)
    await announce_polls(db_session)
    await ended(db_session, poll_id)
    assert set(await _lines(db_session)) == {"poll_opened"}

    async def breaks(*_args):
        raise RuntimeError("simulated")

    monkeypatch.setattr(_store, "settle_polls", breaks)
    with pytest.raises(RuntimeError):
        await _store.delete_poll(db_session, poll_id)
    await db_session.rollback()
    assert (await announce_polls(db_session), await _lines(db_session)) == (0, [])
