"""The one message a day: at the hour the member picked, on the clock of the instance,
once at most, and only when something happened since the last one."""
import asyncio
import json
from datetime import UTC, datetime, time, timedelta
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.notifications import (
    FAMILY_ORDER,
    NOTIF_CHAT_MENTION,
    NOTIF_MAINTENANCE_STARTED,
    NOTIF_NEWS_PUBLISHED,
    NOTIF_PORTAL_VERSION,
    NOTIF_REQUEST_AVAILABLE,
    NOTIF_TICKET_REPLIED,
)
from constants.push import MAX_PAYLOAD_BYTES
from constants.requests import REQUEST_APPROVED, REQUEST_AVAILABLE
from models.portal.event import MKNotification
from models.portal.news import News, NewsRead
from models.portal.notification_settings import UserNotificationSettings
from models.portal.profile import UserProfile
from models.portal.request import MediaRequest
from models.portal.ticket import Ticket, TicketReply
from services.portal import notification_summary, notification_timing
from services.portal import notifications as bell
from services.portal._summary_texts import (
    FAMILIES,
    LINES,
    TITLES,
    UNREAD_LINE,
    summary_text,
)
from services.portal.notification_summary import send_due_summaries
from services.scheduler import TASK_DEFINITIONS
from services.scheduler._handlers import _handler_notification_summary
from services.scheduler._scheduler import Scheduler
from services.settings import set_setting
from services.settings._kv import set_settings_map
from tests._postgres_database import needs_postgres
from tests._push_bench import PushBench

BY_BOB = {"from": "Bob"}
LOCALES = Path(__file__).resolve().parents[2] / "frontend/src/locales"


def _on(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 1, day, hour, minute, tzinfo=UTC)


@pytest.fixture
async def bench(db_session, monkeypatch) -> PushBench:
    bench = PushBench(db_session, monkeypatch)
    await bench.open()
    bench.now = _on(15, 8)
    return bench


@pytest.fixture
async def alice(bench, make_user) -> int:
    """She turned the summary on days ago."""
    user = await make_user("alice", role="user")
    await bench.give_phone(
        user.id, "alice-phone", summary_enabled=True, summary_from=_on(10, 0).date(),
        summary_settled_at=_on(14, 9),
    )
    return user.id


async def _pass(bench) -> int:
    """What one turn of the scheduled task sends."""
    before = len(bench.got)
    async with AsyncSession(bench.db.bind, expire_on_commit=False) as db:
        await send_due_summaries(db)
    return len(bench.got) - before


async def _pick(bench, user_id: int, **wanted) -> None:
    assert await notification_timing.save_timing(bench.db, user_id, wanted)


async def test_it_leaves_at_nine_and_says_what_happened(bench, alice):
    for _ in range(3):
        await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
    await bench.tell(alice, NOTIF_REQUEST_AVAILABLE)
    assert bench.got == []

    bench.now = _on(15, 8, 59)
    assert await _pass(bench) == 0
    bench.now = _on(15, 9)
    assert await _pass(bench) == 1

    [(_, message)] = bench.got
    assert message == {
        "title": "Quoi de neuf aujourd'hui ?",
        "body": "Non lues dans la cloche : vos demandes (1), le chat (3)",
        "url": "/portal?open=digest",
    }


async def test_it_repeats_what_the_digest_tells_of_the_day(bench, alice, make_user):
    admin = (await make_user("admin-a", role="admin")).id
    before, since = _on(13, 12), _on(14, 18)
    bench.db.add_all([
        *(MediaRequest(
            user_id=alice, tmdb_id=n, media_type="movie", title=f"Test Movie {n}",
            status=REQUEST_AVAILABLE, available_at=since, updated_at=since,
        ) for n in range(1, 8)),
        MediaRequest(
            user_id=alice, tmdb_id=20, media_type="movie", title="Test Movie 20",
            status=REQUEST_APPROVED, updated_at=since,
        ),
        MediaRequest(
            user_id=alice, tmdb_id=21, media_type="movie", title="Told before",
            status=REQUEST_APPROVED, updated_at=before,
        ),
        *(News(title=f"Test news {n}", content="Text") for n in range(1, 8)),
    ])
    ticket = Ticket(
        user_id=alice, tmdb_id=1, media_type="movie", media_title="Test Movie", issue_type="audio",
        description="Text", status="open",
    )
    bench.db.add(ticket)
    await bench.db.flush()
    bench.db.add_all(
        TicketReply(ticket_id=ticket.id, user_id=admin, content="Text", created_at=since) for _ in "ab"
    )
    first_news = await bench.db.scalar(select(News.id).order_by(News.id).limit(1))
    bench.db.add(NewsRead(news_id=first_news, user_id=alice))
    profile = await bench.db.scalar(select(UserProfile).where(UserProfile.user_id == alice))
    profile.access_end_date = _on(20, 12)
    await bench.db.commit()
    await bench.tell(alice, NOTIF_PORTAL_VERSION, {"version": "1.2.3"})

    bench.now = _on(15, 9)
    assert await _pass(bench) == 1

    # Seven, not the five the page has room for.
    assert bench.bodies[0].split("\n") == [
        "7 de vos demandes sont disponibles",
        "Une de vos demandes est acceptée",
        "Une réponse à un de vos problèmes",
        "6 actualités à lire",
        "Une nouvelle version du portail",
        "Votre accès se termine dans 5 jours",
        "Non lues dans la cloche : le serveur (1)",
    ]


