"""What happens between the plan of a recalculation and its writing: a gain, a departure, a trophy that moves."""
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import func, select, update

from constants.notifications import LEADERBOARD_TOP3_UNTOLD_SETTING
from models.playback_stats import PlaybackCompletion
from models.portal.achievement import UserAchievement
from models.portal.full_recalc_undo import FullRecalcUndo
from models.portal.profile import UserProfile
from models.portal.xp_ledger import XpLedger
from services.backup.create import BackupResult
from services.portal.full_recalc import Asked, _apply, plan_all
from services.portal.full_recalc._write import PlanOutdated, write_player
from services.portal.progress_notifications import announce_top3_entries
from services.portal.xp import WatchedTitle, grant_completion_xp
from services.settings import get_setting
from tests._full_recalc_apply_helpers import (
    ARCHIVE,
    FIRST,
    TENTH,
    a_past_to_put_right,
    apply,
    ledger_of,
    planned_here,
    with_backups,
)
from tests._full_recalc_helpers import (
    DAY,
    UPDATED,
    WON,
    erase_account,
    hold,
    plan_of,
)


@pytest.fixture
def backups(monkeypatch, db_session):
    planned_here(monkeypatch, db_session)
    return with_backups(monkeypatch)


@pytest.fixture
async def players(db_session) -> dict[str, int]:
    return await a_past_to_put_right(db_session)


async def _profile(db, user_id: int) -> UserProfile:
    return await db.scalar(select(UserProfile).where(UserProfile.user_id == user_id).execution_options(populate_existing=True))


async def test_what_is_earned_during_the_backup_is_kept(db_session, players, backups, monkeypatch):
    """A visit, and a film counted just before the simulation that the collector pays only now."""
    alice = players["alice"]

    async def meanwhile(db, label=""):
        done = await db.scalar(select(PlaybackCompletion).order_by(PlaybackCompletion.id).limit(1))
        title = WatchedTitle.of(done)
        await db.execute(update(XpLedger).where(XpLedger.reference.startswith(f"{title.item_id}:")).values(created_at=FIRST - 9 * DAY))
        assert await grant_completion_xp(db, alice, title)
        profile = await _profile(db, alice)
        db.add(XpLedger(user_id=alice, action="daily_login", reference="2026-06-20", xp=10))
        profile.xp += 10
        await db.commit()
        return BackupResult(Path(ARCHIVE))

    monkeypatch.setattr(_apply, "create_backup", meanwhile)
    plan = await plan_of(db_session, alice, as_of=datetime.now(UTC))
    await apply(db_session)

    rows = await ledger_of(db_session, alice)
    assert sum(action == "watch_movie" for action, _ in rows) == 10  # paid once each
    assert (await _profile(db_session, alice)).xp == plan.xp_after + 10


async def test_what_a_check_gave_since_the_simulation_goes_to_its_day(db_session, players, backups):
    """The plan of the screen gave it, the one that is written moves it: it comes to the same."""
    alice, as_of = players["alice"], datetime.now(UTC)
    simulated = await plan_all(db_session, as_of)
    after = next(one for one in simulated.players if one.user_id == alice).xp_after
    await hold(db_session, alice, "movie_buff_1", as_of, xp=60)

    applied = await apply(db_session, as_of, plan=simulated.fingerprint)

    assert applied["redated"] == 2 and (await ledger_of(db_session, alice))["achievement_unlocked", "ach:movie_buff_1"] == (20, TENTH)
    assert (await _profile(db_session, alice)).xp == after


async def test_a_member_deleted_meanwhile_is_passed_over(db_session, players, backups, monkeypatch):
    async def meanwhile(db, label=""):
        await erase_account(db, players["alice"])
        return BackupResult(Path(ARCHIVE))

    monkeypatch.setattr(_apply, "create_backup", meanwhile)
    applied = await apply(db_session)
    assert (applied["players"], applied["gone"], applied["is_lifted"]) == (0, 1, True)
    assert await db_session.scalar(select(func.count()).select_from(FullRecalcUndo)) == 0


async def test_whoever_it_brings_into_the_top_three_hears_nothing_of_it(db_session, players, backups):
    """Films of this month, that the former rule had not paid."""
    now = datetime.now(UTC)
    await db_session.execute(update(PlaybackCompletion).where(PlaybackCompletion.item_id == "film-alice-9").values(completed_at=now))
    await db_session.commit()
    await apply(db_session)
    assert json.loads(await get_setting(db_session, LEADERBOARD_TOP3_UNTOLD_SETTING))["members"] == [players["alice"]]
    assert await announce_top3_entries(db_session) == 0


async def test_a_trophy_no_longer_as_planned_is_not_written_over(db_session, players, backups):
    alice = players["alice"]
    plan = await plan_of(db_session, alice, as_of=datetime.now(UTC))
    for trophy_id, values in (
        ("movie_buff_5", {"unlocked": False}), ("secret_first_play", {"unlocked_at": UPDATED + 2 * DAY}), ("secret_first_play", {"unlocked": False}),
    ):
        await db_session.execute(update(UserAchievement).where(UserAchievement.achievement_id == trophy_id).values(**values))
        with pytest.raises(PlanOutdated):
            await write_player(db_session, plan, datetime.now(UTC), Asked(None))
        await db_session.rollback()
    await hold(db_session, alice, "movie_buff_1", WON)
    with pytest.raises(PlanOutdated):
        await write_player(db_session, plan, datetime.now(UTC), Asked(None))
