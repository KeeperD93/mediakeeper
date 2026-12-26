"""A recalculation applied for real, on the database of production: beside another program, and beside members who gain
XP or leave in the meantime."""
import asyncio
import re
from datetime import UTC, datetime

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from constants.full_recalc import APPLY_FAILED, RECALCULATION_WAITED
from core.errors import CodedError
from models.portal.achievement import UserAchievement
from models.portal.full_recalc_undo import FullRecalcUndo
from models.portal.profile import UserProfile
from models.portal.xp_ledger import XpLedger
from services.portal.achievements import check_all_achievements
from services.portal.full_recalc import (
    _apply,
    _undo,
    plan_all,
    undo_full_recalc,
)
from services.portal.gdpr_erased import _lock_trophies
from services.portal.recalc_lock import recalculation
from services.portal.xp import grant_xp, locked_profile
from tests._full_recalc_apply_helpers import (
    ADMIN,
    a_past_to_put_right,
    apply,
    everything,
    is_awaited,
    with_backups,
)
from tests._full_recalc_helpers import DAY, UPDATED, WON, hold
from tests._other_program import other_program
from tests._postgres_database import needs_postgres, somebody_waits

pytestmark = needs_postgres
IN_TIME = 100


@pytest.fixture
async def players(db_session, monkeypatch) -> dict[str, int]:
    with_backups(monkeypatch)
    ids = await a_past_to_put_right(db_session)
    # Something of Bob goes as well: he is written after Alice.
    await hold(db_session, ids["bob"], "movie_buff_2", WON)
    return ids


class _Held:
    """Stops the application at the second member, everything of the first one written."""

    def __init__(self, monkeypatch, how=None) -> None:
        self.reached, self.goes_on, real, seen = asyncio.Event(), asyncio.Event(), _apply.write_player, []

        async def write_player(db, *args):
            seen.append(args)
            if len(seen) == 2:
                self.reached.set()
                await self.goes_on.wait()
                if how:
                    await how(db)
            return await real(db, *args)

        monkeypatch.setattr(_apply, "write_player", write_player)


async def test_a_check_of_the_other_program_is_skipped_then_finds_nothing(db_session, players, monkeypatch):
    held, alice = _Held(monkeypatch), players["alice"]
    async with asyncio.timeout(IN_TIME), asyncio.TaskGroup() as tasks:
        applying = tasks.create_task(apply(db_session))
        await held.reached.wait()
        async with other_program(str(alice)) as checks:
            assert await checks.says() == "nothing"
        async with AsyncSession(db_session.bind) as other:
            # Nothing of it is seen, though Alice is written.
            assert await other.scalar(select(func.count()).select_from(FullRecalcUndo)) == 0
        held.goes_on.set()
        assert (await applying)["players"] == 2
    count = await db_session.scalar(select(func.count()).select_from(UserAchievement).where(UserAchievement.unlocked.is_(True)))
    async with asyncio.timeout(IN_TIME), other_program(str(alice)) as checks:
        assert await checks.says() == "nothing"
    assert await db_session.scalar(select(func.count()).select_from(UserAchievement).where(UserAchievement.unlocked.is_(True))) == count


async def test_the_writing_goes_with_the_lock(db_session, players, monkeypatch):
    """Its connection cut, somebody else can take its turn: nothing it had written may come after that."""
    before = await everything(db_session)

    async def cut(db) -> None:
        async with AsyncSession(db_session.bind) as other:
            await other.execute(text("""
                SELECT pg_terminate_backend(pid) FROM pg_locks JOIN pg_database ON pg_database.oid = pg_locks.database
                WHERE datname = current_database() AND locktype = 'advisory'
            """))

    held = _Held(monkeypatch, cut)
    held.goes_on.set()
    async with asyncio.timeout(IN_TIME):
        with pytest.raises(CodedError) as refused:
            await apply(db_session)
        assert refused.value.code == APPLY_FAILED
        assert await everything(db_session) == before and await is_awaited(db_session)
        async with recalculation(db_session, patience=0.5):
            pass


