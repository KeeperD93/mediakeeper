"""Whoever a recalculation of everybody's XP brings into the top three of the month hears nothing of it: they did nothing."""
import json
from datetime import UTC, datetime

import pytest
from sqlalchemy import select, update

from constants.notifications import (
    LEADERBOARD_TOP3_UNTOLD_SETTING,
    NOTIF_LEADERBOARD_TOP3,
)
from models.portal.event import MKNotification
from models.portal.xp_ledger import XpLedger
from services.backup.restore import SETTINGS_KEPT_ON_RESTORE
from services.portal.progress_notifications import (
    announce_top3_entries,
    nobody_told_of_the_top3,
)
from services.settings import get_setting, set_setting
from tests._portal_profile_helpers import make_portal_user

NAMES = ("alice", "bob", "carol", "dave")


@pytest.fixture
async def players(db_session) -> dict[str, int]:
    """In that order this month."""
    ids = {name: (await make_portal_user(db_session, username=name))[0].id for name in NAMES}
    now = datetime.now(UTC)
    db_session.add_all(
        XpLedger(user_id=ids[name], action="request_created", reference=name, xp=400 - 100 * rank, created_at=now) for rank, name in enumerate(NAMES)
    )
    await db_session.commit()
    return ids


async def _worth(db, user_id: int, xp: int) -> None:
    await db.execute(update(XpLedger).where(XpLedger.user_id == user_id).values(xp=xp))


async def _told(db) -> set[int]:
    return set(await db.scalars(select(MKNotification.user_id).where(MKNotification.type == NOTIF_LEADERBOARD_TOP3)))


async def test_who_was_there_before_hears_it_and_who_came_with_it_does_not(db_session, players):
    async with nobody_told_of_the_top3(db_session):
        await _worth(db_session, players["dave"], 1000)
        await _worth(db_session, players["carol"], 10)
    await db_session.commit()

    assert await announce_top3_entries(db_session) == 2
    assert await _told(db_session) == {players["alice"], players["bob"]}
    # Nor later in the month, that they climb or not.
    await _worth(db_session, players["dave"], 5000)
    assert await announce_top3_entries(db_session) == 0


async def test_two_in_a_month_add_up(db_session, players):
    for name in ("dave", "carol"):
        async with nobody_told_of_the_top3(db_session):
            for other in NAMES:
                await _worth(db_session, players[other], 1000 if other == name else 0 if other in ("dave", "carol") else 500)
    kept = json.loads(await get_setting(db_session, LEADERBOARD_TOP3_UNTOLD_SETTING))
    assert kept == {"month": f"{datetime.now(UTC):%Y-%m}", "members": sorted([players["dave"], players["carol"]])}


async def test_the_month_after_they_hear_it_like_anybody(db_session, players):
    await set_setting(db_session, LEADERBOARD_TOP3_UNTOLD_SETTING, json.dumps({"month": "2026-01", "members": [players["alice"]]}))
    assert await announce_top3_entries(db_session) == 3
    async with nobody_told_of_the_top3(db_session):
        await _worth(db_session, players["dave"], 1000)
    assert json.loads(await get_setting(db_session, LEADERBOARD_TOP3_UNTOLD_SETTING))["members"] == [players["dave"]]


async def test_when_nobody_comes_in_nothing_is_kept(db_session, players):
    async with nobody_told_of_the_top3(db_session):
        await _worth(db_session, players["alice"], 250)
    assert await get_setting(db_session, LEADERBOARD_TOP3_UNTOLD_SETTING) == ""


async def test_what_was_not_committed_was_not_said(db_session, players):
    async with nobody_told_of_the_top3(db_session):
        await _worth(db_session, players["dave"], 1000)
    await db_session.rollback()
    assert await announce_top3_entries(db_session) == 3 and players["dave"] not in await _told(db_session)


def test_a_restored_backup_does_not_have_them_told():
    assert LEADERBOARD_TOP3_UNTOLD_SETTING in SETTINGS_KEPT_ON_RESTORE
