"""What a recalculation leaves behind it: a title made again before it is undone, a trophy taken by hand meanwhile, a
database lost at the last moment, a member who leaves during the second one, and the lines there were."""
import asyncio
import json
from datetime import UTC, datetime, timedelta, timezone

import pytest
from sqlalchemy import delete, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from constants.full_recalc import (
    RECALC_RUNNING_KEY,
    RECALCULATION_BROKE,
    UNDO_KEPT_FOR,
)
from models.portal.achievement import UserAchievement
from models.portal.audit import AdminAuditLog
from models.portal.full_recalc_undo import FullRecalcUndo
from models.portal.profile import UserProfile
from models.portal.xp_ledger import XpLedger
from services.portal.admin_debug import admin_lock_achievement
from services.portal.admin_users_feed import list_user_trophies
from services.portal.daily_digest_account import xp_yesterday
from services.portal.full_recalc import (
    _apply,
    _plan,
    _undo,
    drop_old_copies,
    load_undoable,
    plan_all,
)
from services.portal.full_recalc._journal import load_review
from services.portal.gdpr_erased import _lock_trophies
from services.portal.xp import locked_profile
from services.settings import set_setting
from services.stats_aggregator.recreated._journal import journal_relink
from services.stats_aggregator.recreated._repair import _rewrite
from services.stats_aggregator.recreated._stores import rewrite_stores
from tests._full_recalc_apply_helpers import (
    a_past_to_put_right,
    apply,
    everything,
    ledger_of,
    planned_here,
    trophy_of,
    undo,
    with_backups,
)
from tests._full_recalc_helpers import DAY, UPDATED, WON, hold, two_players, updated
from tests._full_recalc_job_helpers import (  # noqa: F401 -- a fixture among them
    ROUTE,
    ask,
    backups,
    confirmed,
    is_over,
    restarted,
    signed_in,
    simulated,
)
from tests._postgres_database import needs_postgres, somebody_waits


@pytest.fixture
async def players(db_session, monkeypatch) -> dict[str, int]:
    planned_here(monkeypatch, db_session)
    with_backups(monkeypatch)
    return await a_past_to_put_right(db_session)


async def _made_again(db, old: str, new: str) -> None:
    """As the media server and the pass that follows do for a folder renamed."""
    pairs = {old: new}
    await journal_relink(db, pairs, [], [], [], admin_user_id=None)
    await _rewrite(db, pairs)
    _, problem = await rewrite_stores(db, pairs, [])
    assert problem is None
    await db.commit()


async def _taken(db) -> list[tuple[int, str]]:
    return [(plan.user_id, one.achievement_id) for plan in (await plan_all(db)).players for one in plan.taken]


@pytest.mark.parametrize("names", [("again-1",), ("again-1", "again-2")])
async def test_a_title_made_again_meanwhile_is_no_play_lost(db_session, players, names):
    """Its row of XP comes back under the name its play bears by then, or the next recalculation would take nothing back."""
    before = await _taken(db_session)
    applied, name = await apply(db_session), "film-alice-0"
    for new in names:
        await _made_again(db_session, name, new)
        name = new
    await undo(db_session, applied)
    films = {reference.partition(":")[0] for action, reference in await ledger_of(db_session, players["alice"]) if action == "watch_movie"}
    assert name in films and "film-alice-0" not in films
    assert before == [(players["alice"], "movie_buff_5")] == await _taken(db_session)


async def test_one_that_only_moved_taken_by_hand_since_leaves_its_xp(db_session, players):
    """As it does without any recalculation."""
    alice = players["alice"]
    row = (await ledger_of(db_session, alice))["achievement_unlocked", "ach:secret_first_play"]
    former = await db_session.scalar(select(UserProfile.xp).where(UserProfile.user_id == alice))
    applied = await apply(db_session)
    await admin_lock_achievement(db_session, alice, "secret_first_play")
    await undo(db_session, applied)
    assert await trophy_of(db_session, alice, "secret_first_play") is None
    assert (await ledger_of(db_session, alice))["achievement_unlocked", "ach:secret_first_play"] == row
    assert await db_session.scalar(select(UserProfile.xp).where(UserProfile.user_id == alice)) == former


