"""What applying a recalculation writes, for each member and of itself, and what it leaves alone."""
from dataclasses import replace
from datetime import UTC, datetime

import pytest
from sqlalchemy import func, select, update

from constants.full_recalc import RECALC_AWAITED_KEY
from models.playback_stats import PlaybackCompletion
from models.portal.achievement import UserAchievement
from models.portal.audit import AdminAuditLog
from models.portal.event import MKNotification
from models.portal.profile import UserProfile
from models.portal.xp_ledger import XpLedger
from models.settings import Setting
from services.portal import daily_digest_cache as digest_cache
from services.portal.achievements import check_all_achievements
from services.portal.admin_users_constants import (
    ACTION_DEBUG_ACHIEVEMENT_UNLOCKED,
    ACTION_DEBUG_FULL_RECALC,
    ACTION_DEBUG_FULL_RECALC_PLAYER,
)
from services.portal.daily_digest_account import xp_yesterday
from services.portal.full_recalc import plan_all
from services.portal.full_recalc._write import write_player
from services.portal.xp import (
    ACHIEVEMENT_XP_ACTION,
    FLOOR_ADJUSTMENT_ACTION,
    completion_reference,
    level_from_xp,
)
from services.settings import set_setting
from tests._full_recalc_apply_helpers import (
    ADMIN,
    ARCHIVE,
    FIRST,
    TENTH,
    TITLE,
    a_past_to_put_right,
    apply,
    closed_portal,
    copy_of,
    everything,
    is_awaited,
    journal,
    ledger_of,
    planned_here,
    with_backups,
)
from tests._full_recalc_helpers import (
    DAY,
    UPDATED,
    WON,
    hold,
    plan_of,
    said_of,
    two_players,
)
from tests._zone_correction_helpers import save_zone


@pytest.fixture
def backups(monkeypatch, db_session):
    planned_here(monkeypatch, db_session)
    return with_backups(monkeypatch)


@pytest.fixture
async def players(db_session) -> dict[str, int]:
    return await a_past_to_put_right(db_session)


async def _trophy(db, user_id: int, trophy_id: str) -> UserAchievement | None:
    return await db.scalar(select(UserAchievement).where(UserAchievement.user_id == user_id, UserAchievement.achievement_id == trophy_id))


async def _profile(db, user_id: int) -> UserProfile:
    return await db.scalar(select(UserProfile).where(UserProfile.user_id == user_id).execution_options(populate_existing=True))


def _day(moment: datetime | None) -> datetime | None:
    return moment and moment.replace(tzinfo=moment.tzinfo or UTC)


async def test_the_trophies_come_go_and_move_in_silence(db_session, players, backups):
    alice = players["alice"]
    applied = await apply(db_session)

    given, gone, moved = [await _trophy(db_session, alice, one) for one in ("movie_buff_1", "movie_buff_5", "secret_first_play")]
    assert (given.unlocked, _day(given.unlocked_at), given.progress, given.notified, given.window_due) == (True, TENTH, 10, True, False)
    assert (gone.unlocked, gone.unlocked_at, gone.progress, gone.notified, gone.window_due) == (False, None, 10, False, False)
    assert (moved.unlocked, _day(moved.unlocked_at), moved.progress) == (True, FIRST, 1)
    assert (applied["players"], applied["taken"], applied["redated"]) == (1, 1, 1)
    # Neither the bell now, nor the check that follows.
    assert await check_all_achievements(db_session, alice) == []
    assert await db_session.scalar(select(func.count()).select_from(MKNotification)) == 0
    assert await db_session.scalar(select(func.count()).select_from(UserAchievement).where(UserAchievement.window_due.is_(True))) == 0


