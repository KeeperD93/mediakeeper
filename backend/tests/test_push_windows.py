"""What follows a message too closely reaches the phone as one: the first leaves at once,
the others five minutes after it, counted, a restart in the middle notwithstanding."""
import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.env_vars import MK_INSTANCE_ROLE
from constants.notifications import (
    NOTIF_CHAT_MENTION,
    NOTIF_EVENT_INVITATION,
    NOTIF_LEVEL_UP,
    NOTIF_MAINTENANCE_STARTED,
    NOTIF_NEWS_PUBLISHED,
    NOTIF_REQUEST_AVAILABLE,
)
from core.instance_role import unattended_work
from models.portal.event import MKNotification
from models.portal.profile import UserProfile
from models.portal.push_window import PushWindow
from services.portal import notifications as bell
from services.portal.push import _windows, close_windows
from services.settings._kv import set_settings_map
from tests._postgres_database import needs_postgres
from tests._push_bench import PushBench

BY_BOB = {"from": "Bob"}
NAMED = "Bob a écrit votre pseudo."


@pytest.fixture
async def bench(db_session, monkeypatch) -> PushBench:
    return await PushBench(db_session, monkeypatch).open()


@pytest.fixture
async def alice(bench, make_user) -> int:
    user = await make_user("alice", role="user")
    await bench.give_phone(user.id, "alice-phone")
    return user.id


async def test_ten_mentions_in_two_minutes_make_two_messages(bench, alice):
    start = bench.now
    for _ in range(10):
        await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
        bench.now += timedelta(seconds=12)
    assert bench.bodies == [NAMED]
    assert bench.waits == 1

    await bench.time_goes_by()

    assert bench.bodies == [NAMED, "Et 9 autres, à retrouver dans la cloche."]
    first, rest = (payload for _, payload in bench.got)
    assert rest["title"] == first["title"]
    assert rest["url"] == "/portal?open=notifications"
    assert bench.now == start + timedelta(minutes=5)
    assert len(list(await bench.db.scalars(select(MKNotification.id)))) == 10


async def test_a_batch_written_at_once_keeps_to_the_same_window(bench, alice):
    for _ in range(3):
        await bell.create(bench.db, alice, NOTIF_CHAT_MENTION, BY_BOB)
    await bench.db.commit()
    await bench.let_go()

    await bench.time_goes_by()

    assert bench.bodies == [NAMED, "Et 2 autres, à retrouver dans la cloche."]


async def test_one_alone_says_what_it_is(bench, alice):
    await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
    await bench.tell(alice, NOTIF_CHAT_MENTION, {"from": "Carol"})
    await bench.time_goes_by()

    assert bench.bodies == [NAMED, "Carol a écrit votre pseudo."]


async def test_a_window_over_the_next_one_leaves_at_once(bench, alice):
    await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
    bench.now += timedelta(minutes=4, seconds=59)
    await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
    await bench.time_goes_by()
    assert len(bench.got) == 2

    await bench.tell(alice, NOTIF_CHAT_MENTION, {"from": "Dave"})

    assert bench.bodies[2:] == ["Dave a écrit votre pseudo."]


async def test_each_member_and_each_situation_has_its_own_window(bench, alice, make_user):
    bob = (await make_user("bob", role="user")).id
    await bench.give_phone(bob, "bob-phone")

    await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
    await bench.tell(bob, NOTIF_CHAT_MENTION, {"from": "Alice"})
    await bench.tell(alice, NOTIF_LEVEL_UP, {"level": 3})

    assert len(bench.got) == 3


async def test_the_windows_of_an_announcement_are_closed_together(bench, alice, make_user):
    """One wait and one reading for everybody, whatever the number of members."""
    others = [(await make_user(name, role="user")).id for name in ("bob", "carol", "dave")]
    for member in others:
        await bench.give_phone(member, f"phone{member}")
    for title in ("One", "Two", "Three"):
        await bell.create_many(
            bench.db, [alice, *others], NOTIF_NEWS_PUBLISHED, {"title": title, "count": 1},
        )
        await bench.db.commit()
        await bench.let_go()
    assert len(bench.got) == 4
    assert bench.waits == 1

    await bench.time_goes_by()

    assert bench.bodies[4:] == ["Et 2 autres, à retrouver dans la cloche."] * 4
    assert len({endpoint for endpoint, _ in bench.got[4:]}) == 4


