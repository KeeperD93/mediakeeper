"""The history of another tool, imported: what it proves waits to be given, or dated anew, and it takes nothing from
anybody, on a new installation as on one recalculated already (fictitious data)."""
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select

from constants.full_recalc import (
    HISTORY_IMPORTED_KEY,
    RECALCULATION_AWAITED,
    KeptBecause,
)
from core.datetimes import to_utc
from models.portal.removed_title import RemovedTitle
from services.backup.restore import SETTINGS_KEPT_ON_RESTORE
from services.portal.achievements import check_all_achievements, seed_achievements
from services.portal.full_recalc import plan_all
from services.portal.recalc_awaited import is_recalculation_awaited
from services.settings import get_setting, set_setting
from services.stats_aggregator import give_lengths_of_gone_films
from services.stats_import import import_jellystats_backup, purge_jellystats_import
from tests._full_recalc_apply_helpers import (
    a_past_to_put_right,
    apply,
    closed_portal,
    is_awaited,
    planned_here,
    trophy_of,
    undo,
    with_backups,
)
from tests._full_recalc_helpers import (
    WON,
    hold,
    plan_of,
    said_of,
    there_since,
    updated,
)
from tests._full_recalc_job_helpers import ROUTE, signed_in
from tests._portal_profile_helpers import make_portal_user
from tests._zone_correction_helpers import (
    EARLY,
    SIMULATE,
    ZONE_SAVED_AT,
    alice_with_early_bird,
    freeze,
    save_zone,
    unlocked,
)

RECHECK = "/api/portal/admin/debug/recheck-all-achievements"
# Ten films, one a day: the first tier of the films, on the tenth.
BEGAN, TENTH = datetime(2025, 1, 1, 20, tzinfo=UTC), datetime(2025, 1, 10, 22, tzinfo=UTC)


async def _import(db, name: str = "alice", films: range = range(10)) -> int:
    """Films that left the library since, whose length only TMDB tells: it comes with the next pass over the library."""
    report = await import_jellystats_backup(db, {"jf_playback_activity": [{
        "Id": f"{name}-{n}", "UserId": f"emby-{name}", "UserName": name, "NowPlayingItemId": f"old-film-{n}", "NowPlayingItemName": f"Test Movie {n}",
        "PlaybackDuration": 2 * 3600, "ActivityDateInserted": (BEGAN + timedelta(days=n, hours=2)).isoformat(),
    } for n in films]})
    if not await db.scalar(select(func.count()).select_from(RemovedTitle)):
        db.add_all([
            RemovedTitle(
                emby_item_id=f"old-film-{n}", tmdb_id=100 + n, media_type="movie", title=f"Test Movie {n}", production_year=1999, runtime_minutes=120,
            ) for n in range(10)
        ])
        await db.commit()
    await give_lengths_of_gone_films(db)
    return report["playback_imported"]


@pytest.fixture
def backups(db_session, monkeypatch) -> None:
    planned_here(monkeypatch, db_session)
    with_backups(monkeypatch)


@pytest.fixture
async def new_here(db_session, backups) -> int:
    """Alice, on a new installation: no update to wait for. She holds a tier that her history does not prove."""
    await seed_achievements(db_session)
    alice = (await make_portal_user(db_session, username="alice"))[0].id
    await there_since(db_session)
    await save_zone(db_session, saved_at=WON - timedelta(days=30))
    await hold(db_session, alice, "movie_buff_5", WON)
    return alice


async def _told_late(db, user_id: int) -> datetime:
    """The portal is open: the check that follows gives what the import proves, on the day of today."""
    await check_all_achievements(db, user_id)
    db.expire_all()
    won_at = to_utc((await trophy_of(db, user_id, "movie_buff_1")).unlocked_at)
    assert datetime.now(UTC) - won_at < timedelta(minutes=1)
    return won_at


async def test_on_a_new_installation_it_dates_and_takes_nothing(db_session, new_here):
    assert await _import(db_session) == 10 and await is_recalculation_awaited(db_session)
    await _told_late(db_session, new_here)
    plan = await plan_of(db_session, new_here, as_of=datetime.now(UTC))
    assert plan.taken == () and said_of(plan, "movie_buff_5").reason is KeptBecause.WON_WITH_THESE_RULES
    assert said_of(plan, "movie_buff_1").at == TENTH

    await closed_portal(db_session)
    await apply(db_session)
    assert to_utc((await trophy_of(db_session, new_here, "movie_buff_1")).unlocked_at) == TENTH
    assert (await trophy_of(db_session, new_here, "movie_buff_5")).unlocked
    assert not await is_recalculation_awaited(db_session)
    # Another finds nothing, and takes nothing back either.
    (again,) = (await plan_all(db_session)).players
    assert again.is_empty


async def test_before_any_check_it_gives_them_on_their_day(db_session, new_here):
    await _import(db_session)
    plan = await plan_of(db_session, new_here, as_of=datetime.now(UTC))
    assert said_of(plan, "movie_buff_1").at == TENTH and plan.taken == ()


