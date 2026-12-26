"""When a recalculation is not applied: what it asks for is missing, the plan is another one, or it is cut on the way.
Whatever the moment, nothing of it is written, or all of it."""
import asyncio
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy.exc import OperationalError

from constants.full_recalc import (
    APPLY_FAILED,
    APPLY_UNCERTAIN,
    BACKUP_INCOMPLETE,
    MONTH_TURNED,
    PLAN_CHANGED,
    PORTAL_OPEN,
    RECALCULATION_WAITED,
    SIMULATION_STALE,
    ZONE_NOT_CHOSEN,
)
from core.errors import CodedError
from services.backup.create import BackupResult
from services.instance_time import INSTANCE_TIMEZONE_KEY
from services.portal import daily_digest_cache as digest_cache
from services.portal.admin_users_constants import (
    ACTION_DEBUG_FULL_RECALC,
    ACTION_DEBUG_FULL_RECALC_PLAYER,
)
from services.portal.full_recalc import _apply, _write, plan_all
from services.portal.recalc_lock import outside_recalculation
from services.settings import set_setting
from tests._full_recalc_apply_helpers import (
    ARCHIVE,
    a_past_to_put_right,
    apply,
    closed_portal,
    everything,
    is_awaited,
    journal,
    planned_here,
    with_backups,
)
from tests._full_recalc_helpers import DAY, WON, hold


@pytest.fixture
def backups(monkeypatch, db_session):
    planned_here(monkeypatch, db_session)
    return with_backups(monkeypatch)


@pytest.fixture
async def players(db_session) -> dict[str, int]:
    return await a_past_to_put_right(db_session)


async def _refused(db, **options) -> str:
    with pytest.raises(CodedError) as refused:
        await apply(db, **options)
    return refused.value.code


@pytest.mark.parametrize(("missing", "code"), [
    ("the portal is open", PORTAL_OPEN), ("no zone", ZONE_NOT_CHOSEN), ("another month", MONTH_TURNED), ("another plan", PLAN_CHANGED),
    ("a simulation of today", SIMULATION_STALE),
])
async def test_what_it_asks_for(db_session, players, backups, monkeypatch, missing, code):
    options = {}
    if missing == "the portal is open":
        await closed_portal(db_session, False)
    elif missing == "no zone":
        await set_setting(db_session, INSTANCE_TIMEZONE_KEY, "")
    elif missing == "another month":
        monkeypatch.setattr(_apply, "refuse_if_stale", lambda as_of: None)
        options["as_of"] = datetime.now(UTC) - 32 * DAY
    elif missing == "a simulation of today":
        options["as_of"] = datetime.now(UTC) - 32 * DAY
    else:
        options["plan"] = "0123456789abcdef"
    before = await everything(db_session)

    assert await _refused(db_session, **options) == code

    assert await everything(db_session) == before and backups[0] == []
    assert await journal(db_session, ACTION_DEBUG_FULL_RECALC) == []


@pytest.mark.parametrize(("minutes_ago", "is_stale"), [(359, False), (361, True), (-361, True)])
def test_a_simulation_lasts_six_hours(minutes_ago, is_stale):
    try:
        _apply.refuse_if_stale(datetime.now(UTC) - timedelta(minutes=minutes_ago))
    except CodedError as refused:
        assert is_stale and refused.code == SIMULATION_STALE
    else:
        assert not is_stale


async def test_what_changed_since_the_simulation(db_session, players, backups):
    as_of = datetime.now(UTC)
    simulated = (await plan_all(db_session, as_of)).fingerprint
    await hold(db_session, players["bob"], "movie_buff_1", WON)
    before = await everything(db_session)
    assert await _refused(db_session, as_of=as_of, plan=simulated) == PLAN_CHANGED
    assert await everything(db_session) == before


async def test_something_that_does_not_end(db_session, players, backups, monkeypatch):
    before = await everything(db_session)
    async with outside_recalculation(db_session):
        assert await _refused(db_session) == RECALCULATION_WAITED
    assert await everything(db_session) == before and backups[0] == []


@pytest.mark.parametrize("how", ["lacks the database", "fails"])
async def test_no_backup_no_recalculation(db_session, players, backups, monkeypatch, caplog, how):
    async def disk_full(db, label=""):
        raise OSError(28, "No space left on device")

    if how == "fails":
        monkeypatch.setattr(_apply, "create_backup", disk_full)
    else:
        backups[1].append("pg_dump")
    before = await everything(db_session)
    with caplog.at_level(logging.ERROR, _apply.logger.name):
        assert await _refused(db_session) == BACKUP_INCOMPLETE
    assert await everything(db_session) == before and "nothing applied" in caplog.text