async def test_what_was_read_or_taken_off_the_bell_meanwhile_no_longer_counts(bench, alice):
    lines = [await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB) for _ in range(5)]
    await bell.mark_read(bench.db, alice, lines[1])
    await bench.db.execute(delete(MKNotification).where(MKNotification.id == lines[2]))
    await bench.db.commit()
    await bench.time_goes_by()
    assert bench.bodies[1:] == ["Et 2 autres, à retrouver dans la cloche."]

    await bench.tell(alice, NOTIF_LEVEL_UP, {"level": 3})
    await bench.tell(alice, NOTIF_LEVEL_UP, {"level": 4})
    await bell.mark_all_read(bench.db, alice)
    await bench.db.commit()
    await bench.time_goes_by()

    assert bench.bodies[2:] == ["Vous avez atteint le niveau 3."]


async def test_an_event_begun_meanwhile_is_not_counted_either(bench, alice):
    """And one left alone keeps off a locked screen what a message on its own would."""
    def invitation(minutes: int) -> dict:
        start = bench.now + timedelta(minutes=minutes)
        return {"event_id": minutes, "title": "Test Movie night", "from": f"Bob {minutes}",
                "scheduled_at": start.isoformat()}

    for minutes in (60, 2, 90):
        await bench.tell(alice, NOTIF_EVENT_INVITATION, invitation(minutes))
    await bench.time_goes_by()
    assert bench.bodies == ["Bob 60 vous invite.", "Bob 90 vous invite."]

    for minutes in (60, 2, 90, 80):
        await bench.tell(alice, NOTIF_EVENT_INVITATION, invitation(minutes))
    await bench.time_goes_by()

    # The two that have not started, for as long as the later one means something.
    assert bench.bodies[3:] == ["Et 2 autres, à retrouver dans la cloche."]
    assert bench.lasting[3:] == [85 * 60]


async def test_what_cannot_wait_is_never_grouped(bench, alice):
    for _ in range(3):
        await bench.tell(alice, NOTIF_MAINTENANCE_STARTED)

    assert len(bench.got) == 3
    assert (await bench.db.scalars(select(PushWindow))).all() == []


async def test_a_member_without_a_device_opens_no_window(bench, make_user):
    carol = (await make_user("carol", role="user")).id

    await bench.tell(carol, NOTIF_CHAT_MENTION, BY_BOB)

    assert (await bench.db.scalars(select(PushWindow))).all() == []


async def test_only_the_lines_let_out_are_counted_not_what_else_the_bell_holds(bench, alice):
    """A line written on the bell alone leaves no trace of why: the window has its own list."""
    await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
    await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
    bench.db.add_all(
        MKNotification(user_id=alice, type=NOTIF_CHAT_MENTION, payload=BY_BOB, read=False)
        for _ in range(4)
    )
    await bench.db.commit()

    await bench.time_goes_by()

    assert bench.bodies == [NAMED, NAMED]


async def test_what_a_test_instance_writes_on_its_own_never_joins_a_group(
    bench, alice, monkeypatch,
):
    """Settled as each line is written: the group only leaves minutes later."""
    monkeypatch.setenv(MK_INSTANCE_ROLE, "dev")
    with unattended_work():
        await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
    assert (await bench.db.scalars(select(PushWindow))).all() == []

    for unattended in (False, False, True, False, True):
        with unattended_work(unattended):
            await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
    with unattended_work():
        await bench.time_goes_by()

    assert bench.bodies == [NAMED, "Et 2 autres, à retrouver dans la cloche."]


