"""What happened between the day a trophy was won and the recalculation takes nothing back by itself."""
import json
from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select, update

from constants.full_recalc import KeptBecause, TakenBecause
from models.playback_stats import PlaybackSession
from models.portal.audit import AdminAuditLog
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.profile import UserProfile
from models.user import User
from services.portal.achievement_defs import ACHIEVEMENT_DEFS
from services.portal.admin_debug import admin_unlock_achievement
from services.portal.admin_users_constants import ACTION_USER_PLAYS_ERASED
from services.portal.admin_users_links import link_emby_accounts
from services.portal.full_recalc import plan_all
from services.portal.trophy_rules import COMPETITOR_POSITIONS
from services.portal.xp import level_floor_xp
from services.settings import set_setting
from services.stats import delete_user_stats
from tests._full_recalc_helpers import (
    DAY,
    HOUR,
    NOW,
    UPDATED,
    WON,
    earn,
    erase_account,
    hold,
    plan_of,
    two_players,
    user_of,
)
from tests._full_recalc_helpers import said_of as _of
from tests._portal_profile_helpers import make_portal_user
from tests._trophy_loss_helpers import watch


@pytest.fixture
async def players(db_session) -> dict[str, int]:
    return await two_players(db_session)


async def test_a_member_linked_to_another_account_keeps_what_the_former_one_gave(db_session, players, monkeypatch):
    """Ten films of an import, that no XP tells of, under a name that is not the one of the account."""
    alice = players["alice"]
    await watch(db_session, await user_of(db_session, "alice"), *range(10), to_the_end=False)
    await db_session.execute(update(PlaybackSession).values(
        user_name="Alice D.", session_key="js_" + PlaybackSession.session_key, runtime_ticks=36_000_000_000, duration_ticks=36_000_000_000,
    ))
    await hold(db_session, alice, "movie_buff_1", WON)
    assert _of(await plan_of(db_session, alice), "movie_buff_1") is None

    known = [{"Id": "emby-new", "Name": "Alice again"}, {"Id": "emby-alice", "Name": "Alice D."}]
    monkeypatch.setattr("services.portal.admin_users_links.list_emby_users", AsyncMock(return_value=known))
    profile_id = await db_session.scalar(select(UserProfile.id).where(UserProfile.user_id == alice))
    assert (await link_emby_accounts(db_session, [(profile_id, "emby-new")], admin_user_id=None))["linked"] == 1

    assert _of(await plan_of(db_session, alice), "movie_buff_1").reason is KeptBecause.PLAYS_ERASED

    # Put right: she has them back, and nothing is in doubt any more.
    assert (await link_emby_accounts(db_session, [(profile_id, "emby-alice")], admin_user_id=None))["linked"] == 1
    await hold(db_session, alice, "movie_buff_2", WON)
    plan = await plan_of(db_session, alice)
    assert (_of(plan, "movie_buff_1"), _of(plan, "movie_buff_2").reason) == (None, TakenBecause.FILMS)


async def _erased(db, user_id: int, at: datetime) -> None:
    db.add(AdminAuditLog(action=ACTION_USER_PLAYS_ERASED, target_user_id=user_id, payload={"plays": 1}, created_at=at))
    await db.commit()


async def _together(db, **bob) -> None:
    """Alice and Bob watch the same film for an hour, the day before the trophy: it has just come, and she is the first
    to finish it. No XP tells of it."""
    db.add(EmbyTmdbIndex(
        emby_item_id="film-1", tmdb_id=1, media_type="movie", title="Test Movie", production_year=2026, date_created=WON - 2 * DAY, enriched_at=WON,
    ))
    for name, fields in (("alice", {"completed_at": WON - DAY + HOUR}), ("bob", bob)):
        db.add(PlaybackSession(**{
            "session_key": f"{name}-1", "user_id": f"emby-{name}", "user_name": name, "item_id": "film-1", "item_name": "Test Movie", "item_type": "Movie",
            "started_at": WON - DAY, "last_seen_at": WON - DAY + HOUR, "ended_at": WON - DAY + HOUR, "watched_seconds": 3600, "measured": True,
            "is_active": False, "duration_ticks": 72_000_000_000, **fields,
        }))
    await db.commit()


@pytest.mark.parametrize("whose", ["emby-alice", "emby-bob"])
async def test_who_came_first_stays_first_when_either_loses_their_plays(db_session, players, whose):
    """Somebody else has to watch: Bob did."""
    await _together(db_session)
    await hold(db_session, players["alice"], "secret_pilot", WON)
    assert _of(await plan_of(db_session, players["alice"]), "secret_pilot") is None
    for name in ("alice", "bob"):  # the last one tells, whoever it is of
        await _erased(db_session, players[name], WON - DAY)

    await delete_user_stats(db_session, whose)

    assert _of(await plan_of(db_session, players["alice"]), "secret_pilot").reason is KeptBecause.PLAYS_ERASED


