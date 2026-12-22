"""When the one message a day leaves: at the hour the member picked, on the clock of the
instance, once at most, late or not, and never in their quiet hours."""
import asyncio
from datetime import UTC, datetime, time, timedelta

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from constants.env_vars import MK_INSTANCE_ROLE
from constants.notifications import NOTIF_CHAT_MENTION, NOTIF_NEWS_PUBLISHED
from core.instance_role import unattended_work
from services.portal import notification_summary, notification_timing
from services.settings import set_setting
from services.settings._kv import set_settings_map
from tests._postgres_database import needs_postgres
from tests._push_bench import PushBench, january, summary_reader

BY_BOB = {"from": "Bob"}


@pytest.fixture
async def bench(db_session, monkeypatch) -> PushBench:
    return await PushBench(db_session, monkeypatch).open()


@pytest.fixture
async def alice(bench, make_user) -> int:
    return await summary_reader(bench, make_user)


@pytest.mark.parametrize("hour", [9, 15, 22])
async def test_once_a_day_at_most_however_late_and_often_the_task_runs(bench, alice, hour):
    await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)

    sent = 0
    for minute in (0, 1, 30):
        bench.now = january(15, hour, minute)
        await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
        sent += await bench.summaries()
    assert sent == 1

    # The next day has its own, at its own hour: the lateness is not carried over.
    bench.now = january(16, 8, 59)
    assert await bench.summaries() == 0
    bench.now = january(16, 9)
    assert await bench.summaries() == 1


async def test_the_hour_and_the_day_are_those_of_the_instance(bench, alice):
    """Tokyo is nine hours ahead: eight there on the 15th is still the 14th here."""
    await set_setting(bench.db, "system.timezone", "Asia/Tokyo")
    bench.now = january(14, 22, 59)
    await bench.pick(alice, summary_at=time(8))
    await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
    assert await bench.summaries() == 0

    bench.now = january(14, 23)
    assert await bench.summaries() == 1
    bench.now = january(15, 1)
    await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
    assert await bench.summaries() == 0


async def test_a_day_that_skips_the_hour_picked_still_has_its_summary(bench, alice):
    """The clocks of Paris went from 02:00 to 03:00 on 29 March 2026."""
    await set_setting(bench.db, "system.timezone", "Europe/Paris")
    bench.now = datetime(2026, 3, 28, 12, tzinfo=UTC)
    await bench.pick(alice, summary_at=time(2, 30))
    await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)

    bench.now = datetime(2026, 3, 29, 0, 59, tzinfo=UTC)
    assert await bench.summaries() == 0
    bench.now = datetime(2026, 3, 29, 1, 0, tzinfo=UTC)
    assert await bench.summaries() == 1


async def test_a_day_that_has_the_hour_twice_has_one_summary(bench, alice):
    """The clocks of Paris go from 03:00 back to 02:00 on 25 October 2026."""
    await set_setting(bench.db, "system.timezone", "Europe/Paris")
    bench.now = datetime(2026, 10, 24, 12, tzinfo=UTC)
    await bench.pick(alice, summary_at=time(2, 30))

    sent = 0
    for minutes in range(0, 180, 10):
        bench.now = datetime(2026, 10, 25, tzinfo=UTC) + timedelta(minutes=minutes)
        await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
        sent += await bench.summaries()
    assert sent == 1


async def test_turned_off_it_leaves_the_phone_told_as_things_happen(bench, alice):
    await bench.pick(alice, summary_enabled=False)
    await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
    assert len(bench.got) == 1

    bench.now = january(15, 9)
    assert await bench.summaries() == 0


async def test_turned_on_after_its_hour_it_starts_the_next_day(bench, make_user):
    bob = (await make_user("bob", role="user")).id
    await bench.give_phone(bob, "bob-phone")
    bench.now = january(15, 15)
    await bench.pick(bob, summary_enabled=True)
    await bench.tell(bob, NOTIF_CHAT_MENTION, BY_BOB)
    assert await bench.summaries() == 0

    bench.now = january(16, 9)
    assert await bench.summaries() == 1


async def test_turned_on_before_its_hour_it_starts_the_same_day(bench, make_user):
    bob = (await make_user("bob", role="user")).id
    await bench.give_phone(bob, "bob-phone")
    bench.now = january(15, 8)
    await bench.pick(bob, summary_enabled=True)
    await bench.tell(bob, NOTIF_CHAT_MENTION, BY_BOB)

    bench.now = january(15, 9)
    assert await bench.summaries() == 1


async def test_an_hour_moved_to_the_next_minute_is_kept_the_same_day_but_never_twice(
    bench, make_user,
):
    bob = (await make_user("bob", role="user")).id
    await bench.give_phone(bob, "bob-phone")
    bench.now = january(15, 15)
    await bench.pick(bob, summary_enabled=True)
    await bench.tell(bob, NOTIF_CHAT_MENTION, BY_BOB)
    await bench.pick(bob, summary_at=time(15, 2))
    assert await bench.summaries() == 0

    bench.now = january(15, 15, 2)
    assert await bench.summaries() == 1

    await bench.pick(bob, summary_at=time(15, 10))
    await bench.tell(bob, NOTIF_CHAT_MENTION, BY_BOB)
    bench.now = january(15, 15, 11)
    assert await bench.summaries() == 0