async def test_nothing_new_sends_nothing_and_is_not_asked_again_that_day(bench, alice):
    old = await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
    line = await bench.db.get(MKNotification, old)
    line.created_at = _on(14, 8)
    await bench.db.commit()

    bench.now = _on(15, 9)
    assert await _pass(bench) == 0

    bench.now = _on(15, 11)
    await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
    assert await _pass(bench) == 0
    bench.now = _on(16, 9)
    assert await _pass(bench) == 1
    # What waits unread is the whole of it, as the bell shows it.
    assert bench.bodies == ["Non lues dans la cloche : le chat (2)"]


async def test_what_was_read_is_not_told_again(bench, alice):
    await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
    await bell.mark_all_read(bench.db, alice)
    await bench.db.commit()

    bench.now = _on(15, 9)
    assert await _pass(bench) == 0


async def test_what_the_phone_got_at_once_is_no_reason_for_a_summary(bench, alice):
    await bench.tell(alice, NOTIF_MAINTENANCE_STARTED)
    assert len(bench.got) == 1

    bench.now = _on(15, 9)
    assert await _pass(bench) == 0

    await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
    bench.now = _on(16, 9)
    assert await _pass(bench) == 1
    assert bench.bodies[1:] == ["Non lues dans la cloche : le chat (1), le serveur (1)"]


@pytest.mark.parametrize("hour", [9, 15, 22])
async def test_once_a_day_at_most_however_late_and_often_the_task_runs(bench, alice, hour):
    await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)

    sent = 0
    for minute in (0, 1, 30):
        bench.now = _on(15, hour, minute)
        await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
        sent += await _pass(bench)
    assert sent == 1

    # The next day has its own, at its own hour: the lateness is not carried over.
    bench.now = _on(16, 8, 59)
    assert await _pass(bench) == 0
    bench.now = _on(16, 9)
    assert await _pass(bench) == 1


async def test_the_hour_and_the_day_are_those_of_the_instance(bench, alice):
    """Tokyo is nine hours ahead: eight there on the 15th is still the 14th here."""
    await set_setting(bench.db, "system.timezone", "Asia/Tokyo")
    bench.now = _on(14, 22, 59)
    await _pick(bench, alice, summary_at=time(8))
    await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
    assert await _pass(bench) == 0

    bench.now = _on(14, 23)
    assert await _pass(bench) == 1
    bench.now = _on(15, 1)
    await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
    assert await _pass(bench) == 0


async def test_a_day_that_skips_the_hour_picked_still_has_its_summary(bench, alice):
    """The clocks of Paris went from 02:00 to 03:00 on 29 March 2026."""
    await set_setting(bench.db, "system.timezone", "Europe/Paris")
    bench.now = datetime(2026, 3, 28, 12, tzinfo=UTC)
    await _pick(bench, alice, summary_at=time(2, 30))
    await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)

    bench.now = datetime(2026, 3, 29, 0, 59, tzinfo=UTC)
    assert await _pass(bench) == 0
    bench.now = datetime(2026, 3, 29, 1, 0, tzinfo=UTC)
    assert await _pass(bench) == 1