async def test_the_plays_of_somebody_who_left_cast_their_doubt_once_erased(db_session, players):
    """Bob had his account erased, then the administrator his statistics: he had been there all the same."""
    await _together(db_session)
    await hold(db_session, players["alice"], "secret_pilot", WON)
    await hold(db_session, players["alice"], "movie_buff_1", WON)
    await erase_account(db_session, players["bob"])
    assert _of(await plan_of(db_session, players["alice"]), "secret_pilot") is None

    await delete_user_stats(db_session, "emby-bob")

    plan = await plan_of(db_session, players["alice"])
    assert (_of(plan, "secret_pilot").reason, _of(plan, "movie_buff_1").reason) == (KeptBecause.PLAYS_ERASED, TakenBecause.FILMS)


@pytest.mark.parametrize("since", ["erased", "erased for Bob", "left out", "Bob paused once she had left"])
async def test_an_exploit_won_since_the_measure_stays_whatever_came_after(db_session, players, since):
    await _together(db_session)
    await hold(db_session, players["alice"], "secret_sync", WON)
    assert _of(await plan_of(db_session, players["alice"]), "secret_sync") is None
    if since.startswith("erased"):
        await delete_user_stats(db_session, "emby-bob" if "Bob" in since else "emby-alice")
    elif since == "left out":
        await _leave_out(db_session, "Test Movie")
    else:
        await db_session.execute(update(PlaybackSession).where(PlaybackSession.user_name == "bob").values(ended_at=WON - DAY + 3 * HOUR))
        await db_session.commit()
    assert _of(await plan_of(db_session, players["alice"]), "secret_sync").reason is KeptBecause.WON_SINCE_THE_MEASURE


async def test_an_exploit_won_before_anything_was_measured_goes_all_the_same(db_session, players):
    """And comes back to whoever has earned it since: the day it was, whatever was erased in between."""
    await _together(db_session)
    await watch(db_session, await user_of(db_session, "alice"), -90)
    await db_session.execute(update(PlaybackSession).where(PlaybackSession.item_id != "film-1").values(measured=False))
    await hold(db_session, players["alice"], "secret_sync", WON - 30 * DAY)
    assert _of(await plan_of(db_session, players["alice"]), "secret_sync").at == WON - DAY + HOUR
    await delete_user_stats(db_session, "emby-bob")
    assert _of(await plan_of(db_session, players["alice"]), "secret_sync").reason is TakenBecause.BEFORE_THE_MEASURE


async def _leave_out(db, *names: str) -> None:
    await set_setting(db, "stats.exclusions", json.dumps([{"mode": "exact", "value": name} for name in names]))


async def test_a_title_left_out_since_takes_no_first_place_away(db_session, players):
    """Out of the statistics of Alice, and of those of Bob who watched it with her."""
    await _together(db_session)
    await hold(db_session, players["alice"], "secret_pilot", WON)
    await _leave_out(db_session, "Test Movie")
    assert _of(await plan_of(db_session, players["alice"]), "secret_pilot").reason is KeptBecause.MAY_HAVE_COUNTED


async def test_a_title_left_out_all_along_comes_before_nobody(db_session, players):
    """Bob had been before an intro whose id went to the film: that counted for nobody. The film was left out since."""
    before = WON - 90 * DAY
    await _together(db_session, item_name="Test Intro", started_at=before, ended_at=before + HOUR, completed_at=before + HOUR)
    await watch(db_session, await user_of(db_session, "bob"), -50, item="other")
    await db_session.execute(update(PlaybackSession).where(PlaybackSession.item_id == "other").values(item_name="Other Movie"))
    await _leave_out(db_session, "Test Intro")
    await hold(db_session, players["alice"], "secret_pilot", WON)
    assert _of(await plan_of(db_session, players["alice"]), "secret_pilot") is None
    await _leave_out(db_session, "Test Intro", "Test Movie")
    assert _of(await plan_of(db_session, players["alice"]), "secret_pilot").reason is KeptBecause.MAY_HAVE_COUNTED