async def test_the_portal_reopened_during_the_backup(db_session, players, backups, monkeypatch):
    """The members are back, and a check would tell each of them of everything."""
    async def reopened(db, label=""):
        await closed_portal(db, False)
        return BackupResult(Path(ARCHIVE))

    monkeypatch.setattr(_apply, "create_backup", reopened)
    before = await everything(db_session)
    assert await _refused(db_session) == PORTAL_OPEN
    after = await everything(db_session)
    assert {**after, "settings": None} == {**before, "settings": None} and await is_awaited(db_session)


async def test_a_trophy_that_moved_under_the_plan(db_session, players, backups, monkeypatch):
    before = await everything(db_session)

    async def moved(*_):
        raise _write.PlanOutdated("movie_buff_5")

    monkeypatch.setattr(_apply, "write_player", moved)
    assert await _refused(db_session) == PLAN_CHANGED
    assert await everything(db_session) == before


# Each thing it writes, in order, and where it is called from.
STAGES = (
    (_write, "write_states"), (_write, "remove_rows"), (_write, "add_rows"), (_write, "move_xp"), (_write, "take_off_what_is_gone"),
    (_write, "note_player"), (_apply, "note_player"), (_apply, "set_setting"), (_apply, "note_run"),
)


@pytest.mark.parametrize(("module", "stage"), STAGES, ids=[f"{module.__name__.rsplit('.')[-1]}.{stage}" for module, stage in STAGES])
@pytest.mark.parametrize("how", ["an error", "a stop"])
async def test_cut_at_any_stage_it_leaves_nothing(db_session, players, backups, monkeypatch, module, stage, how):
    """Just after the thing is done: a program that stops, or a database that refuses."""
    before, real, reached = await everything(db_session), getattr(module, stage), []

    async def cut(*args, **kwargs):
        await real(*args, **kwargs)
        reached.append(stage)
        raise RuntimeError("Test table full") if how == "an error" else asyncio.CancelledError

    monkeypatch.setattr(module, stage, cut)
    if how == "an error":
        assert await _refused(db_session) == APPLY_FAILED
    else:
        with pytest.raises(asyncio.CancelledError):
            await apply(db_session)

    assert reached == [stage]
    assert await everything(db_session) == before and await is_awaited(db_session)
    assert await journal(db_session, ACTION_DEBUG_FULL_RECALC_PLAYER) == []
    told = [row.payload for row in await journal(db_session, ACTION_DEBUG_FULL_RECALC)]
    assert [(one["error"], one["backup"]) for one in told] == ([(APPLY_FAILED, ARCHIVE)] if how == "an error" else [])
    # The lock is given back.
    async with outside_recalculation(db_session) as is_free:
        assert is_free


@pytest.mark.parametrize("reached", [True, False], ids=["written", "not written"])
async def test_a_commit_that_does_not_answer(db_session, players, backups, monkeypatch, reached):
    """It may have written everything: it says so, and forgets the digests of the day either way."""
    before, note_run = await everything(db_session), _apply.note_run
    digest_cache.put(players["alice"], "2026-03-08", "fr", {"cached": True})

    async def last_write(db, *args, **told):
        await note_run(db, *args, **told)
        real_commit = db.commit

        async def lost_answer():
            del db.commit
            if reached:
                await real_commit()
            raise OperationalError("COMMIT", None, ConnectionResetError("connection reset by peer"))

        db.commit = lost_answer

    monkeypatch.setattr(_apply, "note_run", last_write)
    assert await _refused(db_session) == APPLY_UNCERTAIN
    assert (await everything(db_session) != before) is reached is not await is_awaited(db_session)
    told = [row.payload.get("error") for row in await journal(db_session, ACTION_DEBUG_FULL_RECALC)]
    assert told == ([None, APPLY_UNCERTAIN] if reached else [APPLY_UNCERTAIN])
    assert digest_cache._digest_cache == {}


async def test_a_failure_the_journal_cannot_tell_of_is_refused_all_the_same(db_session, players, backups, monkeypatch, caplog):
    before = await everything(db_session)

    async def lost(*_, **__):
        raise RuntimeError("connection lost")

    monkeypatch.setattr(_apply, "note_run", lost)
    monkeypatch.setattr(_apply, "note_failure", lost)
    with caplog.at_level(logging.INFO, _apply.logger.name):
        assert await _refused(db_session) == APPLY_FAILED
    assert await everything(db_session) == before
    assert f"backup {ARCHIVE} made" in caplog.text and "the journal may not tell of the failure" in caplog.text