async def test_a_line_to_earn_is_the_one_that_is_won_then_goes_back_to_what_it_was(db_session, players):
    """Nearly every trophy that is given has one: a check writes how far each is."""
    alice = players["alice"]
    db_session.add(line := UserAchievement(user_id=alice, achievement_id="movie_buff_1", progress=3, unlocked=False, notified=False))
    await db_session.commit()
    number, before = line.id, await everything(db_session)
    applied = await apply(db_session)
    given = await trophy_of(db_session, alice, "movie_buff_1")
    assert (given.id, given.unlocked, given.progress, given.notified) == (number, True, 10, True)
    await undo(db_session, applied)
    assert await everything(db_session) == before


@pytest.mark.parametrize("is_written", [True, False])
@pytest.mark.parametrize("work", ["apply", "undo"])
async def test_a_database_lost_at_the_last_moment_and_what_the_page_says(client, db_session, backups, monkeypatch, work, is_written):  # noqa: F811
    """The session of the work breaks as it closes: whatever the reason is called, the page says whether it is written."""
    await a_past_to_put_right(db_session)
    await signed_in(client, db_session)
    module, simulation = _apply if work == "apply" else _undo, await simulated(client)
    if work == "undo":
        await confirmed(client, simulation)
    real = module.all_or_nothing

    async def lost(*args, **kwargs):
        if is_written:
            await real(*args, **kwargs)
        raise RuntimeError("cannot call Transaction.rollback(): the underlying connection is closed")

    monkeypatch.setattr(module, "all_or_nothing", lost)
    body = {"as_of": simulation["as_of"], **({"plan": simulation["plan"]} if work == "apply" else {})}
    (answer,) = await ask(client, work, body)
    assert answer.status_code == 202, answer.text
    await is_over()
    job = (await client.get(ROUTE)).json()["job"]
    assert (job["state"], job["error"], job["is_written"]) == ("failed", RECALCULATION_BROKE, is_written)


@needs_postgres
async def test_a_member_who_leaves_during_the_second_one(db_session, players, monkeypatch):
    """Their former copy leaves with them: whoever holds it first must not wait for them after."""
    alice = players["alice"]
    await apply(db_session)
    await db_session.execute(delete(AdminAuditLog))  # as if everything were to be done again
    await updated(db_session, at=UPDATED)
    await hold(db_session, alice, "movie_buff_4", WON)
    reached, goes_on, real = asyncio.Event(), asyncio.Event(), _apply.write_player

    async def write_player(*args):
        reached.set()
        await goes_on.wait()
        return await real(*args)

    monkeypatch.setattr(_apply, "write_player", write_player)
    async with asyncio.timeout(60), asyncio.TaskGroup() as tasks, AsyncSession(db_session.bind) as leaving:
        applying = tasks.create_task(apply(db_session))
        await reached.wait()
        await _lock_trophies(leaving, alice)
        await locked_profile(leaving, alice)
        goes_on.set()
        await somebody_waits(db_session.bind)
        await leaving.execute(text("DELETE FROM users WHERE id = :id"), {"id": alice})
        await leaving.commit()
        assert ((await applying)["players"], (await applying)["gone"]) == (0, 1)


@needs_postgres
async def test_the_trophies_nobody_knows_the_day_of_come_last_on_the_sheet_of_a_member(db_session, players):
    alice = players["alice"]
    await db_session.execute(update(UserAchievement).where(UserAchievement.achievement_id == "movie_buff_5").values(unlocked_at=None))
    await db_session.commit()
    shown = [one["id"] for one in (await list_user_trophies(db_session, alice))["unlocked"]]
    assert shown == ["secret_first_play", "movie_buff_5"]


async def test_a_copy_outlives_its_button(db_session, players):
    """Whoever has just asked for it is given everything back, though the daily purge comes by."""
    await apply(db_session)
    await db_session.execute(update(FullRecalcUndo).values(written_at=datetime.now(UTC) - timedelta(days=30, minutes=1)))
    assert await load_undoable(db_session) is None and await drop_old_copies(db_session) == 0


