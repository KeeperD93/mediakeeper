"""Undoing a recalculation: everybody has back what they had, keeps what they earned since, and everything waits again."""
import json
from datetime import UTC, datetime

import pytest
from sqlalchemy import delete, func, select, update

from constants.notifications import LEADERBOARD_TOP3_UNTOLD_SETTING
from models.portal.achievement import UserAchievement
from models.portal.event import MKNotification
from models.portal.full_recalc_undo import FullRecalcUndo
from models.portal.profile import UserProfile
from models.portal.xp_ledger import XpLedger
from services.portal import daily_digest_cache as digest_cache
from services.portal.achievements import check_all_achievements
from services.portal.admin_debug import (
    admin_lock_achievement,
    admin_reset_achievement_for_all,
    admin_unlock_achievement,
)
from services.portal.admin_users_constants import (
    ACTION_DEBUG_FULL_RECALC_UNDONE_PLAYER,
)
from services.portal.full_recalc import (
    load_undoable,
    plan_all,
)
from services.portal.full_recalc._journal import Review, load_review
from services.portal.xp import ACHIEVEMENT_XP_ACTION
from services.settings import get_setting
from tests._full_recalc_apply_helpers import (
    TITLE,
    a_past_to_put_right,
    apply,
    closed_portal,
    everything,
    journal,
    ledger_of,
    planned_here,
    trophy_of,
    undo,
    with_backups,
)
from tests._full_recalc_helpers import UPDATED, earn, hold


@pytest.fixture
async def players(db_session, monkeypatch) -> dict[str, int]:
    planned_here(monkeypatch, db_session)
    with_backups(monkeypatch)
    return await a_past_to_put_right(db_session)


def _day(trophy: UserAchievement) -> datetime:
    return trophy.unlocked_at.replace(tzinfo=trophy.unlocked_at.tzinfo or UTC)


async def _xp(db, user_id: int) -> int:
    return await db.scalar(select(UserProfile.xp).where(UserProfile.user_id == user_id))


async def test_applied_then_undone_nothing_has_changed(db_session, players):
    before, as_of = await everything(db_session), datetime.now(UTC)
    plan = await plan_all(db_session, as_of)
    applied = await apply(db_session, as_of)
    assert await everything(db_session) != before
    digest_cache.put(players["alice"], "2026-03-08", "fr", {"cached": True})

    undone = await undo(db_session, applied)

    assert await everything(db_session) == before
    assert undone == {"as_of": as_of.isoformat(), "players": 1, "gone": 0, "left": 0, "xp_left": 0, "is_awaited": True}
    assert digest_cache._digest_cache == {} and await load_undoable(db_session) is None
    # As if it had never been: another one would do the same.
    assert await load_review(db_session) == Review() and await plan_all(db_session, as_of) == plan


async def test_the_floor_goes_with_the_rest(db_session, players):
    await db_session.execute(update(UserProfile).where(UserProfile.user_id == players["alice"]).values(xp=30, level=1))
    await db_session.commit()
    before = await everything(db_session)
    await undo(db_session, await apply(db_session))
    assert await everything(db_session) == before


async def test_what_was_earned_since_stays(db_session, players):
    alice, former = players["alice"], await _xp(db_session, players["alice"])
    applied = await apply(db_session)
    await earn(db_session, alice, "daily_login", "2026-06-20", 10, datetime.now(UTC))
    await hold(db_session, alice, "requester_1", datetime.now(UTC), xp=20)
    await undo(db_session, applied)
    assert await _xp(db_session, alice) == former + 30
    assert (await trophy_of(db_session, alice, "requester_1")).unlocked


async def test_what_somebody_changed_since_is_left_and_told_of(db_session, players):
    """Given by hand again, taken by hand: the admin had the last word. The XP of the recalculation goes all the same."""
    alice, former = players["alice"], await _xp(db_session, players["alice"])
    applied = await apply(db_session)
    await admin_unlock_achievement(db_session, alice, "movie_buff_5")
    await admin_lock_achievement(db_session, alice, "movie_buff_1")
    given_back = (await trophy_of(db_session, alice, "movie_buff_5")).unlocked_at
    # The same day or none, and not the same thing: won again, or no longer won.
    await db_session.execute(update(UserAchievement).where(UserAchievement.achievement_id == "secret_first_play").values(unlocked_at=UPDATED))
    await db_session.commit()

    undone = await undo(db_session, applied)

    assert undone["left"] == 3 and _day(await trophy_of(db_session, alice, "secret_first_play")) == UPDATED
    assert await _xp(db_session, alice) == former
    assert (await trophy_of(db_session, alice, "movie_buff_5")).unlocked_at == given_back
    assert await trophy_of(db_session, alice, "movie_buff_1") is None
    (line,) = await journal(db_session, ACTION_DEBUG_FULL_RECALC_UNDONE_PLAYER)
    assert (line.target_user_id, line.payload["left"], line.payload["xp_left"]) == (alice, ["movie_buff_1", "movie_buff_5", "secret_first_play"], 0)
    assert line.payload["xp"][1] == former


