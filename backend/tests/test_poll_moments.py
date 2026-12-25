"""What an answer whose author is not named to everybody must not leave: when it was given, or a sign on
its author. Looked for in every date of the database, in what the others see of a member, and in the
log, with the phones that follow the bell."""
import logging
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import DateTime, select, update

from core.datetimes import assume_utc
from models.base import Base
from models.portal.poll import Poll
from models.portal.profile import UserProfile
from services.portal.push import _dispatch
from services.portal.xp import xp_for_level
from tests._polls_helpers import NAMED, POLLS, add_poll, answered, ended, signed_in
from tests._portal_profile_helpers import make_portal_user
from tests._push_bench import PushBench

pytestmark = pytest.mark.asyncio
KEPT = [{"anonymous": True}, {"anonymous": False}]


def _key(settings: dict) -> dict:
    return {} if settings["anonymous"] else {"key": None}


@pytest.fixture
async def alice(client, db_session) -> int:
    """A hundred more reach the next level, which the bell tells and the phones receive."""
    user, _ = await make_portal_user(db_session, username="alice")
    long_ago = datetime(2026, 1, 1, tzinfo=UTC)
    await db_session.execute(update(UserProfile).values(xp=xp_for_level(2) - 100, updated_at=long_ago))
    await db_session.commit()
    return user.id


async def _dates_since(db_session, moment: datetime) -> list[str]:
    """Every date the database holds from this moment on, but those of the poll itself."""
    found = []
    for table in Base.metadata.sorted_tables:
        for column in table.columns:
            if isinstance(column.type, DateTime) and table is not Poll.__table__:
                dates = (await db_session.execute(select(column))).scalars()
                found += [f"{table.name}.{column.name}" for date in dates if date and assume_utc(date) >= moment]
    return found


@pytest.mark.parametrize("settings", KEPT)
async def test_no_date_is_written_when_somebody_answers(client, db_session, alice, settings):
    poll_id = await add_poll(db_session, **settings)
    before = datetime.now(UTC) - timedelta(milliseconds=1)
    assert (await answered(client, "alice", poll_id, [0], **_key(settings)))[0] == 200
    assert await _dates_since(db_session, before) == []

    await ended(db_session, poll_id)  # the witness: what is paid then is dated then
    assert {"mk_notifications.created_at", "user_profiles.updated_at"} <= set(await _dates_since(db_session, before))


@pytest.mark.parametrize("settings", [*KEPT, NAMED])
async def test_the_xp_on_show_does_not_name_who_just_answered(client, db_session, alice, settings):
    for name in ("bob", "mallory"):
        await make_portal_user(db_session, username=name)

    async def on_show() -> list:
        page = f"/api/portal/profiles/by-user-id/{alice}/public"
        return [(await signed_in(client, "mallory").get(url)).json() for url in ("/api/portal/achievements/leaderboard", page)]

    poll_id = await add_poll(db_session, **settings)
    before = await on_show()
    assert (await answered(client, "alice", poll_id, [0], **_key(settings)))[0] == 200
    assert (await signed_in(client, "mallory").get(POLLS)).json()["items"][0]["votes"] == [1, 0]
    assert (await on_show() == before) is (settings != NAMED)  # there, everybody reads her name already


@pytest.mark.parametrize("settings", KEPT)
async def test_the_phones_put_no_time_in_the_log(client, db_session, alice, settings, monkeypatch, caplog):
    """A phone that takes no message gets a line, with a number of its own. The other tests cut that
    chain short: here everything up to the line is the real code."""
    send = _dispatch.send_to_device
    bench = await PushBench(db_session, monkeypatch).open()
    monkeypatch.setattr(_dispatch, "send_to_device", send)

    async def nowhere(_host: str) -> list[str]:
        return []

    monkeypatch.setattr("core.url_safety.resolve_host", nowhere)
    await bench.give_phone(alice, "alice-phone")
    poll_id = await add_poll(db_session, **settings)
    caplog.set_level(logging.DEBUG, logger="mediakeeper")
    caplog.clear()

    await answered(client, "alice", poll_id, [0], **_key(settings))
    await bench.let_go()
    assert [record.getMessage() for record in caplog.records if record.name.startswith("mediakeeper")] == []

    await ended(db_session, poll_id)  # the witness: her new level is told then, and the line is seen
    await bench.let_go()
    assert any("[PUSH]" in record.getMessage() for record in caplog.records)
