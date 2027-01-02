"""What the one message a day says: only what happened since the last one, in numbers, in
the language of its reader, and less what they turned off."""
import json
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.notifications import (
    FAMILY_ORDER,
    NOTIF_CHAT_MENTION,
    NOTIF_EVENT_MODIFIED,
    NOTIF_LEVEL_UP,
    NOTIF_MAINTENANCE_STARTED,
    NOTIF_NEWS_PUBLISHED,
    NOTIF_POLL_OPENED,
    NOTIF_POLL_REMINDER,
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
from services.portal import news, notification_summary, push
from services.portal import notifications as bell
from services.portal._summary_texts import (
    FAMILIES,
    LINES,
    TITLES,
    UNREAD_LINE,
    summary_text,
)
from services.scheduler import TASK_DEFINITIONS
from services.scheduler._handlers import _handler_notification_summary
from services.scheduler._scheduler import Scheduler
from tests._push_bench import PushBench, january, summary_reader

BY_BOB = {"from": "Bob"}
LOCALES = Path(__file__).resolve().parents[2] / "frontend/src/locales"


@pytest.fixture
async def bench(db_session, monkeypatch) -> PushBench:
    return await PushBench(db_session, monkeypatch).open()


@pytest.fixture
async def alice(bench, make_user) -> int:
    return await summary_reader(bench, make_user)


async def test_it_leaves_at_nine_and_says_what_happened(bench, alice):
    for _ in range(3):
        await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
    await bench.tell(alice, NOTIF_REQUEST_AVAILABLE)
    assert bench.got == []

    bench.now = january(15, 8, 59)
    assert await bench.summaries() == 0
    bench.now = january(15, 9)
    assert await bench.summaries() == 1

    [(_, message)] = bench.got
    assert message == {
        "title": "Quoi de neuf aujourd'hui ?",
        "body": "Non lues dans la cloche : vos demandes (1), le chat (3)",
        "url": "/portal?open=digest",
    }


async def test_it_repeats_what_the_digest_tells_of_the_day(bench, alice, make_user):
    admin = (await make_user("admin-a", role="admin")).id
    before, since = january(13, 12), january(14, 18)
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
    profile.access_end_date = january(20, 12)
    await bench.db.commit()
    await bench.tell(alice, NOTIF_PORTAL_VERSION, {"version": "1.2.3"})
    asked = [await bench.tell(alice, NOTIF_POLL_OPENED, {"poll_id": n, "title": "Which movie?"}) for n in (1, 2)]
    await bell.mark_read(bench.db, alice, asked[0])  # read, and still to answer
    await bench.db.commit()

    bench.now = january(15, 9)
    assert await bench.summaries() == 1

    # Seven, not the five the page has room for.
    assert bench.bodies[0].split("\n") == [
        "7 de vos demandes sont disponibles",
        "Une de vos demandes est acceptée",
        "Une réponse à un de vos problèmes",
        "6 actualités à lire",
        "2 sondages attendent votre réponse",
        "Une nouvelle version du portail",
        "Votre accès se termine dans 5 jours",
        "Non lues dans la cloche : le serveur (2)",
    ]


async def test_nothing_new_sends_nothing_and_is_not_asked_again_that_day(bench, alice):
    old = await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
    line = await bench.db.get(MKNotification, old)
    line.created_at = january(14, 8)
    await bench.db.commit()

    bench.now = january(15, 9)
    assert await bench.summaries() == 0

    bench.now = january(15, 11)
    await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
    assert await bench.summaries() == 0
    bench.now = january(16, 9)
    assert await bench.summaries() == 1
    # What waits unread is the whole of it, as the bell shows it.
    assert bench.bodies == ["Non lues dans la cloche : le chat (2)"]


async def test_a_kind_the_settings_do_not_list_makes_no_summary_and_no_empty_one(bench, alice):
    await bench.tell(alice, NOTIF_EVENT_MODIFIED, {"event_id": 3, "title": "Test Movie night"})
    bench.now = january(15, 9)
    assert await bench.summaries() == 0

    await bench.tell(alice, NOTIF_EVENT_MODIFIED, {"event_id": 3, "title": "Test Movie night"})
    await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
    bench.now = january(16, 9)
    assert await bench.summaries() == 1
    assert bench.bodies == ["Non lues dans la cloche : le chat (1)"]


async def test_what_was_read_is_not_told_again(bench, alice):
    await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
    await bell.mark_all_read(bench.db, alice)
    await bench.db.commit()

    bench.now = january(15, 9)
    assert await bench.summaries() == 0


async def test_what_the_phone_got_at_once_is_no_reason_for_a_summary(bench, alice):
    await bench.tell(alice, NOTIF_MAINTENANCE_STARTED)
    assert len(bench.got) == 1

    bench.now = january(15, 9)
    assert await bench.summaries() == 0

    await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
    bench.now = january(16, 9)
    assert await bench.summaries() == 1
    assert bench.bodies[1:] == ["Non lues dans la cloche : le chat (1), le serveur (1)"]


async def test_what_a_member_turned_off_does_not_come_back_through_it(bench, alice):
    since = january(14, 18)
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

    bench.now = january(15, 9)
    await bench.summaries()

    assert bench.bodies[0].split("\n") == [
        "Une de vos demandes est acceptée", "Non lues dans la cloche : le chat (1)",
    ]


@pytest.mark.parametrize(("reminders", "second_day"), [
    (True, ["2 sondages attendent votre réponse"]), (False, ["Un sondage attend votre réponse"]),
])
async def test_a_poll_is_told_again_each_day_only_to_whoever_wants_the_reminders(bench, alice, reminders, second_day):
    row = await bench.db.scalar(select(UserNotificationSettings))
    row.situations = {} if reminders else {NOTIF_POLL_REMINDER: False}
    await bench.db.commit()
    first = await bench.tell(alice, NOTIF_POLL_OPENED, {"poll_id": 1, "title": "Which movie?"})
    await bell.mark_read(bench.db, alice, first)
    await bench.db.commit()
    await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
    bench.now = january(15, 9)
    await bench.summaries()

    bench.now = january(15, 11)
    await bench.tell(alice, NOTIF_POLL_OPENED, {"poll_id": 2, "title": "Which show?"})
    bench.now = january(16, 9)
    await bench.summaries()
    assert [line for line in bench.bodies[0].split("\n") if "sondage" in line] == ["Un sondage attend votre réponse"]
    assert [line for line in bench.bodies[1].split("\n") if "sondage" in line] == second_day


async def test_nor_do_the_lines_written_before_it_was_turned_off(bench, alice):
    await bench.tell(alice, NOTIF_LEVEL_UP, {"level": 3})
    await bench.tell(alice, NOTIF_PORTAL_VERSION, {"version": "1.2.3"})
    row = await bench.db.scalar(select(UserNotificationSettings))
    row.situations = {NOTIF_LEVEL_UP: False, NOTIF_PORTAL_VERSION: False, NOTIF_NEWS_PUBLISHED: False}
    await bench.db.commit()
    bench.now = january(15, 9)
    assert await bench.summaries() == 0

    # Nobody can turn the news off, whatever their row holds.
    await bench.tell(alice, NOTIF_NEWS_PUBLISHED, {"title": "Test news", "count": 1})
    bench.now = january(16, 9)
    assert await bench.summaries() == 1
    assert bench.bodies == ["Non lues dans la cloche : le serveur (1)"]


async def test_turned_back_on_after_months_it_does_not_tell_them(bench, alice):
    row = await bench.db.scalar(select(UserNotificationSettings))
    row.summary_settled_at = january(1, 9) - timedelta(days=90)
    bench.db.add(MediaRequest(
        user_id=alice, tmdb_id=1, media_type="movie", title="Test Movie", status=REQUEST_AVAILABLE,
        available_at=january(12, 9), updated_at=january(12, 9),
    ))
    await bench.db.commit()
    await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)

    bench.now = january(15, 9)
    await bench.summaries()

    assert bench.bodies == ["Non lues dans la cloche : le chat (1)"]


