"""What an answer pays, when, and how little its row in the XP history says."""
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update

from core.datetimes import assume_utc
from models.portal.poll import Poll, PollAnswer
from models.portal.profile import UserProfile
from models.portal.xp_boost import XpBoostEvent
from models.portal.xp_ledger import XpLedger
from services.instance_time import INSTANCE_TIMEZONE_KEY
from services.portal.admin_users_feed import list_user_xp_ledger
from services.portal.polls import _answer, _settle, settle_polls
from services.portal.xp import ACTIVITY_XP_ACTIONS
from services.scheduler import TASK_DEFINITIONS
from services.settings import set_setting
from tests._polls_helpers import (
    NAMED,
    POLLS,
    add_poll,
    answered,
    bundle,
    ended,
    signed_in,
)
from tests._portal_profile_helpers import make_portal_user

pytestmark = pytest.mark.asyncio
# Somebody at least does not read who answered.
KEPT = [{"anonymous": True}, {"anonymous": False}, {"anonymous": False, "results_visible": False, "result_days": None}]


def _key(settings: dict) -> dict:
    return {} if settings["anonymous"] else {"key": None}


async def _ledger(db_session) -> list[XpLedger]:
    return list(await db_session.scalars(select(XpLedger).where(XpLedger.action == "poll_answered").order_by(XpLedger.id)))


async def _xp(db_session) -> dict[int, int]:
    return dict((await db_session.execute(select(UserProfile.user_id, UserProfile.xp))).tuples().all())


@pytest.mark.parametrize("settings", KEPT)
async def test_a_poll_that_keeps_the_names_pays_everybody_at_its_end(client, db_session, settings):
    names = ("alice", "bob", "carol")
    ids = {name: (await make_portal_user(db_session, username=name))[0].id for name in names}
    poll_id = await add_poll(db_session, **settings)
    for name in ("carol", "alice"):
        assert await answered(client, name, poll_id, [0], **_key(settings)) == (200, {"ok": True, "xp": 0})
    assert (await settle_polls(db_session), await _ledger(db_session)) == (0, [])  # still open

    assert (await ended(db_session, poll_id), await settle_polls(db_session)) == (2, 0)
    assert await _xp(db_session) == {ids["alice"]: 100, ids["bob"]: 0, ids["carol"]: 100}
    # In the order of the accounts: Carol answered first.
    assert [row.user_id for row in await _ledger(db_session)] == [ids["alice"], ids["carol"]]
    # Who answered is forgotten with an anonymous poll, the votes never are.
    voices = await bundle(db_session, poll_id) if settings["anonymous"] else await db_session.scalars(select(PollAnswer.value))
    assert list(voices) == [{"picks": [0]}] * 2
    assert len((await db_session.scalars(select(PollAnswer.id))).all()) == (0 if settings["anonymous"] else 2)


async def test_an_anonymous_poll_for_the_team_forgets_who_answered_and_pays_nothing(client, db_session):
    await make_portal_user(db_session, username="momo", role="moderator")
    poll_id = await add_poll(db_session, audience="staff")
    await answered(client, "momo", poll_id, [0])
    db_session.add(PollAnswer(poll_id=poll_id, proof="x" * 64, xp_due=False))  # the account is gone
    await db_session.commit()
    assert await ended(db_session, poll_id) == 0
    assert (await db_session.scalars(select(PollAnswer.id))).all() == []
    assert (await bundle(db_session, poll_id), await _ledger(db_session)) == ([{"picks": [0]}], [])


@pytest.mark.parametrize("anonymous", [True, False])
async def test_a_payment_cut_short_goes_on_where_it_stopped(client, db_session, monkeypatch, anonymous):
    poll_id, pay, paid = await add_poll(db_session, anonymous=anonymous), _settle.grant_poll_xp, []
    for name in ("alice", "bob", "carol"):
        await make_portal_user(db_session, username=name)
        await answered(client, name, poll_id, [0], **_key({"anonymous": anonymous}))

    async def cut_at_the_second(db, profile, at):
        if paid:
            raise RuntimeError("simulated")
        paid.append(await pay(db, profile, at))
        return paid[-1]

    monkeypatch.setattr(_settle, "grant_poll_xp", cut_at_the_second)
    with pytest.raises(RuntimeError):
        await ended(db_session, poll_id)
    await db_session.rollback()
    monkeypatch.setattr(_settle, "grant_poll_xp", pay)
    assert await settle_polls(db_session) == 2
    assert list((await _xp(db_session)).values()) == [100] * 3
    assert len(await _ledger(db_session)) == 3