async def test_once_everything_was_recalculated_it_dates_and_takes_nothing(db_session, backups):
    """What the first one left alone stays so, and what a check gave late since is dated anew."""
    alice, bob = (await a_past_to_put_right(db_session)).values()
    await apply(db_session)
    await hold(db_session, bob, "movie_buff_2", WON)
    await _import(db_session, "bob")
    assert not await is_awaited(db_session) and await is_recalculation_awaited(db_session)
    await closed_portal(db_session, False)
    await _told_late(db_session, bob)

    plan = await plan_all(db_session)
    theirs = {one.user_id: one for one in plan.players}
    assert theirs[alice].is_empty and theirs[bob].taken == ()
    assert said_of(theirs[bob], "movie_buff_1").at == TENTH
    assert said_of(theirs[bob], "movie_buff_2").reason is KeptBecause.ALREADY_RECALCULATED

    await closed_portal(db_session)
    applied = await apply(db_session)
    assert (applied["redated"] > 0, applied["taken"], applied["is_lifted"]) == (True, 0, False)
    assert not await is_recalculation_awaited(db_session)
    undone = await undo(db_session, applied)
    # It is awaited again, for the import alone: the update was seen to by the first.
    assert undone["is_awaited"] and await is_recalculation_awaited(db_session) and not await is_awaited(db_session)


async def test_before_the_first_recalculation_the_update_still_takes_back(db_session, backups):
    alice = (await a_past_to_put_right(db_session))["alice"]
    await _import(db_session)
    applied = await apply(db_session)
    assert (applied["taken"], applied["is_lifted"]) == (1, True) and not (await trophy_of(db_session, alice, "movie_buff_5")).unlocked
    assert not await is_recalculation_awaited(db_session)
    await undo(db_session, applied)
    assert await is_awaited(db_session) and await get_setting(db_session, HISTORY_IMPORTED_KEY)


async def test_the_first_import_stands_until_a_recalculation_or_until_nothing_is_left_of_it(db_session, new_here):
    await _import(db_session, films=range(5))
    first = await get_setting(db_session, HISTORY_IMPORTED_KEY)
    assert await _import(db_session, films=range(5, 10)) == 5
    assert await get_setting(db_session, HISTORY_IMPORTED_KEY) == first
    await purge_jellystats_import(db_session)
    assert not await is_recalculation_awaited(db_session)


async def test_an_import_that_brings_nothing_asks_for_nothing(db_session, new_here):
    await _import(db_session)
    await set_setting(db_session, HISTORY_IMPORTED_KEY, "")
    assert await _import(db_session) == 0 and not await is_recalculation_awaited(db_session)


async def test_the_other_list_of_the_tool_is_a_history_as_well(db_session, new_here):
    """That of its plugin, when the tool had watched nothing itself."""
    report = await import_jellystats_backup(db_session, {"jf_playback_reporting_plugin_data": [{
        "rowid": 1, "DateCreated": BEGAN.isoformat(), "UserId": "emby-alice", "ItemId": "old-film-1", "ItemType": "Movie", "ItemName": "Test Movie 1",
        "PlayDuration": 2 * 3600,
    }]})
    assert (report["playback_imported"], report["plugin_imported"]) == (0, 1)
    assert await is_recalculation_awaited(db_session)


async def test_with_the_portal_closed_the_checks_wait_for_it(db_session, new_here):
    await _import(db_session)
    await closed_portal(db_session)
    assert await check_all_achievements(db_session, new_here) == []
    assert await trophy_of(db_session, new_here, "movie_buff_1") is None


async def test_everybody_is_not_checked_at_once_while_one_is_awaited(client, db_session, new_here):
    await signed_in(client, db_session)
    await _import(db_session)
    status = (await client.get(ROUTE)).json()
    assert status["imported_since"] and status["awaited_since"] is None
    refused = await client.post(RECHECK, json={})
    assert (refused.status_code, refused.json()["detail"]) == (409, RECALCULATION_AWAITED)
    assert await trophy_of(db_session, new_here, "movie_buff_1") is None
    await set_setting(db_session, HISTORY_IMPORTED_KEY, "")
    assert (await client.post(RECHECK, json={})).status_code == 200


async def test_a_backup_from_elsewhere_does_not_change_what_is_awaited():
    assert HISTORY_IMPORTED_KEY in SETTINGS_KEPT_ON_RESTORE


async def test_the_correction_of_the_clock_finds_nothing_after_it(client, db_session, monkeypatch, backups):
    """Won at dawn by the clock of Greenwich, before the zone was told: the recalculation takes it back itself."""
    freeze(monkeypatch)
    alice = await alice_with_early_bird(client, db_session)
    await updated(db_session, at=ZONE_SAVED_AT + timedelta(days=1))
    await closed_portal(db_session)
    assert (await client.get(SIMULATE)).json()["removed_total"] == 1
    await apply(db_session)
    assert EARLY not in await unlocked(db_session, alice)
    assert (await client.get(SIMULATE)).json()["removed_total"] == 0
