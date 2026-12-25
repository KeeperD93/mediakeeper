"""What the members are told of a poll: that it opens, that it still waits for them, and its result."""
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update

from core.datetimes import assume_utc
from models.portal.event import MKNotification
from models.portal.notification_settings import UserNotificationSettings
from models.portal.poll import Poll, PollAnswer
from models.portal.profile import UserProfile
from services.instance_time import INSTANCE_TIMEZONE_KEY
from services.portal.polls import _announce, _rules, announce_polls
from services.scheduler import TASK_DEFINITIONS
from services.settings import set_setting
from tests._polls_helpers import (
    POLLS,
    add_poll,
    answered,
    ended,
    poll_body,
    signed_in,
    stored_poll,
)
from tests._portal_profile_helpers import make_portal_user

pytestmark = pytest.mark.asyncio
ASKED = datetime(2026, 7, 6, 15, tzinfo=UTC)


@pytest.fixture
async def people(client, db_session) -> dict[str, int]:
    roles = {"alice": "viewer", "bob": "viewer", "momo": "moderator", "ada": "admin"}
    return {name: (await make_portal_user(db_session, username=name, role=role))[0].id for name, role in roles.items()}


@pytest.fixture
def clock(monkeypatch):
    """The hour it is, for the task and for whoever answers."""
    def set_to(moment: datetime) -> None:
        class _Then(datetime):
            @classmethod
            def now(cls, tz=None):
                return moment
        for module in (_announce, _rules):
            monkeypatch.setattr(module, "datetime", _Then)
    set_to(ASKED)
    return set_to


async def _asked(db_session, days: float = 30, **changes) -> int:
    return await add_poll(db_session, created_at=ASKED, ends_at=ASKED + timedelta(days=days), **changes)


async def _told(db_session, kind: str = "poll_opened") -> dict[int, list[dict]]:
    rows = await db_session.execute(
        select(MKNotification.user_id, MKNotification.payload).where(MKNotification.type == kind).order_by(MKNotification.id)
    )
    lines: dict[int, list[dict]] = {}
    for user_id, payload in rows:
        lines.setdefault(user_id, []).append(payload)
    return lines


@pytest.mark.parametrize(("audience", "hearing"), [
    ("everyone", {"alice", "bob", "momo"}), ("staff", {"momo"}), ("moderators", {"momo"}), ("admins", set()),
])
async def test_a_poll_that_opens_is_told_once_to_those_it_asks_but_its_author(db_session, people, clock, audience, hearing):
    poll_id = await _asked(db_session, audience=audience, author_id=people["ada"])
    assert [await announce_polls(db_session) for _ in range(2)] == [1, 0]
    line = {"poll_id": poll_id, "title": "Which movie?", "ends_at": (ASKED + timedelta(days=30)).isoformat()}
    assert await _told(db_session) == {people[name]: [line] for name in hearing}


async def test_nobody_hears_of_one_that_ended_before_anyone_looked_nor_does_a_closed_account(db_session, people, clock):
    await _asked(db_session, days=-1)
    await db_session.execute(update(UserProfile).where(UserProfile.user_id == people["bob"]).values(account_active=False))
    await db_session.commit()
    assert (await announce_polls(db_session), await _told(db_session)) == (0, {})
    await _asked(db_session)
    await announce_polls(db_session)
    assert people["bob"] not in await _told(db_session)


