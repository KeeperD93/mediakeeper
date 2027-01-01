"""The clock and the pauses of the day a trophy was won, that may not be those of today."""
from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import update

from constants.full_recalc import KeptBecause, TakenBecause
from models.playback_stats import PlaybackSession
from models.portal.audit import AdminAuditLog
from services.backup.restore import restore_json_backup
from services.instance_time import INSTANCE_TIMEZONE_KEY
from services.portal.admin_users_constants import ACTION_SYSTEM_TIMEZONE_CHANGED
from services.portal.streak_pauses import STREAK_PAUSES_KEY, add_detected_pauses
from services.portal.zone_correction import load_zone_saved_at
from services.settings import set_setting
from tests._full_recalc_helpers import (
    DAY,
    HOUR,
    WON,
    hold,
    plan_of,
    two_players,
    user_of,
)
from tests._full_recalc_helpers import said_of as _of
from tests._portal_profile_helpers import (
    PORTAL_COOKIE,
    make_portal_user,
    portal_token,
)
from tests._trophy_loss_helpers import NOON, watch
from tests._zone_correction_helpers import save_zone


@pytest.fixture
async def players(db_session) -> dict[str, int]:
    return await two_players(db_session)


async def _change_zone(db, was: str, to: str, at: datetime) -> None:
    """As the settings page does."""
    await set_setting(db, INSTANCE_TIMEZONE_KEY, to, commit=False)
    db.add(AdminAuditLog(action=ACTION_SYSTEM_TIMEZONE_CHANGED, payload={"from": was, "to": to}, created_at=at))
    await db.commit()


async def test_a_zone_changed_twice_takes_nothing_back(db_session, players):
    """A film begun at two in the morning in Los Angeles is one of ten in the morning in Madrid."""
    alice = players["alice"]
    await watch(db_session, await user_of(db_session, "alice"), 0)
    await save_zone(db_session, "America/Los_Angeles", saved_at=NOON - 90 * DAY)
    await db_session.execute(update(PlaybackSession).values(started_at=NOON - 3 * HOUR, completed_at=NOON))
    await hold(db_session, alice, "all_nighter_1", WON)
    assert _of(await plan_of(db_session, alice), "all_nighter_1") is None

    await _change_zone(db_session, "America/Los_Angeles", "Europe/Paris", WON + DAY)
    await _change_zone(db_session, "Europe/Paris", "Europe/Madrid", WON + 2 * DAY)

    assert await load_zone_saved_at(db_session) == NOON - 90 * DAY
    assert _of(await plan_of(db_session, alice), "all_nighter_1").reason is KeptBecause.WON_ON_ANOTHER_CLOCK


async def test_a_zone_left_and_taken_again_casts_no_doubt(db_session, players):
    """A wrong click, put right five minutes later: the clock is the one it was won on."""
    alice = players["alice"]
    await watch(db_session, await user_of(db_session, "alice"), 0)  # at noon
    await save_zone(db_session, "Europe/Paris", saved_at=NOON - 90 * DAY)
    await hold(db_session, alice, "all_nighter_1", WON)
    await _change_zone(db_session, "Europe/Paris", "Asia/Tokyo", WON + DAY)
    await _change_zone(db_session, "Asia/Tokyo", "Europe/Paris", WON + DAY + timedelta(minutes=5))
    assert _of(await plan_of(db_session, alice), "all_nighter_1").reason is TakenBecause.NIGHTS


async def test_a_trophy_won_in_a_zone_a_backup_had_brought_stays(db_session, players):
    """Put right since: the journal only tells of the one that was left."""
    alice = players["alice"]
    await watch(db_session, await user_of(db_session, "alice"), 0)
    await save_zone(db_session, "Europe/Paris", saved_at=NOON - 90 * DAY)
    await hold(db_session, alice, "all_nighter_1", WON)
    await _change_zone(db_session, "Asia/Tokyo", "Europe/Paris", WON + DAY)
    assert _of(await plan_of(db_session, alice), "all_nighter_1").reason is KeptBecause.WON_ON_ANOTHER_CLOCK


@pytest.mark.parametrize("and_then", [(), ("Europe/Madrid", "Asia/Tokyo")], ids=["it is there still", "left, and taken again"])
async def test_a_zone_a_backup_brought_takes_nothing_back(db_session, players, and_then):
    """Restoring the settings writes no line of it: the next change alone tells that it was there."""
    alice = players["alice"]
    await watch(db_session, await user_of(db_session, "alice"), 0)
    night = NOON - 11 * HOUR
    await db_session.execute(update(PlaybackSession).values(started_at=night, completed_at=night + HOUR, ended_at=night + HOUR))
    await save_zone(db_session, "Europe/Paris", saved_at=NOON - 90 * DAY)
    await hold(db_session, alice, "all_nighter_1", WON)
    assert _of(await plan_of(db_session, alice), "all_nighter_1") is None
    assert (await restore_json_backup(db_session, {INSTANCE_TIMEZONE_KEY: "Asia/Tokyo"}))["settings"] == "ok"
    was = "Asia/Tokyo"
    for n, to in enumerate(and_then, 1):
        await _change_zone(db_session, was, to, WON + n * DAY)
        was = to
    assert _of(await plan_of(db_session, alice), "all_nighter_1").reason is KeptBecause.WON_ON_ANOTHER_CLOCK


@pytest.mark.parametrize("why", ["taken away", "found by itself, taken away", "lost with a restored backup"])
async def test_a_pause_that_is_no_more_breaks_no_run(client, db_session, players, why):
    """The server was down for a day: the page of the pauses says that what was won through one is not taken back."""
    alice, day, url = players["alice"], date(2026, 3, 12), "/api/portal/admin/streak-pauses"
    await make_portal_user(db_session, username="root", role="admin")
    client.cookies.set(PORTAL_COOKIE, portal_token("root"))
    await watch(db_session, await user_of(db_session, "alice"), 0, 1, 3)
    await hold(db_session, alice, "regular_1", WON)
    assert _of(await plan_of(db_session, alice), "regular_1").reason is TakenBecause.RUN_OF_DAYS
    if why.startswith("found"):
        await add_detected_pauses(db_session, [day])
        await db_session.commit()
    else:
        assert (await client.post(url, json={"start": day.isoformat(), "end": day.isoformat()})).status_code == 200
    assert _of(await plan_of(db_session, alice), "regular_1").reason is KeptBecause.MAY_HAVE_COUNTED

    if "backup" in why:
        await set_setting(db_session, STREAK_PAUSES_KEY, "")
    else:
        assert (await client.delete(f"{url}/{day}")).json() == {"pauses": []}
    assert _of(await plan_of(db_session, alice), "regular_1").reason is KeptBecause.MAY_HAVE_COUNTED