async def test_a_day_that_has_the_hour_twice_has_one_summary(bench, alice):
    """The clocks of Paris go from 03:00 back to 02:00 on 25 October 2026."""
    await set_setting(bench.db, "system.timezone", "Europe/Paris")
    bench.now = datetime(2026, 10, 24, 12, tzinfo=UTC)
    await _pick(bench, alice, summary_at=time(2, 30))

    sent = 0
    for minutes in range(0, 180, 10):
        bench.now = datetime(2026, 10, 25, tzinfo=UTC) + timedelta(minutes=minutes)
        await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
        sent += await _pass(bench)
    assert sent == 1


async def test_turned_off_it_leaves_the_phone_told_as_things_happen(bench, alice):
    await _pick(bench, alice, summary_enabled=False)
    await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
    assert len(bench.got) == 1

    bench.now = _on(15, 9)
    assert await _pass(bench) == 0


async def test_turned_on_after_its_hour_it_starts_the_next_day(bench, make_user):
    bob = (await make_user("bob", role="user")).id
    await bench.give_phone(bob, "bob-phone")
    bench.now = _on(15, 15)
    await _pick(bench, bob, summary_enabled=True)
    await bench.tell(bob, NOTIF_CHAT_MENTION, BY_BOB)
    assert await _pass(bench) == 0

    bench.now = _on(16, 9)
    assert await _pass(bench) == 1


async def test_turned_on_before_its_hour_it_starts_the_same_day(bench, make_user):
    bob = (await make_user("bob", role="user")).id
    await bench.give_phone(bob, "bob-phone")
    await _pick(bench, bob, summary_enabled=True)
    await bench.tell(bob, NOTIF_CHAT_MENTION, BY_BOB)

    bench.now = _on(15, 9)
    assert await _pass(bench) == 1


async def test_an_hour_moved_to_the_next_minute_is_kept_the_same_day_but_never_twice(
    bench, make_user,
):
    bob = (await make_user("bob", role="user")).id
    await bench.give_phone(bob, "bob-phone")
    bench.now = _on(15, 15)
    await _pick(bench, bob, summary_enabled=True)
    await bench.tell(bob, NOTIF_CHAT_MENTION, BY_BOB)
    await _pick(bench, bob, summary_at=time(15, 2))
    assert await _pass(bench) == 0

    bench.now = _on(15, 15, 2)
    assert await _pass(bench) == 1

    await _pick(bench, bob, summary_at=time(15, 10))
    await bench.tell(bob, NOTIF_CHAT_MENTION, BY_BOB)
    bench.now = _on(15, 15, 11)
    assert await _pass(bench) == 0


async def test_an_hour_in_the_quiet_hours_waits_for_their_end(bench, alice):
    await _pick(bench, alice, quiet_enabled=True, summary_at=time(23, 30))
    bench.now = _on(15, 23, 31)
    await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
    assert await _pass(bench) == 0

    for day in (16, 17):
        bench.now = _on(day, 6, 59)
        await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
        assert await _pass(bench) == 0
        bench.now = _on(day, 7)
        assert await _pass(bench) == 1


async def test_a_late_one_never_breaks_the_night(bench, alice):
    await _pick(bench, alice, quiet_enabled=True)
    await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)

    for late in (_on(15, 23, 5), _on(16, 1)):
        bench.now = late
        assert await _pass(bench) == 0
    bench.now = _on(16, 9)
    assert await _pass(bench) == 1


async def test_what_a_member_turned_off_does_not_come_back_through_it(bench, alice):
    since = _on(14, 18)
    bench.db.add_all(
        MediaRequest(
            user_id=alice, tmdb_id=n, media_type="movie", title="Test Movie", status=status,
            available_at=since, updated_at=since,
        ) for n, status in enumerate((REQUEST_AVAILABLE, REQUEST_APPROVED))
    )
    row = await bench.db.scalar(select(UserNotificationSettings))
    row.situations = {NOTIF_REQUEST_AVAILABLE: False, NOTIF_TICKET_REPLIED: False}
    await bench.db.commit()
    await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)

    bench.now = _on(15, 9)
    await _pass(bench)

    assert bench.bodies[0].split("\n") == [
        "Une de vos demandes est acceptée", "Non lues dans la cloche : le chat (1)",
    ]


async def test_turned_back_on_after_months_it_does_not_tell_them(bench, alice):
    row = await bench.db.scalar(select(UserNotificationSettings))
    row.summary_settled_at = _on(1, 9) - timedelta(days=90)
    bench.db.add(MediaRequest(
        user_id=alice, tmdb_id=1, media_type="movie", title="Test Movie", status=REQUEST_AVAILABLE,
        available_at=_on(12, 9), updated_at=_on(12, 9),
    ))
    await bench.db.commit()
    await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)

    bench.now = _on(15, 9)
    await _pass(bench)

    assert bench.bodies == ["Non lues dans la cloche : le chat (1)"]