@pytest.mark.parametrize("ends_in", [timedelta(days=1), timedelta(minutes=-1)])
async def test_a_deleted_poll_pays_first(client, db_session, ends_in):
    alice, _ = await make_portal_user(db_session, username="alice")
    await make_portal_user(db_session, username="ada", role="admin")
    poll_id = await add_poll(db_session, ends_in=ends_in)
    db_session.add(PollAnswer(poll_id=poll_id, user_id=alice.id, proof="x" * 64, xp_due=True))
    await db_session.commit()
    assert (await signed_in(client, "ada").delete(f"{POLLS}/{poll_id}")).status_code == 200
    assert (await _xp(db_session))[alice.id] == 100
    assert (await db_session.scalars(select(PollAnswer.id))).all() == []


async def test_the_task_that_pays_runs_everywhere_and_does_not_wait_for_the_scans(client, db_session):
    task = TASK_DEFINITIONS["poll_xp"]
    assert (task["default_on"], task["acts_outside"]) == (True, False)
    await make_portal_user(db_session, username="alice")
    poll_id = await add_poll(db_session)
    await answered(client, "alice", poll_id, [0])
    await ended(db_session)
    assert await task["handler"](db_session) == {"paid": 0}
    poll_over = await add_poll(db_session, question="Over?", ends_in=timedelta(minutes=-1))
    db_session.add(PollAnswer(poll_id=poll_over, user_id=1, proof="x" * 64, xp_due=True))
    await db_session.commit()
    assert await task["handler"](db_session) == {"paid": 1}


@pytest.mark.parametrize(("settings", "before", "after"), [
    (NAMED, {"xp": 100, "at_end": False}, None),
    ({}, {"xp": 100, "at_end": True}, {"xp": 100, "at_end": True}),
    ({"anonymous": False}, {"xp": 100, "at_end": True}, {"xp": 100, "at_end": True}),
    ({"audience": "staff"}, None, None),
])
async def test_the_members_are_told_what_an_answer_still_brings_and_when(client, db_session, settings, before, after):
    await make_portal_user(db_session, username="momo", role="moderator")
    await make_portal_user(db_session, username="lee", role="moderator", emby_user_id=None)  # earns nothing
    poll_id = await add_poll(db_session, **settings)

    async def told(name: str) -> dict | None:
        [poll] = (await signed_in(client, name).get(POLLS)).json()["items"]
        return poll["reward"]

    assert (await told("momo"), await told("lee")) == (before, None)
    await answered(client, "momo", poll_id, [0], **({"key": None} if "anonymous" in settings else {}))
    assert await told("momo") == after
    await ended(db_session, poll_id)
    assert await told("momo") is None


@pytest.mark.parametrize("settings", [NAMED, {}])
async def test_a_bonus_running_on_everything_when_it_is_due_counts(client, db_session, settings):
    alice, _ = await make_portal_user(db_session, username="alice")
    now = datetime.now(UTC)
    for action, multiplier in ((None, 2.0), ("watch_movie", 5.0)):
        db_session.add(XpBoostEvent(
            name="Test Event", multiplier=multiplier, enabled=True, action_filter=action,
            starts_at=now - timedelta(hours=1), ends_at=now + timedelta(hours=1),
        ))
    await db_session.commit()

    poll_id = await add_poll(db_session, **settings)
    said = await answered(client, "alice", poll_id, [0], **({"key": None} if settings else {}))
    assert said[1]["xp"] == (200 if settings else 0)
    await ended(db_session, poll_id)
    assert (await _xp(db_session))[alice.id] == 200
    assert "poll_answered" not in ACTIVITY_XP_ACTIONS  # the month is ranked by what the members watch