async def test_a_long_poll_is_recalled_once_a_day_to_those_who_have_not_answered(client, db_session, people, clock):
    poll_id = await _asked(db_session, author_id=people["ada"])
    await announce_polls(db_session)
    assert (await answered(client, "bob", poll_id, [0]))[0] == 200
    assert people["bob"] not in await _told(db_session)  # nothing left to do about it

    clock(ASKED + timedelta(hours=8))  # the evening it was announced
    assert await announce_polls(db_session) == 0
    clock(ASKED + timedelta(hours=16))  # 7 in the morning
    assert await announce_polls(db_session) == 0
    clock(ASKED + timedelta(hours=19))  # 10 o'clock
    assert [await announce_polls(db_session) for _ in range(2)] == [1, 0]
    line = {"poll_id": poll_id, "title": "Which movie?", "ends_at": (ASKED + timedelta(days=30)).isoformat()}
    assert await _told(db_session, "poll_reminder") == {people["alice"]: [line], people["momo"]: [line]}
    assert await _told(db_session) == {}  # in place of the first

    clock(ASKED + timedelta(days=4))  # the server was off for three days
    assert [await announce_polls(db_session) for _ in range(2)] == [1, 0]
    assert len((await _told(db_session, "poll_reminder"))[people["alice"]]) == 1
    assert (await answered(client, "alice", poll_id, [0]))[0] == 200
    assert set(await _told(db_session, "poll_reminder")) == {people["momo"]}


async def test_whoever_turned_the_reminders_off_keeps_the_line_that_announced_it(client, db_session, people, clock):
    db_session.add(UserNotificationSettings(user_id=people["bob"], situations={"poll_reminder": False}))
    poll_id = await _asked(db_session)
    await announce_polls(db_session)
    announced = (await _told(db_session))[people["bob"]]
    for days in (1, 2):
        clock(ASKED + timedelta(days=days))
        assert await announce_polls(db_session) == 1
        assert await _told(db_session) == {people["bob"]: announced}
        assert set(await _told(db_session, "poll_reminder")) == {people["alice"], people["momo"], people["ada"]}
    await answered(client, "bob", poll_id, [0])
    assert await _told(db_session) == {}


async def test_whoever_is_not_asked_any_more_is_not_recalled_and_keeps_no_line(db_session, people, clock):
    await _asked(db_session, audience="staff")
    await announce_polls(db_session)
    await db_session.execute(update(UserProfile).where(UserProfile.user_id == people["momo"]).values(role="viewer"))
    await db_session.commit()
    clock(ASKED + timedelta(days=1))
    await announce_polls(db_session)
    assert (await _told(db_session), set(await _told(db_session, "poll_reminder"))) == ({}, {people["ada"]})


async def test_a_short_poll_is_never_recalled(db_session, people, clock):
    await _asked(db_session, days=6.9)
    await announce_polls(db_session)
    clock(ASKED + timedelta(days=1))
    assert await announce_polls(db_session) == 0
    assert await _told(db_session, "poll_reminder") == {}


@pytest.mark.parametrize(("zone", "moment", "recalled"), [
    # The clocks went back in the night: 10 o'clock there is 9 in UTC, and was 8 the day before.
    ("Europe/Paris", datetime(2026, 10, 25, 8, 59, tzinfo=UTC), 0),
    ("Europe/Paris", datetime(2026, 10, 25, 9, tzinfo=UTC), 1),
    # Announced on the 25th at 2 in the morning over there: it is still that day.
    ("Pacific/Kiritimati", datetime(2026, 10, 25, 9, tzinfo=UTC), 0),
    ("Pacific/Kiritimati", datetime(2026, 10, 25, 20, tzinfo=UTC), 1),
])
async def test_the_day_and_the_hour_are_those_of_the_instance(db_session, people, clock, zone, moment, recalled):
    await set_setting(db_session, INSTANCE_TIMEZONE_KEY, zone)
    asked = datetime(2026, 10, 24, 12, tzinfo=UTC)
    await add_poll(db_session, created_at=asked, ends_at=asked + timedelta(days=30), announced_at=asked)
    clock(moment)
    assert await announce_polls(db_session) == recalled


@pytest.mark.parametrize("anonymous", [True, False])
async def test_a_result_is_told_once_to_all_those_it_asked(client, db_session, people, clock, anonymous):
    poll_id = await add_poll(db_session, anonymous=anonymous, author_id=people["ada"])
    await announce_polls(db_session)
    await answered(client, "alice", poll_id, [0], **({} if anonymous else {"key": None}))
    await ended(db_session, poll_id)
    clock(datetime.now(UTC))
    assert [await announce_polls(db_session) for _ in range(2)] == [1, 0]
    assert await _told(db_session) == {}
    assert await _told(db_session, "poll_result") == {
        user_id: [{"poll_id": poll_id, "title": "Which movie?"}] for user_id in people.values()
    }