async def test_an_hour_in_the_quiet_hours_waits_for_their_end(bench, alice):
    await bench.pick(alice, quiet_enabled=True, summary_at=time(23, 30))
    bench.now = january(15, 23, 31)
    await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
    assert await bench.summaries() == 0

    for day in (16, 17):
        bench.now = january(day, 6, 59)
        await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
        assert await bench.summaries() == 0
        bench.now = january(day, 7)
        assert await bench.summaries() == 1


@pytest.mark.parametrize("picked, night, last, change, leaves", [
    # Turned on in the evening, the night moves the one of that day to its end.
    (time(23, 30), False, january(14, 23, 30), {"quiet_enabled": True}, january(16, 7)),
    # Turned off, it gives back the hour picked, but the day had its own at seven.
    (time(23, 30), True, january(15, 7), {"quiet_enabled": False}, january(16, 23, 30)),
    # Only moved, by one end or the other.
    (time(23, 30), True, january(15, 7), {"quiet_until": time(6)}, january(16, 6)),
    (time(22, 30), True, january(14, 22, 30), {"quiet_from": time(22)}, january(16, 7)),
])
async def test_a_change_of_the_quiet_hours_never_sends_one_at_once(
    bench, make_user, picked, night, last, change, leaves,
):
    bob = (await make_user("bob", role="user")).id
    await bench.give_phone(
        bob, "bob-phone", summary_enabled=True, summary_at=picked, quiet_enabled=night,
        summary_from=january(10, 0).date(), summary_settled_at=last,
    )
    bench.now = january(15, 20)
    await bench.tell(bob, NOTIF_CHAT_MENTION, BY_BOB)
    await bench.pick(bob, **change)

    for early in (january(15, 20, 1), leaves - timedelta(minutes=1)):
        bench.now = early
        assert await bench.summaries() == 0
    bench.now = leaves
    assert await bench.summaries() == 1


async def test_a_late_one_never_breaks_the_night(bench, alice):
    await bench.pick(alice, quiet_enabled=True)
    await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)

    for late in (january(15, 23, 5), january(16, 1)):
        bench.now = late
        assert await bench.summaries() == 0
    bench.now = january(16, 9)
    assert await bench.summaries() == 1


@pytest.fixture
async def readers(bench, alice, make_user, monkeypatch) -> list[int]:
    """Five of them, two at a time."""
    monkeypatch.setattr(notification_summary, "SUMMARIES_AT_ONCE", 2, raising=False)
    others = [(await make_user(f"member{n}", role="user")).id for n in range(4)]
    for member in others:
        await bench.give_phone(member, f"phone{member}")
        await bench.pick(member, summary_enabled=True)
    for member in (alice, *others):
        await bench.tell(member, NOTIF_CHAT_MENTION, BY_BOB)
    bench.now = january(15, 9)
    return [alice, *others]


async def test_a_server_stopped_in_the_middle_costs_nobody_theirs(bench, readers, monkeypatch):
    write = notification_summary._write

    async def stopped(db, user_id, **how):
        if user_id == readers[3]:
            raise asyncio.CancelledError
        return await write(db, user_id, **how)

    monkeypatch.setattr(notification_summary, "_write", stopped)
    with pytest.raises(asyncio.CancelledError):
        await bench.summaries()
    assert len(bench.got) == 2

    monkeypatch.setattr(notification_summary, "_write", write)
    bench.now = january(15, 9, 2)
    assert await bench.summaries() == 3
    assert len({endpoint for endpoint, _ in bench.got}) == 5


async def test_no_connection_waits_while_they_are_sent(bench, readers, monkeypatch):
    push_to, held = notification_summary.push_to, []
    async with AsyncSession(bench.db.bind, expire_on_commit=False) as db:
        async def watched(messages):
            held.append(db.in_transaction())
            await push_to(messages)

        monkeypatch.setattr(notification_summary, "push_to", watched)
        assert await notification_summary.send_due_summaries(db) == 5

    assert held == [False] * 3


async def test_an_instance_switched_off_keeps_it_for_when_it_is_back(bench, alice):
    await bench.tell(alice, NOTIF_NEWS_PUBLISHED, {"title": "Test news", "count": 1})
    await set_settings_map(bench.db, {"portal.push.enabled": "false"})
    await bench.db.commit()
    bench.now = january(15, 9)
    assert await bench.summaries() == 0

    await set_settings_map(bench.db, {"portal.push.enabled": "true"})
    await bench.db.commit()
    bench.now = january(15, 10)
    assert await bench.summaries() == 1


async def test_a_test_instance_sends_none_on_its_own(bench, alice, monkeypatch):
    """The phones it holds were copied from the real one. Asked for, it does."""
    monkeypatch.setenv(MK_INSTANCE_ROLE, "preprod")
    await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
    bench.now = january(15, 9)

    with unattended_work():
        assert await bench.summaries() == 0
    assert await bench.summaries() == 1


@needs_postgres
async def test_two_passes_at_once_take_it_once(bench, alice):
    async def take(_):
        async with AsyncSession(bench.db.bind, expire_on_commit=False) as db:
            return await notification_timing.settle_summaries(db, [alice], january(15, 9), UTC)

    async with asyncio.timeout(30):
        taken = await asyncio.gather(*map(take, range(4)))

    assert sorted(taken, key=len) == [set(), set(), set(), {alice}]
