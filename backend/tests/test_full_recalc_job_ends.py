"""How a recalculation behind the screen ends: cut by a restart, unanswered, and with the checks that were skipped."""
import asyncio
import json
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from constants.full_recalc import (
    APPLY_UNCERTAIN,
    NO_SIMULATION,
    RECALC_RUNNING_KEY,
    Work,
)
from models.playback_stats import PlaybackSession
from models.portal.achievement import UserAchievement
from services.backup.restore import SETTINGS_KEPT_ON_RESTORE
from services.portal.full_recalc import FullRecalcRefused, _apply, _job
from services.settings import set_setting
from tests._full_recalc_apply_helpers import (
    a_past_to_put_right,
    closed_portal,
    everything,
)
from tests._full_recalc_job_helpers import (  # noqa: F401 -- a fixture among them
    ROUTE,
    Held,
    ask,
    backups,
    confirmed,
    restarted,
    signed_in,
    simulated,
)


@pytest.fixture
async def players(db_session, client, backups) -> dict[str, int]:  # noqa: F811
    ids = await a_past_to_put_right(db_session)
    await signed_in(client, db_session)
    return ids


async def _started_then_cut(client, monkeypatch, simulation: dict) -> None:
    held = Held(monkeypatch, _apply, "create_backup")
    await ask(client, "apply", {"as_of": simulation["as_of"], "plan": simulation["plan"]})
    await asyncio.wait_for(held.reached.wait(), 10)
    task = next(one for one in asyncio.all_tasks() if one.get_name() == "portal.full_recalc.apply")
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


async def test_one_cut_by_a_restart_is_told_and_does_not_run_for_ever(client, db_session, players, monkeypatch):
    before, simulation = await everything(db_session), await simulated(client)
    await _started_then_cut(client, monkeypatch, simulation)
    assert _job._job.is_cut
    with pytest.raises(_job._Cut):  # the thread that plans stops there
        _job._job.told("planning", 1, 2)
    restarted(monkeypatch)

    status = (await client.get(ROUTE)).json()

    assert (status["job"]["work"], status["job"]["state"], status["job"]["is_written"]) == ("apply", "interrupted", False)
    assert status["job"]["as_of"] == simulation["as_of"] and status["undoable"] is None and not status["has_simulation"]
    after = await everything(db_session)
    assert {**after, "settings": None} == {**before, "settings": None}


@pytest.mark.parametrize(("work", "is_the_one_applied", "is_written"), [
    ("apply", True, True), ("apply", False, False), ("undo", True, False), ("simulate", True, False),
])
async def test_whether_the_one_cut_was_written(client, db_session, players, monkeypatch, work, is_the_one_applied, is_written):
    """The program can stop just after the commit; and another one may have been applied before."""
    applied = (await confirmed(client, await simulated(client)))["job"]
    as_of = applied["as_of"] if is_the_one_applied else datetime.now(UTC).isoformat()
    await set_setting(db_session, RECALC_RUNNING_KEY, json.dumps({"work": work, "as_of": as_of, "started_at": applied["started_at"]}))
    restarted(monkeypatch)
    assert (await client.get(ROUTE)).json()["job"]["is_written"] is is_written


async def test_a_commit_that_did_not_answer_is_looked_up(client, players, monkeypatch):
    simulation, real = await simulated(client), _apply.all_or_nothing

    async def written_and_lost(*args, **kwargs):
        await real(*args, **kwargs)
        raise FullRecalcRefused(APPLY_UNCERTAIN)

    monkeypatch.setattr(_apply, "all_or_nothing", written_and_lost)
    job = (await confirmed(client, simulation))["job"]
    assert (job["state"], job["error"], job["is_written"]) == ("failed", APPLY_UNCERTAIN, True)


async def test_a_new_server_has_nothing_to_tell(client, players):
    assert (await client.get(ROUTE)).json()["job"] is None
    missing = await client.get(f"{ROUTE}/simulation")
    assert (missing.status_code, missing.json()["detail"]) == (404, NO_SIMULATION)
    assert RECALC_RUNNING_KEY in SETTINGS_KEPT_ON_RESTORE  # the backup made on the way holds it


@pytest.mark.parametrize("outcome", ["applied", "refused"])
async def test_whoever_finished_a_play_meanwhile_is_checked_after(client, db_session, players, monkeypatch, outcome):
    """Their check was skipped. It ended before that for the media server, that counts what was really played."""
    simulation, real, bob = await simulated(client), _apply.create_backup, players["bob"]
    now = datetime.now(UTC)

    async def meanwhile(db, label=""):
        db.add(PlaybackSession(
            session_key="bob-now", user_id="emby-bob", user_name="bob", item_id="film-now", item_name="Test Movie", item_type="Movie",
            started_at=now - timedelta(hours=2), last_seen_at=now, ended_at=now - timedelta(minutes=20), completed_at=now - timedelta(minutes=20), is_active=False,
        ))
        await db.commit()
        if outcome == "refused":
            await closed_portal(db, False)
        return await real(db, label=label)

    monkeypatch.setattr(_apply, "create_backup", meanwhile)
    checked, check = [], _job.safe_check_all_achievements

    async def safe_check(db, user_id, source, **options):
        checked.append((user_id, source))
        return await check(db, user_id, source, **options)

    monkeypatch.setattr(_job, "safe_check_all_achievements", safe_check)
    status = await confirmed(client, simulation)

    assert status["job"]["state"] == ("done" if outcome == "applied" else "failed")
    assert checked == [(bob, "after_recalculation")]
    assert await db_session.scalar(select(UserAchievement.unlocked).where(UserAchievement.user_id == bob, UserAchievement.achievement_id == "secret_first_play"))


@pytest.mark.parametrize(("work", "minutes_ago", "is_checked"), [
    ("apply", 80, True), ("apply", 82, False), ("undo", 30, True), ("undo", 32, False),
])
async def test_from_when_a_play_is_looked_for(db_session, players, monkeypatch, work, minutes_ago, is_checked):
    """Simulated fifty minutes ago: the plan knows nothing since. What is undone may be of last month."""
    now = datetime.now(UTC)
    ended = now - timedelta(minutes=minutes_ago)
    db_session.add(PlaybackSession(
        session_key="bob-then", user_id="emby-bob", user_name="bob", item_id="film-then", item_name="Test Movie", item_type="Movie",
        started_at=ended - timedelta(hours=1), last_seen_at=ended, ended_at=ended, is_active=False,
    ))
    await db_session.commit()
    checked = []

    async def safe_check(db, user_id, source):
        checked.append(user_id)

    monkeypatch.setattr(_job, "safe_check_all_achievements", safe_check)
    await _job._check_whoever_watched(_job._Job(Work(work), as_of=now - timedelta(minutes=50), started_at=now))
    assert checked == ([players["bob"]] if is_checked else [])


async def test_a_simulation_checks_nobody(client, db_session, players, monkeypatch):
    async def never(*_):
        pytest.fail("somebody was checked")

    monkeypatch.setattr(_job, "_check_whoever_watched", never)
    assert await simulated(client)

