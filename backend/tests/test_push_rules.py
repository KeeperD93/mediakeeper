"""Which rule answers for a notification on its way to a phone: turned off, then what
cannot wait, then the daily summary, then the quiet hours, then the grouping. Each
neighbour of the order is told apart here, one pair at a time."""
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import func, select

from constants.notifications import (
    CROSSING,
    NOTIF_ACCESS_ENDING,
    NOTIF_ADMIN_MESSAGE,
    NOTIF_CHAT_MENTION,
    NOTIF_DISPLAY_NAME_RESET,
    NOTIF_EVENT_ROOM_OPEN,
    NOTIF_MAINTENANCE_STARTED,
    NOTIF_NEW_DEVICE,
    NOTIF_NEWS_PUBLISHED,
    NOTIF_PASSWORD_CHANGED,
    NOTIF_SIGN_IN_REFUSED,
    SITUATIONS,
)
from models.portal.event import MKNotification
from models.portal.notification_settings import UserNotificationSettings
from services.portal.notification_timing import Timing
from services.portal.push import close_windows
from services.portal.push._rules import Reader, Rule, rule_for
from services.settings import set_setting
from tests._push_bench import PushBench

BY_BOB = {"from": "Bob"}
DAY = datetime(2026, 1, 15, 12, tzinfo=UTC)
NIGHT = datetime(2026, 1, 15, 23, 30, tzinfo=UTC)
EVERYTHING = Timing(quiet_enabled=True, summary_enabled=True)
QUIET = Timing(quiet_enabled=True)


def test_nothing_else_crosses_the_night_and_the_summary():
    """What the user decided: maintenance, the security of the account, and the reminder
    of a movie night they said yes to. The end of an access and a message from the
    administration wait."""
    assert CROSSING == {
        NOTIF_MAINTENANCE_STARTED, NOTIF_NEW_DEVICE, NOTIF_SIGN_IN_REFUSED,
        NOTIF_PASSWORD_CHANGED, NOTIF_DISPLAY_NAME_RESET, NOTIF_EVENT_ROOM_OPEN,
    }


def test_turned_off_comes_before_crossing():
    off = Reader({NOTIF_EVENT_ROOM_OPEN: False}, EVERYTHING)
    assert rule_for(NOTIF_EVENT_ROOM_OPEN, off, NIGHT) is Rule.TURNED_OFF
    assert rule_for(NOTIF_EVENT_ROOM_OPEN, Reader(timing=EVERYTHING), NIGHT) is Rule.CROSSES


@pytest.mark.parametrize("kind", sorted(CROSSING))
def test_crossing_comes_before_the_summary_and_the_night(kind):
    assert rule_for(kind, Reader(timing=Timing(summary_enabled=True)), DAY) is Rule.CROSSES
    assert rule_for(kind, Reader(timing=QUIET), NIGHT) is Rule.CROSSES


@pytest.mark.parametrize("kind", sorted(set(SITUATIONS) - CROSSING))
def test_everything_else_waits_for_the_summary_then_the_morning(kind):
    on = {kind: True}
    assert rule_for(kind, Reader(on, EVERYTHING), NIGHT) is Rule.SUMMARY
    assert rule_for(kind, Reader(on, QUIET), NIGHT) is Rule.QUIET
    assert rule_for(kind, Reader(on, QUIET), DAY) is Rule.GROUPED


def test_a_locked_line_is_never_off_whatever_the_account_holds():
    reader = Reader({NOTIF_ADMIN_MESSAGE: False, NOTIF_NEW_DEVICE: False})
    assert rule_for(NOTIF_ADMIN_MESSAGE, reader, DAY) is Rule.GROUPED
    assert rule_for(NOTIF_NEW_DEVICE, reader, DAY) is Rule.CROSSES


def test_a_situation_the_catalogue_does_not_know_yet_is_told():
    assert rule_for("test_situation", Reader(), DAY) is Rule.GROUPED


@pytest.fixture
async def bench(db_session, monkeypatch) -> PushBench:
    bench = PushBench(db_session, monkeypatch)
    await bench.open()
    return bench


async def _on_the_bell(bench) -> int:
    return await bench.db.scalar(select(func.count(MKNotification.id)))