async def test_the_xp_goes_and_comes_to_its_day_and_the_rest_stays(db_session, players, backups):
    alice = players["alice"]
    before, former = await ledger_of(db_session, alice), (await _profile(db_session, alice)).xp
    plan = await plan_of(db_session, alice, as_of=datetime.now(UTC))
    await apply(db_session)
    rows = await ledger_of(db_session, alice)

    films = {
        completion_reference(done.item_id, done.id): _day(done.completed_at)
        for done in await db_session.scalars(select(PlaybackCompletion).order_by(PlaybackCompletion.id))
    }
    assert {reference: at for (action, reference), (xp, at) in rows.items() if action == "watch_movie"} == films
    assert rows[ACHIEVEMENT_XP_ACTION, "ach:secret_first_play"][1] == FIRST
    assert rows[ACHIEVEMENT_XP_ACTION, "ach:secret_first_play"][0] == 40  # what it is worth, without the bonus of that day
    assert rows[ACHIEVEMENT_XP_ACTION, "ach:movie_buff_1"] == (20, TENTH)
    assert (ACHIEVEMENT_XP_ACTION, "ach:movie_buff_5") not in rows
    others = {key: row for key, row in before.items() if key[0] not in ("watch_movie", ACHIEVEMENT_XP_ACTION)}
    assert len(others) == 5 and others.items() <= rows.items()

    profile = await _profile(db_session, alice)
    assert profile.xp == former + sum(xp for xp, _ in rows.values()) - sum(xp for xp, _ in before.values()) == plan.xp_after
    assert profile.level == level_from_xp(profile.xp) == plan.level_after


async def test_a_day_nobody_knows_and_a_run_that_is_over(db_session, players, backups):
    """Paid on the day of the recalculation; and the longest run explains, while the one of today shows."""
    alice, as_of = players["alice"], datetime.now(UTC)
    plan = await plan_of(db_session, alice, as_of=as_of)
    given = [replace(one, at=None) if one.achievement_id == "movie_buff_1" else one for one in plan.given]
    plan = replace(plan, given=tuple(given), taken=tuple(replace(one, found=12, today=3) for one in plan.taken))
    assert await write_player(db_session, plan, as_of, ADMIN)
    assert (await _trophy(db_session, alice, "movie_buff_1")).unlocked_at is None
    assert (await ledger_of(db_session, alice))[ACHIEVEMENT_XP_ACTION, "ach:movie_buff_1"] == (20, as_of)
    assert (await _trophy(db_session, alice, "movie_buff_5")).progress == 3


async def test_what_is_worn_of_a_trophy_that_goes_is_taken_off(db_session, players, backups):
    await apply(db_session)
    profile = await _profile(db_session, players["alice"])
    assert (profile.selected_title, profile.selected_badges) == (None, ["secret_first_play"])
    assert (await copy_of(db_session, players["alice"])).decorations == {
        "selected_title": [TITLE, None], "selected_badges": [["movie_buff_5", "secret_first_play"], ["secret_first_play"]],
    }


async def test_the_copy_has_all_that_was_there(db_session, players, backups):
    alice = players["alice"]
    before = await everything(db_session)
    await apply(db_session)
    copy = await copy_of(db_session, alice)

    rows = {row[0]: row for row in before["xp_ledger"]}
    assert len(copy.xp_removed) == 12  # ten films and two trophies
    for number, action, reference, xp, _ in copy.xp_removed:
        assert (number, alice, action, reference, xp) == tuple(rows[number][:5])
    assert {row[0] for row in copy.xp_added} == set(await db_session.scalars(select(XpLedger.id).where(XpLedger.id.not_in(rows))))
    assert copy.trophies["movie_buff_1"][0] is None
    assert copy.trophies["movie_buff_5"] == [
        {"unlocked": True, "unlocked_at": WON.isoformat(), "progress": 500, "notified": True, "window_due": False},
        {"unlocked": False, "unlocked_at": None, "progress": 10, "notified": False, "window_due": False},
    ]
    assert await copy_of(db_session, players["bob"]) is None


async def test_the_journal_says_who_asked_and_what_changed(db_session, players, backups):
    as_of = datetime.now(UTC)
    plan = await plan_all(db_session, as_of)
    applied = await apply(db_session, as_of)

    (overall,) = await journal(db_session, ACTION_DEBUG_FULL_RECALC)
    assert (overall.admin_user_id, overall.ip, overall.user_agent, overall.target_user_id) == (*ADMIN, None)
    assert overall.payload == {
        "as_of": as_of.isoformat(), "awaited_since": UPDATED.isoformat(), "broken": [], "plan": plan.fingerprint, "backup": ARCHIVE,
        "is_lifted": True, "players": 1, "gone": 0, "given": applied["given"], "redated": 1, "taken": 1, "spared": 0,
    }
    alice, bob = await journal(db_session, ACTION_DEBUG_FULL_RECALC_PLAYER)
    assert (alice.target_user_id, alice.payload["taken"], alice.payload["redated"]) == (players["alice"], {"movie_buff_5": "films"}, ["secret_first_play"])
    assert alice.payload["xp"][1] == (await _profile(db_session, players["alice"])).xp
    assert "last_traces" not in alice.payload
    assert (bob.target_user_id, bob.payload["not_reviewed"]) == (players["bob"], ["season_binge_1"]) and "xp" not in bob.payload