@pytest.mark.parametrize("why", ["a play lost", "a gift", "without a date"])
async def test_no_tier_goes_from_under_one_that_stays(db_session, players, why):
    """Three films left, of the fifty the third asked for: the doubt is on what came after the first alone."""
    alice = players["alice"]
    await watch(db_session, await user_of(db_session, "alice"), *range(3))
    await hold(db_session, alice, "movie_buff_1", WON - 60 * DAY)
    await hold(db_session, alice, "movie_buff_2", WON - 50 * DAY)
    if why == "a gift":
        await admin_unlock_achievement(db_session, alice, "movie_buff_3")
    else:
        await hold(db_session, alice, "movie_buff_3", WON if why == "a play lost" else None)
    if why == "a play lost":
        await earn(db_session, alice, "watch_movie", "gone:c99", 40, WON - 2 * DAY)
        await db_session.commit()
    plan = await plan_of(db_session, alice)
    assert plan.taken == ()
    assert [_of(plan, f"movie_buff_{n}").reason for n in (1, 2)] == [KeptBecause.A_HIGHER_TIER_STAYS] * 2
    # What stands above goes on its own, and takes nothing along.
    await hold(db_session, alice, "movie_buff_4", WON - 40 * DAY)
    assert [one.achievement_id for one in (await plan_of(db_session, alice)).taken] == ["movie_buff_4"]


async def test_a_rival_back_in_the_ranking_takes_no_podium_along(db_session, players):
    """Private when Alice came first every month, public since: nothing keeps when."""
    alice, bob = players["alice"], players["bob"]
    carol = (await make_portal_user(db_session, username="carol"))[0].id
    for month in range(1, 13):
        at = datetime(2025, month, 15, tzinfo=UTC)
        for user_id, xp in ((alice, 40), (bob, 100), (carol, 10)):
            await earn(db_session, user_id, "daily_login", f"{user_id}-{month}", xp, at)
    held = [d["id"] for d in ACHIEVEMENT_DEFS if d["condition_type"] in COMPETITOR_POSITIONS]
    for trophy_id in (*held, "secret_king"):
        await hold(db_session, alice, trophy_id, WON)
    first_of_all = UserProfile.user_id == bob
    await db_session.execute(update(UserProfile).where(first_of_all).values(is_public=False))
    await db_session.commit()
    before = await plan_of(db_session, alice)
    assert before.taken == () and {one.achievement_id for one in before.kept}.isdisjoint((*held, "secret_king"))

    await db_session.execute(update(UserProfile).where(first_of_all).values(is_public=True))
    await db_session.commit()

    plan = await plan_of(db_session, alice)
    assert plan.taken == () and _of(plan, "competitor_4").reason is KeptBecause.RANKING_CHANGED_SINCE


@pytest.mark.parametrize("fate", ["switched off", "deleted"])
async def test_an_account_switched_off_is_recalculated_and_a_deleted_one_is_not(db_session, players, fate):
    """Its watch XP either, nor what it is owed: it waits in the bin."""
    alice, bob = players["alice"], players["bob"]
    await watch(db_session, await user_of(db_session, "bob"), *range(10), reference="{item}:{day}")
    away = {"deleted_at": UPDATED} if fate == "deleted" else {}
    await db_session.execute(update(UserProfile).where(UserProfile.user_id == bob).values(account_active=False, **away))
    await db_session.execute(update(User).where(User.id == bob).values(is_active=False))
    await db_session.commit()
    plan = await plan_all(db_session, NOW)
    assert plan.failed == () and [one.user_id for one in plan.players] == ([alice] if fate == "deleted" else [alice, bob])
    assert all(one.given and one.watch.changed for one in plan.players if one.user_id == bob)


@pytest.mark.parametrize("reference", ["{item}:c{id}", "{item}:{day}", "{item}"])
async def test_a_level_that_titles_left_out_since_had_made_stays(db_session, players, reference):
    """Their XP goes, whatever rule had paid it."""
    alice = players["alice"]
    await watch(db_session, await user_of(db_session, "alice"), *range(3), reference=reference)
    await db_session.execute(update(UserProfile).where(UserProfile.user_id == alice).values(xp=120))
    await earn(db_session, alice, "daily_login", "2026-01-01", level_floor_xp(5) - 120, WON - 90 * DAY)
    await hold(db_session, alice, "veteran_1", WON)
    await _leave_out(db_session, "Another Movie")
    assert _of(await plan_of(db_session, alice), "veteran_1").reason is TakenBecause.LEVEL  # watched beside others, those three pay nothing today
    await _leave_out(db_session, "Test Movie")
    assert _of(await plan_of(db_session, alice), "veteran_1").reason is KeptBecause.MAY_HAVE_COUNTED
    # They would not have made this one: a trophy won by mistake did, and goes.
    await hold(db_session, alice, "collector_6", WON, xp=level_floor_xp(15))
    await hold(db_session, alice, "veteran_2", WON)
    plan = await plan_of(db_session, alice)
    assert (_of(plan, "collector_6").reason, _of(plan, "veteran_2").reason) == (TakenBecause.TROPHIES_LEFT, TakenBecause.LEVEL)