async def test_no_row_is_left_without_its_trophy(db_session, players):
    """Neither the XP of what goes, nor a trophy given without any."""
    await apply(db_session)
    held = set((await db_session.execute(select(UserAchievement.user_id, UserAchievement.achievement_id).where(UserAchievement.unlocked.is_(True)))).all())
    paid = {(row.user_id, row.reference.removeprefix("ach:")) for row in await db_session.execute(select(XpLedger.user_id, XpLedger.reference).where(XpLedger.action == "achievement_unlocked"))}
    assert paid <= held and {one for one in held if one[0] == players["alice"]} <= paid


async def test_the_same_moment_told_in_another_zone_is_the_same_recalculation(client, db_session, backups):  # noqa: F811
    """The journal names it by its moment: undone, everything waits again."""
    await a_past_to_put_right(db_session)
    await signed_in(client, db_session)
    first = await simulated(client)
    elsewhere = datetime.fromisoformat(first["as_of"]).astimezone(timezone(timedelta(hours=2))).isoformat()
    applied = await confirmed(client, {**first, "as_of": elsewhere})
    await ask(client, "undo", {"as_of": applied["undoable"]["as_of"]})
    await is_over()
    again = await simulated(client)
    assert (again["taken"], again["redated"]) == (first["taken"], first["redated"]) == (1, 1)


async def test_a_plan_that_breaks_the_second_time_leaves_what_the_first_one_left(db_session, players, monkeypatch):
    """And not everything: the first one has judged the rest."""
    real, bob = _plan.plan_player, players["bob"]
    await apply(db_session)

    async def breaks(db, ctx, user_id):
        if user_id == bob:
            raise RuntimeError("Test rule broken")
        return await real(db, ctx, user_id)

    monkeypatch.setattr(_plan, "plan_player", breaks)
    assert (await apply(db_session))["broken"] == 1
    assert (await load_review(db_session)).left_of(bob) == {"season_binge_1"}


async def test_the_page_says_until_when_it_can_be_undone(db_session, players):
    applied = await apply(db_session)
    written_at = (await db_session.scalar(select(FullRecalcUndo.written_at))).replace(tzinfo=UTC)
    assert await load_undoable(db_session) == (datetime.fromisoformat(applied["as_of"]), written_at + UNDO_KEPT_FOR)


async def test_a_member_whose_trophies_are_only_in_doubt_is_told_of(client, db_session, backups):  # noqa: F811
    """Nothing is written for them, and the admin is to know why."""
    ids = await a_past_to_put_right(db_session)
    await db_session.execute(delete(UserAchievement).where(UserAchievement.user_id == ids["bob"]))
    await hold(db_session, ids["bob"], "movie_buff_5", WON, paid=False)
    await signed_in(client, db_session)
    told = {row["user_id"]: row for row in (await simulated(client))["rows"]}
    assert told[ids["bob"]]["kept"] == [{"achievement_id": "movie_buff_5", "reason": "no_xp_row"}]


async def test_what_a_trophy_without_a_day_brought_is_not_that_of_another(db_session):
    """Told apart by what each brought."""
    alice, now = (await two_players(db_session))["alice"], datetime.now(UTC)
    for trophy_id, at, xp in (("movie_buff_1", None, 7), ("movie_buff_2", now - DAY, 50)):
        await hold(db_session, alice, trophy_id, at, xp=xp)
    await db_session.execute(update(XpLedger).values(created_at=now - DAY))
    await db_session.commit()
    assert await xp_yesterday(db_session, alice, now=now, zone=UTC) == 50


async def test_a_simulation_cut_by_a_restart_wrote_nothing(client, db_session, backups, monkeypatch):  # noqa: F811
    await a_past_to_put_right(db_session)
    await signed_in(client, db_session)
    now = datetime.now(UTC).isoformat()
    await set_setting(db_session, RECALC_RUNNING_KEY, json.dumps({"work": "simulate", "as_of": now, "started_at": now}))
    restarted(monkeypatch)
    job = (await client.get(ROUTE)).json()["job"]
    assert (job["work"], job["state"], job["is_written"]) == ("simulate", "interrupted", False)


async def test_checking_everybody_is_refused_rather_than_skipped_in_silence(client, db_session, backups):  # noqa: F811
    """The page would say that everybody was checked, and nothing found."""
    await a_past_to_put_right(db_session)
    await signed_in(client, db_session)
    refused = await client.post("/api/portal/admin/debug/recheck-all-achievements")
    assert (refused.status_code, refused.json()["detail"]) == (409, "recalculation_awaited")