async def test_xp_earned_while_it_is_written_waits_and_is_added(db_session, players, monkeypatch):
    held, alice = _Held(monkeypatch), players["alice"]
    after = next(one for one in (await plan_all(db_session, datetime.now(UTC))).players if one.user_id == alice).xp_after

    async def visits() -> None:
        async with AsyncSession(db_session.bind, expire_on_commit=False) as other:
            assert await grant_xp(other, alice, "daily_login", "2026-06-20")

    async with asyncio.timeout(IN_TIME), asyncio.TaskGroup() as tasks:
        tasks.create_task(apply(db_session))
        await held.reached.wait()
        tasks.create_task(visits())
        await somebody_waits(db_session.bind)
        held.goes_on.set()
    assert await db_session.scalar(select(UserProfile.xp).where(UserProfile.user_id == alice)) == after + 10


async def test_a_member_who_leaves_meanwhile_does_not_block_it(db_session, players, monkeypatch):
    """The deletion takes their trophies, then their profile: so does the recalculation, or each would wait for the other."""
    bob, held = players["bob"], _Held(monkeypatch)
    async with asyncio.timeout(IN_TIME), asyncio.TaskGroup() as tasks, AsyncSession(db_session.bind) as leaving:
        applying = tasks.create_task(apply(db_session))
        await held.reached.wait()
        await _lock_trophies(leaving, bob)
        held.goes_on.set()
        await somebody_waits(db_session.bind)
        assert await locked_profile(leaving, bob)
        await leaving.rollback()
        assert (await applying)["players"] == 2


async def test_nor_the_undoing(db_session, players, monkeypatch):
    before = await everything(db_session)
    applied, bob = await apply(db_session), players["bob"]
    reached, goes_on, real = asyncio.Event(), asyncio.Event(), _undo._give_back

    async def give_back(db, user_id, *args):
        if user_id == bob:
            reached.set()
            await goes_on.wait()
        return await real(db, user_id, *args)

    monkeypatch.setattr(_undo, "_give_back", give_back)
    async with asyncio.timeout(IN_TIME), asyncio.TaskGroup() as tasks, AsyncSession(db_session.bind) as leaving:
        undoing = tasks.create_task(undo_full_recalc(db_session, as_of=datetime.fromisoformat(applied["as_of"]), asked=ADMIN))
        await reached.wait()
        await _lock_trophies(leaving, bob)
        goes_on.set()
        await somebody_waits(db_session.bind)
        assert await locked_profile(leaving, bob)
        await leaving.rollback()
        assert (await undoing)["players"] == 2
    assert await everything(db_session) == before


async def test_two_at_once_and_one_alone_is_applied(db_session, players, monkeypatch):
    monkeypatch.setattr(_apply, "recalculation", lambda db: recalculation(db, patience=0.3))
    held = _Held(monkeypatch)
    as_of = datetime.now(UTC)
    plan = (await plan_all(db_session, as_of)).fingerprint
    async with asyncio.timeout(IN_TIME), asyncio.TaskGroup() as tasks, AsyncSession(db_session.bind, expire_on_commit=False) as other:
        first = tasks.create_task(apply(db_session, as_of, plan=plan))
        await held.reached.wait()
        with pytest.raises(CodedError) as refused:
            await apply(other, as_of, plan=plan)
        assert refused.value.code == RECALCULATION_WAITED
        held.goes_on.set()
        assert (await first)["players"] == 2


async def test_the_dates_and_the_rows_come_back_as_they_were_written(db_session, players):
    """Another zone in the session of the database, and the copy still says the moment."""
    await db_session.execute(text(f"ALTER DATABASE {await db_session.scalar(text('SELECT current_database()'))} SET timezone = 'Asia/Tokyo'"))
    await db_session.commit()
    await apply(db_session)
    async with AsyncSession(db_session.bind) as db:
        copy = await db.scalar(select(FullRecalcUndo).where(FullRecalcUndo.user_id == players["alice"]))
        rows = {row.id: row for row in await db.scalars(select(XpLedger))}
    assert copy.trophies["movie_buff_5"][0]["unlocked_at"] == WON.isoformat()
    assert all(re.search(r"\+00:00$", at) and rows[number].created_at == datetime.fromisoformat(at) for number, *_, at in copy.xp_added)
    assert copy.xp_removed and UPDATED + DAY in {datetime.fromisoformat(at) for *_, at in copy.xp_removed}
    assert await check_all_achievements(db_session, players["alice"]) == []