async def test_the_news_are_counted_without_preparing_their_texts(bench, alice, monkeypatch):
    """It counts every one on show, for each member: their filtered texts would be for nobody."""
    bench.db.add_all(News(title=f"Test news {n}", content="<p>Text</p>") for n in range(6))
    bench.db.add(News(title="Over", content="<p>Text</p>", end_at=january(14, 9) - timedelta(days=9000)))
    await bench.db.commit()
    await bench.tell(alice, NOTIF_NEWS_PUBLISHED, {"title": "Test news", "count": 6})
    monkeypatch.setattr(news, "content_html", lambda _: pytest.fail("a text was prepared"))

    bench.now = january(15, 9)
    await bench.summaries()

    assert bench.bodies[0].split("\n")[0] == "6 actualités à lire"


async def test_one_members_trouble_costs_the_others_nothing(bench, alice, make_user, monkeypatch):
    bob = (await make_user("bob", role="user")).id
    await bench.give_phone(bob, "bob-phone")
    await bench.pick(bob, summary_enabled=True)
    for member in (alice, bob):
        await bench.tell(member, NOTIF_CHAT_MENTION, BY_BOB)
    real = notification_summary.headlines
    tries = []

    async def trouble(db, profile, **how):
        tries.append(profile.user_id)
        if profile.user_id == alice:
            raise RuntimeError("synthetic failure")
        return await real(db, profile, **how)

    monkeypatch.setattr(notification_summary, "headlines", trouble)
    bench.now = january(15, 9)

    assert await bench.summaries() == 1
    assert bench.got[0][0].endswith("bob-phone")
    # Nor is it asked again every minute of the day.
    assert await bench.summaries() == 0
    assert sorted(tries) == [alice, bob]


async def test_the_task_sends_both_the_summaries_and_what_a_restart_left(bench, alice, make_user):
    bob = (await make_user("bob", role="user")).id
    await bench.give_phone(bob, "bob-phone")
    bench.now = january(15, 8, 54)
    for _ in range(3):
        await bench.tell(bob, NOTIF_CHAT_MENTION, BY_BOB)
    await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
    bench.restart()
    bench.now = january(15, 9)

    async with AsyncSession(bench.db.bind, expire_on_commit=False) as db:
        assert await _handler_notification_summary(db) == {"groups": 1, "summaries": 1}

    assert [name.rsplit("/", 1)[1] for name, _ in bench.got] == ["bob-phone", "alice-phone", "bob-phone"]


async def test_trouble_with_the_groups_fails_the_task_but_keeps_no_summary(bench, alice, monkeypatch):
    async def trouble():
        raise RuntimeError("synthetic failure")

    monkeypatch.setattr(push, "close_windows", trouble)
    await bench.tell(alice, NOTIF_CHAT_MENTION, BY_BOB)
    bench.now = january(15, 9)

    async with AsyncSession(bench.db.bind, expire_on_commit=False) as db:
        with pytest.raises(RuntimeError):
            await _handler_notification_summary(db)

    assert bench.bodies == ["Non lues dans la cloche : le chat (1)"]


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