@pytest.mark.parametrize("settings", [
    {"results_visible": False, "result_days": None}, {"result_days": None}, {"result_days": 1, "ends_in": timedelta(days=-2)}, {},
])
async def test_no_result_is_told_when_there_is_none_to_show(db_session, people, clock, settings):
    poll_id = await add_poll(db_session, **{"ends_in": timedelta(hours=-1)} | settings, anonymous=False, announced_at=ASKED)
    db_session.add(MKNotification(user_id=people["bob"], type="poll_opened", payload={"poll_id": poll_id, "title": "Which movie?"}))
    if settings:  # the last one: nobody answered
        db_session.add(PollAnswer(poll_id=poll_id, user_id=people["alice"], value={"picks": [0]}))
    await db_session.commit()
    clock(datetime.now(UTC))
    assert await announce_polls(db_session) == 0
    assert (await _told(db_session), await _told(db_session, "poll_result")) == ({}, {})


async def test_whoever_wants_no_results_gets_none_but_is_still_asked(client, db_session, people, clock):
    db_session.add(UserNotificationSettings(user_id=people["bob"], situations={"poll_opened": False, "poll_result": False}))
    poll_id = await add_poll(db_session)
    await announce_polls(db_session)
    assert people["bob"] in await _told(db_session)  # nobody can turn this one off
    await answered(client, "alice", poll_id, [0])
    await ended(db_session, poll_id)
    clock(datetime.now(UTC))
    await announce_polls(db_session)
    assert set(await _told(db_session, "poll_result")) == {people["alice"], people["momo"], people["ada"]}


async def test_the_lines_follow_what_the_administrator_does(client, db_session, people, clock):
    signed_in(client, "ada")
    polls = [await add_poll(db_session, question=question) for question in ("One?", "Two?", "Three?")]
    await announce_polls(db_session)
    content = {key: poll_body()[key] for key in ("description", "options", "free_text", "multiple")}
    corrected = await client.put(f"{POLLS}/{polls[0]}", json=content | {"question": "Corrected?", "revision": 1})
    assert corrected.status_code == 200
    assert (await client.post(f"{POLLS}/{polls[1]}/close")).status_code == 200
    assert (await client.delete(f"{POLLS}/{polls[2]}")).status_code == 200
    assert {tuple(line["title"] for line in lines) for lines in (await _told(db_session)).values()} == {("Corrected?",)}


async def test_one_deleted_once_over_takes_its_lines_along(client, db_session, people, clock):
    poll_id = await add_poll(db_session)
    await announce_polls(db_session)
    await ended(db_session, poll_id)
    assert (await signed_in(client, "ada").delete(f"{POLLS}/{poll_id}")).status_code == 200
    assert await _told(db_session) == {}


async def test_a_pass_that_breaks_leaves_the_poll_to_the_next_one(db_session, people, clock, monkeypatch):
    poll_id = await _asked(db_session)
    create_many = _announce.notifs.create_many

    async def refuses(*_args, **_kwargs):
        raise RuntimeError("simulated")

    monkeypatch.setattr(_announce.notifs, "create_many", refuses)
    with pytest.raises(RuntimeError):
        await announce_polls(db_session)
    await db_session.rollback()
    assert (await stored_poll(db_session, poll_id)).announced_at is None
    monkeypatch.setattr(_announce.notifs, "create_many", create_many)
    assert await announce_polls(db_session) == 1


async def test_the_task_of_the_announcements_comes_by_the_polls(db_session, people):
    poll_id = await add_poll(db_session)
    assert (await TASK_DEFINITIONS["portal_announcements"]["handler"](db_session))["polls"] == 1
    announced_at = await db_session.scalar(select(Poll.announced_at).where(Poll.id == poll_id))
    assert assume_utc(announced_at) <= datetime.now(UTC)