async def test_the_night_silences_the_phone_and_the_bell_keeps_the_line(bench, make_user):
    alice = (await make_user("alice", role="user")).id
    await bench.give_phone(alice, "alice-phone", quiet_enabled=True)
    bench.now = NIGHT

    await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
    await bench.tell(alice, NOTIF_ACCESS_ENDING,
                     {"days_left": 7, "ends_at": (NIGHT + timedelta(days=7)).isoformat()})
    assert bench.got == []
    assert await _on_the_bell(bench) == 2

    await bench.tell(alice, NOTIF_NEW_DEVICE, {"device": "TestBrowser"})
    assert len(bench.got) == 1

    # The first one of the morning leaves at once: the night opened no window.
    bench.now = datetime(2026, 1, 16, 7, 0, tzinfo=UTC)
    await bench.tell(alice, NOTIF_CHAT_MENTION, {"from": "Carol"})
    assert bench.bodies[1:] == ["Carol a écrit votre pseudo."]
    await bench.time_goes_by()
    assert len(bench.got) == 2


async def test_the_night_is_read_on_the_clock_of_the_instance(bench, make_user):
    alice = (await make_user("alice", role="user")).id
    await bench.give_phone(alice, "alice-phone", quiet_enabled=True)
    await set_setting(bench.db, "system.timezone", "Europe/Paris")

    bench.now = datetime(2026, 1, 15, 22, 30, tzinfo=UTC)
    assert bench.now.astimezone(ZoneInfo("Europe/Paris")).hour == 23
    await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
    assert bench.got == []

    bench.now = datetime(2026, 1, 16, 6, 30, tzinfo=UTC)
    await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
    assert len(bench.got) == 1


@pytest.mark.parametrize("restarted", [False, True])
async def test_a_group_whose_window_ends_in_the_night_never_leaves(bench, make_user, restarted):
    alice = (await make_user("alice", role="user")).id
    await bench.give_phone(alice, "alice-phone", quiet_enabled=True)
    bench.now = datetime(2026, 1, 15, 22, 57, tzinfo=UTC)
    for _ in range(3):
        await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
    assert len(bench.got) == 1

    if restarted:
        bench.restart()
        bench.now = datetime(2026, 1, 15, 23, 4, tzinfo=UTC)
        await close_windows()
    else:
        await bench.time_goes_by()

    assert len(bench.got) == 1
    assert await _on_the_bell(bench) == 3


@pytest.mark.parametrize("closes, now", [((6, 59), (7, 1)), ((22, 59), (23, 1))])
async def test_a_group_a_restart_put_off_answers_for_both_its_hours(bench, make_user, closes, now):
    """Its window ended in the night, or it is the night by the time the server is back."""
    alice = (await make_user("alice", role="user")).id
    await bench.give_phone(alice, "alice-phone")
    bench.now = datetime(2026, 1, 15, *closes, tzinfo=UTC) - timedelta(minutes=5)
    for _ in range(3):
        await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
    bench.restart()
    bench.db.add(UserNotificationSettings(user_id=alice, quiet_enabled=True))
    await bench.db.commit()

    bench.now = datetime(2026, 1, 15, *now, tzinfo=UTC)
    assert await close_windows() == 1

    assert len(bench.got) == 1


async def test_a_choice_made_while_a_group_waits_counts(bench, make_user):
    alice = (await make_user("alice", role="user")).id
    await bench.give_phone(alice, "alice-phone", situations={})
    for _ in range(3):
        await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
    row = (await bench.db.scalars(select(UserNotificationSettings))).one()
    row.situations = {NOTIF_CHAT_MENTION: False}
    await bench.db.commit()

    await bench.time_goes_by()

    assert len(bench.got) == 1


async def test_with_the_summary_the_phone_only_gets_what_cannot_wait(bench, make_user):
    alice = (await make_user("alice", role="user")).id
    await bench.give_phone(alice, "alice-phone", summary_enabled=True)

    await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
    await bench.tell(alice, NOTIF_NEWS_PUBLISHED, {"title": "Test news", "count": 1})
    assert bench.got == []

    await bench.tell(alice, NOTIF_MAINTENANCE_STARTED)

    assert bench.bodies == ["Le portail est passé en maintenance."]
    assert await _on_the_bell(bench) == 3