@pytest.mark.parametrize(("runs", "xp"), [((-3, -1), 200), ((-1, 1), 100)])
async def test_the_bonus_is_the_one_of_the_hour_the_poll_ended_however_late_it_pays(client, db_session, runs, xp):
    alice, _ = await make_portal_user(db_session, username="alice")
    now = datetime.now(UTC)
    starts_at, ends_at = (now + timedelta(hours=hours) for hours in runs)
    db_session.add(XpBoostEvent(name="Test Event", multiplier=2.0, enabled=True, starts_at=starts_at, ends_at=ends_at))
    poll_id = await add_poll(db_session, ends_in=timedelta(hours=-2))
    db_session.add(PollAnswer(poll_id=poll_id, user_id=alice.id, proof="x" * 64, xp_due=True))
    await db_session.commit()
    assert await settle_polls(db_session) == 1
    assert (await _xp(db_session))[alice.id] == xp


@pytest.mark.parametrize("settings", [NAMED, {}])
async def test_an_account_that_earns_nothing_answers_all_the_same(client, db_session, settings):
    await make_portal_user(db_session, username="alice", emby_user_id=None)
    poll_id = await add_poll(db_session, **settings)
    said = await answered(client, "alice", poll_id, [0], **({"key": None} if settings else {}))
    assert said == (200, {"ok": True, "xp": 0})
    assert (await ended(db_session, poll_id), await _ledger(db_session)) == (0, [])
    assert [row.xp_due for row in await db_session.scalars(select(PollAnswer))] == ([False] if settings else [])


@pytest.mark.parametrize("settings", [NAMED, {}])
@pytest.mark.parametrize(("zone", "moment", "day"), [
    ("Pacific/Kiritimati", datetime(2026, 7, 14, 12, 34, 56, 789, tzinfo=UTC), datetime(2026, 7, 14, 10, tzinfo=UTC)),
    ("America/New_York", datetime(2026, 7, 14, 2, 34, 56, tzinfo=UTC), datetime(2026, 7, 13, 4, tzinfo=UTC)),
])
async def test_the_history_keeps_the_day_and_nothing_of_the_poll(client, db_session, monkeypatch, zone, moment, day, settings):
    class _Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return moment

    monkeypatch.setattr(_answer, "datetime", _Frozen, raising=False)
    await set_setting(db_session, INSTANCE_TIMEZONE_KEY, zone)
    polls = [await add_poll(db_session, **settings), await add_poll(db_session, question="Another?", **settings)]
    for name in ("alice", "bob"):
        await make_portal_user(db_session, username=name)
        for poll_id in polls:
            assert (await answered(client, name, poll_id, [0], **({"key": None} if settings else {})))[0] == 200
    await db_session.execute(update(Poll).values(ends_at=moment))
    await db_session.commit()
    await settle_polls(db_session)  # long after

    rows = await _ledger(db_session)
    assert {assume_utc(row.created_at) for row in rows} == {day}
    assert len({row.reference for row in rows}) == 4
    assert all(len(row.reference) == 32 and int(row.reference, 16) for row in rows)


async def test_the_administrators_read_the_day_alone_on_the_clock_of_the_instance(db_session):
    await set_setting(db_session, INSTANCE_TIMEZONE_KEY, "Pacific/Kiritimati")
    alice, _ = await make_portal_user(db_session, username="alice")
    midnight_there = datetime(2026, 7, 13, 10, tzinfo=UTC)
    db_session.add_all([
        XpLedger(user_id=alice.id, action=action, reference=action, xp=100, created_at=midnight_there)
        for action in ("poll_answered", "watch_movie")
    ])
    await db_session.commit()
    dates = {item["action"]: item["created_at"] for item in (await list_user_xp_ledger(db_session, alice.id))["items"]}
    assert dates["poll_answered"] == "2026-07-14"
    assert dates["watch_movie"].startswith("2026-07-13T10:00:00")