async def test_an_instance_switched_off_keeps_it_for_when_it_is_back(bench, alice):
    await bench.tell(alice, NOTIF_NEWS_PUBLISHED, {"title": "Test news", "count": 1})
    await set_settings_map(bench.db, {"portal.push.enabled": "false"})
    await bench.db.commit()
    bench.now = _on(15, 9)
    assert await _pass(bench) == 0

    await set_settings_map(bench.db, {"portal.push.enabled": "true"})
    await bench.db.commit()
    bench.now = _on(15, 10)
    assert await _pass(bench) == 1


async def test_one_members_trouble_costs_the_others_nothing(bench, alice, make_user, monkeypatch):
    bob = (await make_user("bob", role="user")).id
    await bench.give_phone(bob, "bob-phone")
    await _pick(bench, bob, summary_enabled=True)
    for member in (alice, bob):
        await bench.tell(member, NOTIF_CHAT_MENTION, BY_BOB)
    real = notification_summary.headlines

    async def trouble(db, profile, **how):
        if profile.user_id == alice:
            raise RuntimeError("synthetic failure")
        return await real(db, profile, **how)

    monkeypatch.setattr(notification_summary, "headlines", trouble)
    bench.now = _on(15, 9)

    assert await _pass(bench) == 1
    assert bench.got[0][0].endswith("bob-phone")


@needs_postgres
async def test_two_passes_at_once_take_it_once(bench, alice):
    async def take(_):
        async with AsyncSession(bench.db.bind, expire_on_commit=False) as db:
            return await notification_timing.settle_summary(db, alice, _on(15, 9), UTC)

    async with asyncio.timeout(30):
        taken = await asyncio.gather(*map(take, range(4)))

    assert sorted(since is not None for since in taken) == [False, False, False, True]


async def test_the_task_sends_both_the_summaries_and_what_a_restart_left(bench, alice, make_user):
    bob = (await make_user("bob", role="user")).id
    await bench.give_phone(bob, "bob-phone")
    bench.now = _on(15, 8, 54)
    for _ in range(3):
        await bench.tell(bob, NOTIF_CHAT_MENTION, BY_BOB)
    await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
    bench.restart()
    bench.now = _on(15, 9)

    async with AsyncSession(bench.db.bind, expire_on_commit=False) as db:
        assert await _handler_notification_summary(db) == {"groups": 1, "summaries": 1}

    assert [name.rsplit("/", 1)[1] for name, _ in bench.got] == ["bob-phone", "bob-phone", "alice-phone"]


def test_the_task_runs_every_minute_and_waits_behind_no_scan():
    task = TASK_DEFINITIONS["notification_summary"]
    assert (task["default_sec"], task["default_on"], task["acts_outside"]) == (60, True, True)
    assert "notification_summary" in Scheduler._LIGHTWEIGHT_TASKS


@pytest.mark.parametrize("language", ["fr", "en"])
def test_the_families_go_by_their_names_in_the_settings(language):
    locale = json.loads((LOCALES / f"{language}.json").read_text(encoding="utf-8"))
    names = locale["portal"]["notificationChoices"]["families"]

    assert list(FAMILIES[language]) == list(FAMILY_ORDER)
    assert FAMILIES[language] == {key: name[0].lower() + name[1:] for key, name in names.items()}
    assert TITLES[language] == locale["portal"]["dailyDigest"]["title"]


def test_every_line_is_written_in_both_languages_for_one_and_for_several():
    for wordings in [TITLES, UNREAD_LINE, FAMILIES, *LINES.values()]:
        assert set(wordings) == {"fr", "en"}
    for line, wordings in LINES.items():
        assert wordings["fr"] != wordings["en"], line
        for one, several in wordings.values():
            assert "{n}" not in one
            assert ("{n}" in several) == (one != several)


@pytest.mark.parametrize("language", ["fr", "en", "de"])
def test_the_longest_summary_fits_in_a_message(language):
    title, body = summary_text(
        language, dict.fromkeys(LINES, 99999), dict.fromkeys(FAMILY_ORDER, 99999),
    )

    assert len(body.split("\n")) == len(LINES) + 1
    assert len(json.dumps({"title": title, "body": body}, ensure_ascii=False).encode()) < MAX_PAYLOAD_BYTES / 2
