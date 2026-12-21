"""The ledger sum stays equal to the profile's XP when the 0 floor plays.

A profile cannot fall below 0, so a removal can take less from it than the
ledger rows it deletes. Every tool that deletes rows records the gap, or the
player sheet reads a total nobody ever had.
"""
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.portal.achievement import Achievement, UserAchievement
from models.portal.audit import AdminAuditLog
from models.portal.profile import UserProfile
from models.portal.xp_ledger import XpLedger
from models.user import User
from services.backup.create import BackupResult
from services.portal.admin_debug import admin_grant_xp, admin_reset_achievement_for_all
from services.portal.admin_users_constants import ACTION_DEBUG_WATCH_XP_RECALC_PLAYER
from services.portal.watch_xp_recalc._plan import LedgerRow, PlayerPlan
from services.portal.watch_xp_recalc._run import _write_player
from services.portal.xp import FLOOR_ADJUSTMENT_ACTION, record_floor_adjustment
from services.portal.zone_correction import _run as _zone_run
from tests._zone_correction_helpers import (
    APPLY,
    ARCHIVE,
    alice_with_early_bird,
    confirmation,
    freeze,
    profile_of,
)

pytestmark = pytest.mark.asyncio

TROPHY = "test-trophy"


async def _player(db: AsyncSession, name: str, xp: int) -> UserProfile:
    user = User(username=name, hashed_password="x", is_active=True)
    db.add(user)
    await db.commit()
    profile = UserProfile(
        user_id=user.id, display_name=name, role="viewer", account_active=True,
        source="emby", emby_user_id=f"emby-{name}", xp=xp,
    )
    db.add(profile)
    await db.commit()
    await db.refresh(profile)
    return profile


async def _ledger_sum(db: AsyncSession, user_id: int) -> int:
    return await db.scalar(
        select(func.coalesce(func.sum(XpLedger.xp), 0)).where(XpLedger.user_id == user_id)
    )


async def _trophy_then_admin_removal(
    db: AsyncSession, name: str, *, reward: int, removed: int,
) -> UserProfile:
    """A player who unlocked the trophy, then had XP taken away by an admin.

    Profile and ledger agree at the end of this setup, as they do in production;
    the trophy row alone is now worth more than the profile holds, which is the
    case the floor hits on the reset.
    """
    profile = await _player(db, name, reward)
    db.add(Achievement(
        id=TROPHY, category="watching", name_key="k", description_key="d", icon="Film",
        condition_type="watch_movies",
    ))
    db.add(UserAchievement(user_id=profile.user_id, achievement_id=TROPHY, unlocked=True))
    db.add(XpLedger(
        user_id=profile.user_id, action="achievement_unlocked",
        reference=f"ach:{TROPHY}", xp=reward,
    ))
    await db.commit()
    await admin_grant_xp(db, profile.user_id, -removed, note="test")
    await db.refresh(profile)
    assert (profile.xp, await _ledger_sum(db, profile.user_id)) == (reward - removed,) * 2
    return profile


async def test_nothing_is_recorded_when_the_floor_stays_out_of_the_way(db_session):
    profile = await _player(db_session, "alice", 100)

    recorded = await record_floor_adjustment(
        db_session, profile.user_id,
        xp_before=100, xp_after=80, ledger_delta=-20, origin="test",
    )
    await db_session.commit()

    assert recorded == 0
    assert await _ledger_sum(db_session, profile.user_id) == 0


async def test_the_gap_the_floor_kept_is_recorded(db_session):
    profile = await _player(db_session, "bob", 20)

    recorded = await record_floor_adjustment(
        db_session, profile.user_id,
        xp_before=20, xp_after=0, ledger_delta=-100, origin="test",
    )
    await db_session.commit()

    assert recorded == 80
    row = (await db_session.execute(
        select(XpLedger).where(XpLedger.user_id == profile.user_id)
    )).scalar_one()
    assert (row.action, row.xp) == (FLOOR_ADJUSTMENT_ACTION, 80)
    assert row.reference.endswith(":test")


async def test_a_reset_for_all_leaves_the_ledger_equal_to_the_xp_it_left(db_session):
    """A 50 XP trophy, 30 XP taken by an admin since: the profile stops at 0."""
    profile = await _trophy_then_admin_removal(db_session, "carol", reward=50, removed=30)

    await admin_reset_achievement_for_all(db_session, TROPHY)

    await db_session.refresh(profile)
    assert profile.xp == 0
    assert await _ledger_sum(db_session, profile.user_id) == 0
    assert await db_session.scalar(
        select(XpLedger.xp).where(XpLedger.action == FLOOR_ADJUSTMENT_ACTION)
    ) == 30


async def test_a_reset_for_all_records_nothing_when_the_player_could_pay(db_session):
    """A 50 XP trophy and 50 XP still held: no floor, no extra row."""
    profile = await _trophy_then_admin_removal(db_session, "dave", reward=50, removed=0)

    await admin_reset_achievement_for_all(db_session, TROPHY)

    await db_session.refresh(profile)
    assert profile.xp == 0
    assert await _ledger_sum(db_session, profile.user_id) == 0
    assert await db_session.scalar(
        select(func.count()).select_from(XpLedger)
        .where(XpLedger.action == FLOOR_ADJUSTMENT_ACTION)
    ) == 0
async def test_the_watch_xp_recalculation_records_the_gap_too(db_session):
    """Its own writer, same rule: rows worth more than the profile still holds."""
    profile = await _player(db_session, "erin", 10)
    row = LedgerRow(id=1, action="watch_movie", reference="w:1", xp=40, at=datetime.now(UTC))
    db_session.add(XpLedger(
        user_id=profile.user_id, action=row.action, reference=row.reference, xp=row.xp,
    ))
    await db_session.commit()
    plan = PlayerPlan(
        user_id=profile.user_id, xp=profile.xp, level=profile.level,
        kept=(), deleted=(row,), inserted=(),
    )

    await _write_player(db_session, plan, profile, {"admin_user_id": None})
    await db_session.commit()

    assert profile.xp == 0
    assert await db_session.scalar(
        select(XpLedger.xp).where(XpLedger.action == FLOOR_ADJUSTMENT_ACTION)
    ) == 30
    journal = await db_session.scalar(
        select(AdminAuditLog.payload).where(
            AdminAuditLog.action == ACTION_DEBUG_WATCH_XP_RECALC_PLAYER
        )
    )
    assert journal["floor_adjustment"] == 30


async def test_the_zone_correction_records_the_gap_too(client, db_session, monkeypatch):
    """Its own writer, same rule, end to end: 40 XP of trophy, 10 XP left to take."""
    freeze(monkeypatch)
    alice = await alice_with_early_bird(client, db_session)
    # An admin took XP away since the unlock, so the trophy is worth more than
    # the profile still holds and the correction hits the floor.
    await admin_grant_xp(db_session, alice, -100, note="test")
    confirmed = await confirmation(client)

    async def fake_backup(db, label=""):
        return BackupResult(Path(ARCHIVE), ())

    monkeypatch.setattr(_zone_run, "create_backup", fake_backup)
    resp = await client.post(APPLY, json=confirmed)

    assert resp.status_code == 200
    assert (await profile_of(db_session, alice)).xp == 0
    assert await db_session.scalar(
        select(XpLedger.xp).where(
            XpLedger.user_id == alice, XpLedger.action == FLOOR_ADJUSTMENT_ACTION,
        )
    ) == 30