async def test_a_restart_loses_nothing_of_what_was_waiting(bench, alice):
    for _ in range(4):
        await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
    bench.restart()
    # Its end has not come yet.
    assert await close_windows() == 0

    bench.now += timedelta(minutes=7)
    assert await close_windows() == 1
    assert bench.bodies == [NAMED, "Et 3 autres, à retrouver dans la cloche."]

    # Once only, whoever asks next.
    assert await close_windows() == 0
    assert len(bench.got) == 2


async def test_the_next_message_brings_along_what_a_restart_left(bench, alice):
    for _ in range(3):
        await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
    bench.restart()
    bench.now += timedelta(minutes=7)

    await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
    await bench.time_goes_by()

    assert bench.bodies == [NAMED, "Et 3 autres, à retrouver dans la cloche."]


async def test_what_waited_too_long_stays_on_the_bell(bench, alice):
    """A backup put back days later, or a server down all night."""
    for _ in range(3):
        await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
    bench.restart()
    bench.now += timedelta(hours=1, minutes=6)

    assert await close_windows() == 0
    await bench.tell(alice, NOTIF_CHAT_MENTION, {"from": "Dave"})
    await bench.time_goes_by()

    bench.now += timedelta(minutes=6)
    assert await close_windows() == 0
    assert bench.bodies == [NAMED, "Dave a écrit votre pseudo."]


async def test_a_window_closed_elsewhere_and_open_again_is_left_alone(bench, alice):
    """The wait of the first window ends on one somebody else emptied, then filled anew."""
    await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
    await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
    window = (await bench.db.scalars(select(PushWindow))).one()
    window.closes_at, window.waiting = bench.now + timedelta(minutes=8), [99]
    await bench.db.commit()

    await bench.time_goes_by()

    await bench.db.refresh(window)
    assert window.waiting == [99]
    assert len(bench.got) == 1


async def test_an_instance_switched_off_opens_nothing_and_drops_what_waited(bench, alice):
    for _ in range(3):
        await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
    await set_settings_map(bench.db, {"portal.push.enabled": "false"})
    await bench.db.commit()

    await bench.tell(alice, NOTIF_LEVEL_UP, {"level": 3})
    await bench.time_goes_by()

    assert len(bench.got) == 1
    assert (await bench.db.scalars(select(PushWindow.kind))).all() == [NOTIF_CHAT_MENTION]


async def test_the_group_is_told_in_the_language_of_its_reader(bench, alice):
    profile = (await bench.db.scalars(select(UserProfile))).one()
    profile.language = "en"
    await bench.db.commit()

    for _ in range(3):
        await bench.tell(alice, NOTIF_REQUEST_AVAILABLE,
                         {"tmdb_id": 12345, "media_type": "movie", "title": "Test Movie"})
    await bench.time_goes_by()

    assert bench.bodies == ["Test Movie is now available.", "And 2 more, waiting in the bell."]


@needs_postgres
async def test_two_processes_at_once_send_the_first_only_once(db_session, make_user):
    """Each on a connection of its own, as the web server and the worker are."""
    alice = (await make_user("alice", role="user")).id
    now = datetime.now(UTC)

    class Line:
        user_id, kind = alice, NOTIF_CHAT_MENTION

        def __init__(self, row_id: int) -> None:
            self.row_id = row_id

    async def admit(row_id: int):
        async with AsyncSession(db_session.bind, expire_on_commit=False) as db:
            answer = await _windows.admit(db, [Line(row_id)], now)
            await db.commit()
            return answer

    async def take():
        async with AsyncSession(db_session.bind, expire_on_commit=False) as db:
            groups = await _windows.take(db)
            await db.commit()
            return groups

    async with asyncio.timeout(30):
        answers = await asyncio.gather(*map(admit, range(1, 6)))
        taken = await asyncio.gather(*(take() for _ in range(3)))

    assert sorted(len(leaving) for leaving, _ in answers) == [0, 0, 0, 0, 1]
    assert sum(len(to_close) for _, to_close in answers) == 1
    first = next(leaving[0].row_id for leaving, _ in answers if leaving)
    [group] = [group for groups in taken for group in groups]
    assert sorted(group.waiting) == sorted({1, 2, 3, 4, 5} - {first})