async def test_one_without_a_day_that_is_no_longer_won_is_left(db_session, players):
    """Neither has a date: only one of the two is won."""
    alice, applied = players["alice"], await apply(db_session)
    copy = await db_session.scalar(select(FullRecalcUndo))
    before, after = copy.trophies["movie_buff_1"]
    copy.trophies = {**copy.trophies, "movie_buff_1": [before, {**after, "unlocked_at": None}]}
    await db_session.execute(update(UserAchievement).where(UserAchievement.achievement_id == "movie_buff_1").values(unlocked=False, unlocked_at=None))
    await db_session.commit()
    assert (await undo(db_session, applied))["left"] == 1 and await trophy_of(db_session, alice, "movie_buff_1")


async def test_one_taken_from_everybody_since_brings_no_xp_back(db_session, players):
    alice = players["alice"]
    applied = await apply(db_session)
    await admin_reset_achievement_for_all(db_session, "movie_buff_5")
    await undo(db_session, applied)
    assert await trophy_of(db_session, alice, "movie_buff_5") is None
    assert (ACHIEVEMENT_XP_ACTION, "ach:movie_buff_5") not in await ledger_of(db_session, alice)


async def test_one_won_again_since_is_not_paid_twice(db_session, players):
    alice = players["alice"]
    applied = await apply(db_session)
    row = await trophy_of(db_session, alice, "movie_buff_5")
    row.unlocked, row.unlocked_at = True, datetime.now(UTC)
    await earn(db_session, alice, ACHIEVEMENT_XP_ACTION, "ach:movie_buff_5", 500, datetime.now(UTC))
    await db_session.commit()
    undone = await undo(db_session, applied)
    assert undone["left"] == 1 and (await ledger_of(db_session, alice))[ACHIEVEMENT_XP_ACTION, "ach:movie_buff_5"][0] == 500


async def test_rows_that_went_or_changed_since_are_not_counted_twice(db_session, players):
    """A film of an import taken back, one whose row bears another name since, and one somebody rewrote."""
    alice, former = players["alice"], await _xp(db_session, players["alice"])
    applied = await apply(db_session)
    films = list(await db_session.scalars(select(XpLedger).where(XpLedger.action == "watch_movie").order_by(XpLedger.id)))
    gone, renamed, rewritten = films[:3]
    worth = gone.xp
    await db_session.execute(delete(XpLedger).where(XpLedger.id == gone.id))
    await db_session.execute(update(UserProfile).where(UserProfile.user_id == alice).values(xp=UserProfile.xp - worth))
    renamed.reference = renamed.reference.replace("film-alice", "made-again")
    rewritten.xp += 5
    await db_session.commit()
    kept = rewritten.reference

    undone = await undo(db_session, applied)

    assert undone["xp_left"] == 1
    left = [reference for action, reference in await ledger_of(db_session, alice) if action == "watch_movie" and ":c" in reference]
    assert left == [kept]
    # That of the first film was gone from the profile already; that of the third one is still there.
    assert await _xp(db_session, alice) == former + worth


async def test_what_they_wear_comes_back_unless_they_chose_since(db_session, players):
    applied = await apply(db_session)
    await db_session.execute(update(UserProfile).where(UserProfile.user_id == players["alice"]).values(selected_badges=["movie_buff_1"]))
    await db_session.commit()
    await undo(db_session, applied)
    profile = await db_session.scalar(select(UserProfile).where(UserProfile.user_id == players["alice"]))
    # The badge they chose is of a trophy that goes: it cannot stay either.
    assert (profile.selected_title, profile.selected_badges) == (TITLE, None)


async def test_whoever_it_brings_back_into_the_top_three_hears_nothing_of_it(db_session, players):
    """A film of this month, that the former rule had paid and this one does not."""
    now = datetime.now(UTC)
    await earn(db_session, players["bob"], "watch_movie", "film-begun:2026-06-20", 40, now)
    await db_session.commit()
    applied = await apply(db_session)
    await undo(db_session, applied)
    assert json.loads(await get_setting(db_session, LEADERBOARD_TOP3_UNTOLD_SETTING))["members"] == [players["bob"]]


async def test_no_check_gives_it_all_back_while_the_portal_is_closed(db_session, players):
    """Once undone as well as before it is applied. The portal open again, the next one does, and says so."""
    alice = players["alice"]
    assert await check_all_achievements(db_session, alice) == []
    await undo(db_session, await apply(db_session))
    assert await check_all_achievements(db_session, alice) == []
    assert await db_session.scalar(select(func.count()).select_from(MKNotification)) == 0

    await closed_portal(db_session, False)
    assert "movie_buff_1" in {one["achievement_id"] for one in await check_all_achievements(db_session, alice)}


async def test_a_closed_portal_with_nothing_to_recalculate_gives_as_ever(db_session, players):
    await apply(db_session)
    await admin_lock_achievement(db_session, players["alice"], "movie_buff_1")
    assert "movie_buff_1" in {one["achievement_id"] for one in await check_all_achievements(db_session, players["alice"])}