async def test_the_mark_goes_and_the_digests_with_it(db_session, players, backups):
    digest_cache.put(players["alice"], "2026-03-08", "fr", {"cached": True})
    applied = await apply(db_session)
    assert applied["is_lifted"] and not await is_awaited(db_session)
    # Still there, emptied: a migration run again does not set it anew.
    assert await db_session.scalar(select(func.count()).where(Setting.key == RECALC_AWAITED_KEY)) == 1
    assert digest_cache._digest_cache == {} and backups[0] == ["full_recalc"]


async def test_a_second_one_has_nothing_to_do_and_backs_nothing_up(db_session, players, backups):
    await apply(db_session)
    before = await everything(db_session)
    again = await apply(db_session)
    assert (again["players"], again["backup"], backups[0]) == (0, None, ["full_recalc"])
    # The first one can still be undone.
    assert await everything(db_session) == before and await copy_of(db_session, players["alice"])


async def test_a_first_one_that_finds_nothing_lifts_the_mark_all_the_same(db_session, backups):
    await two_players(db_session)
    await save_zone(db_session)
    await closed_portal(db_session)
    applied = await apply(db_session)
    assert (applied["players"], applied["backup"], applied["is_lifted"]) == (0, None, True)
    assert not await is_awaited(db_session) and backups[0] == []


async def test_the_floor_has_a_row_of_its_own(db_session, players, backups):
    alice = players["alice"]
    await db_session.execute(update(UserProfile).where(UserProfile.user_id == alice).values(xp=30, level=1))
    await db_session.commit()
    await apply(db_session)
    rows = await ledger_of(db_session, alice)
    (floor,) = [(xp, reference) for (action, reference), (xp, _) in rows.items() if action == FLOOR_ADJUSTMENT_ACTION]
    assert (await _profile(db_session, alice)).xp == 0 and floor[0] > 0 and floor[1].endswith(":full_recalc")
    assert FLOOR_ADJUSTMENT_ACTION in {row[1] for row in (await copy_of(db_session, alice)).xp_added}


async def test_what_the_admin_leaves_is_a_gift_from_then_on(db_session, players, backups):
    alice = players["alice"]
    await hold(db_session, alice, "serial_fan_1", WON)
    db_session.add(AdminAuditLog(target_user_id=alice, action=ACTION_DEBUG_ACHIEVEMENT_UNLOCKED, payload={"achievement_id": "serial_fan_1"}))
    await db_session.commit()
    applied = await apply(db_session, keep=[(alice, "movie_buff_5"), (alice, "movie_buff_2")])

    assert (applied["taken"], applied["spared"]) == (0, 1)
    assert (await _trophy(db_session, alice, "movie_buff_5")).unlocked and (await _trophy(db_session, alice, "serial_fan_1")).unlocked
    assert (await _profile(db_session, alice)).selected_title == TITLE
    _, gift = await journal(db_session, ACTION_DEBUG_ACHIEVEMENT_UNLOCKED)
    assert (gift.target_user_id, gift.admin_user_id, gift.payload) == (alice, ADMIN.admin_user_id, {"achievement_id": "movie_buff_5"})
    # Nor does another one take it back, were everything to be done again.
    await set_setting(db_session, RECALC_AWAITED_KEY, UPDATED.isoformat())
    assert said_of(await plan_of(db_session, alice), "movie_buff_5").reason == "gift"


async def test_the_xp_of_a_trophy_without_a_day_was_not_earned_yesterday(db_session, backups):
    ids = await two_players(db_session)
    alice, now = ids["alice"], datetime.now(UTC)
    for trophy_id, at in (("movie_buff_1", None), ("movie_buff_2", now - DAY)):
        await hold(db_session, alice, trophy_id, at, xp=50)
    await db_session.execute(update(XpLedger).values(created_at=now - DAY))
    await db_session.commit()
    assert await xp_yesterday(db_session, alice, now=now, zone=UTC) == 50
