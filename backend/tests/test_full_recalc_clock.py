"""The clock and the pauses of the day a trophy was won, that may not be those of today."""
from datetime import datetime, timedelta

import pytest
from sqlalchemy import update

from constants.full_recalc import KeptBecause, TakenBecause
from models.playback_stats import PlaybackSession
from models.portal.audit import AdminAuditLog
from services.backup.restore import restore_json_backup
from services.instance_time import INSTANCE_TIMEZONE_KEY
from services.portal.admin_users_constants import ACTION_SYSTEM_TIMEZONE_CHANGED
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
