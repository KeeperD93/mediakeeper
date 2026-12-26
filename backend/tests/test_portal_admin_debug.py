"""Admin debug tools — XP/level/achievement editing endpoints.

Auth scope: every endpoint requires the admin role (``require_admin``)
so a regular viewer hits 403.
"""
from __future__ import annotations

import pytest
from sqlalchemy import select

from models.portal.achievement import UserAchievement
from models.portal.xp_ledger import XpLedger
from models.user import User
from services.portal.achievements import seed_achievements
from services.portal.xp import level_floor_xp, xp_for_level
from tests._portal_profile_helpers import (
    PORTAL_COOKIE, make_portal_user, portal_token,
)


async def _admin_client(client, db_session):
    admin, _ = await make_portal_user(
        db_session, username="admin", display_name="admin", role="admin",
    )
    client.cookies.set(PORTAL_COOKIE, portal_token(admin.username))
    return admin


async def _told(client, user) -> dict:
    """What « What's new today? » tells this member as it opens by itself."""
    client.cookies.set(PORTAL_COOKIE, portal_token(user.username))
    return (await client.get("/api/portal/daily-digest")).json()["digest"]


@pytest.mark.parametrize(("gesture", "body", "shown"), [
    ("grant-xp", {"amount": 350}, {"xp": 450, "level": 2}),
    ("set-level", {"level": 3}, {"xp": level_floor_xp(3), "level": 3}),
])
async def test_the_digest_of_the_member_follows_at_once(client, db_session, gesture, body, shown):
    admin = await _admin_client(client, db_session)
    alice, profile = await make_portal_user(db_session, username="alice", display_name="Alice")
    profile.xp = 100
    await db_session.commit()
    assert (await _told(client, alice))["level"]["xp"] == 100  # kept for an hour

    client.cookies.set(PORTAL_COOKIE, portal_token(admin.username))
    resp = await client.post(f"/api/portal/admin/debug/{gesture}", json={"user_id": alice.id, **body})
    assert resp.status_code == 200, resp.text
    level = (await _told(client, alice))["level"]
    assert {name: level[name] for name in shown} == shown


@pytest.mark.parametrize("gesture", ["unlock-achievement", "lock-achievement", "reset-achievement-for-all"])
async def test_the_closest_trophy_of_the_digest_follows_at_once(client, db_session, gesture):
    await seed_achievements(db_session)
    admin = await _admin_client(client, db_session)
    alice, _ = await make_portal_user(db_session, username="alice", display_name="Alice")
    db_session.add(UserAchievement(user_id=alice.id, achievement_id="requester_2", progress=1, unlocked=False))
    await db_session.commit()
    assert (await _told(client, alice))["next_achievement"]["id"] == "requester_2"

    client.cookies.set(PORTAL_COOKIE, portal_token(admin.username))
    whose = {} if gesture.endswith("for-all") else {"user_id": alice.id}
    resp = await client.post(f"/api/portal/admin/debug/{gesture}", json={"achievement_id": "requester_2", **whose})
    assert resp.status_code == 200, resp.text
    assert ((await _told(client, alice))["next_achievement"] or {}).get("id") != "requester_2"


# ─── grant XP ──────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_debug_achievements_reports_computed_meta_threshold(client, db_session):
    """The catalogue picker reports the real computed threshold for meta
    achievements (same rule as the DB seed), not the META_DEFS placeholder,
    without relying on a seed-time mutation of the in-memory defs."""
    from services.portal.achievement_defs import (
        ACHIEVEMENT_DEFS,
        META_TARGET_CATEGORY,
    )
    from services.portal.achievements_required import (
        master_thresholds,
        required_trophies,
    )
    await _admin_client(client, db_session)
    meta = next(
        (
            d for d in ACHIEVEMENT_DEFS
            if d.get("condition_type") == "meta" and META_TARGET_CATEGORY.get(d["id"])
        ),
        None,
    )
    assert meta is not None

    resp = await client.get("/api/portal/admin/debug/achievements")
    assert resp.status_code == 200, resp.text
    items = {it["id"]: it for it in resp.json()["items"]}
    expected = master_thresholds(required_trophies(alone=True))[meta["id"]]
    assert expected != meta["threshold"]
    assert items[meta["id"]]["threshold"] == expected


@pytest.mark.asyncio
async def test_grant_xp_positive_levels_up(client, db_session):
    await _admin_client(client, db_session)
    target, tp = await make_portal_user(db_session, username="alice")
    assert (tp.level, tp.xp) == (1, 0)  # a new profile, as the server creates it

    resp = await client.post(
        "/api/portal/admin/debug/grant-xp",
        json={"user_id": target.id, "amount": 350, "note": "boost"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["xp"] == 350
    # Level 2 starts at xp_for_level(2) = 300.
    assert body["level"] == 2
    assert body["leveled_up"] is True

    ledger = (await db_session.execute(
        select(XpLedger).where(XpLedger.user_id == target.id)
    )).scalars().all()
    assert any(row.action == "admin_grant" for row in ledger)


@pytest.mark.asyncio
async def test_grant_xp_negative_clamps_to_zero(client, db_session):
    await _admin_client(client, db_session)
    target, tp = await make_portal_user(db_session, username="alice")
    tp.xp = 100
    db_session.add(tp)
    await db_session.commit()

    resp = await client.post(
        "/api/portal/admin/debug/grant-xp",
        json={"user_id": target.id, "amount": -500},
    )
    assert resp.status_code == 200
    assert resp.json()["xp"] == 0
    assert resp.json()["level"] == 1  # back to the start, never below it


@pytest.mark.asyncio
async def test_grant_xp_user_not_found(client, db_session):
    await _admin_client(client, db_session)
    resp = await client.post(
        "/api/portal/admin/debug/grant-xp",
        json={"user_id": 99999, "amount": 100},
    )
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_grant_xp_requires_admin(client, db_session):
    viewer, _ = await make_portal_user(db_session, username="alice")
    target, _ = await make_portal_user(db_session, username="bob")
    client.cookies.set(PORTAL_COOKIE, portal_token(viewer.username))

    resp = await client.post(
        "/api/portal/admin/debug/grant-xp",
        json={"user_id": target.id, "amount": 100},
    )
    assert resp.status_code == 403


# ─── set level ──────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_set_level_aligns_xp_to_floor(client, db_session):
    await _admin_client(client, db_session)
    target, _ = await make_portal_user(db_session, username="alice")

    resp = await client.post(
        "/api/portal/admin/debug/set-level",
        json={"user_id": target.id, "level": 10},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["level"] == 10
    assert body["xp"] == xp_for_level(10)


@pytest.mark.asyncio
async def test_set_level_can_demote(client, db_session):
    await _admin_client(client, db_session)
    target, tp = await make_portal_user(db_session, username="alice")
    tp.level = 30
    tp.xp = xp_for_level(30)
    db_session.add(tp)
    await db_session.commit()

    resp = await client.post(
        "/api/portal/admin/debug/set-level",
        json={"user_id": target.id, "level": 5},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["level"] == 5
    assert body["xp"] == xp_for_level(5)


@pytest.mark.asyncio
async def test_set_level_refuses_level_0(client, db_session):
    await _admin_client(client, db_session)
    target, _ = await make_portal_user(db_session, username="alice")

    resp = await client.post(
        "/api/portal/admin/debug/set-level",
        json={"user_id": target.id, "level": 0},
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_set_level_1_brings_xp_back_to_0(client, db_session):
    await _admin_client(client, db_session)
    target, tp = await make_portal_user(db_session, username="alice")
    tp.xp = 20
    db_session.add(tp)
    await db_session.commit()

    resp = await client.post(
        "/api/portal/admin/debug/set-level",
        json={"user_id": target.id, "level": 1},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"xp": 0, "level": 1, "delta": -20}


# ─── achievements ──────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_unlock_and_lock_achievement(client, db_session):
    await seed_achievements(db_session)
    await _admin_client(client, db_session)
    target, _ = await make_portal_user(db_session, username="alice")

    # Pick the first non-secret achievement defined in defs.
    from services.portal.achievement_defs import ACHIEVEMENT_DEFS
    pick = next(d for d in ACHIEVEMENT_DEFS if not d.get("secret"))

    resp = await client.post(
        "/api/portal/admin/debug/unlock-achievement",
        json={"user_id": target.id, "achievement_id": pick["id"]},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["unlocked"] is True

    row = (await db_session.execute(
        select(UserAchievement).where(
            UserAchievement.user_id == target.id,
            UserAchievement.achievement_id == pick["id"],
        )
    )).scalar_one()
    assert row.unlocked is True

    # Locking removes the row entirely.
    resp = await client.post(
        "/api/portal/admin/debug/lock-achievement",
        json={"user_id": target.id, "achievement_id": pick["id"]},
    )
    assert resp.status_code == 200
    assert resp.json()["unlocked"] is False

    row_after = (await db_session.execute(
        select(UserAchievement).where(
            UserAchievement.user_id == target.id,
            UserAchievement.achievement_id == pick["id"],
        )
    )).scalar_one_or_none()
    assert row_after is None


@pytest.mark.asyncio
async def test_unlock_achievement_unknown_id(client, db_session):
    await seed_achievements(db_session)
    await _admin_client(client, db_session)
    target, _ = await make_portal_user(db_session, username="alice")

    resp = await client.post(
        "/api/portal/admin/debug/unlock-achievement",
        json={"user_id": target.id, "achievement_id": "does_not_exist"},
    )
    assert resp.status_code == 404


# ─── pickers ───────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_debug_users_picker_includes_admin(client, db_session):
    await _admin_client(client, db_session)
    await make_portal_user(db_session, username="alice")

    resp = await client.get("/api/portal/admin/debug/users")
    assert resp.status_code == 200
    items = resp.json()["items"]
    usernames = [it["username"] for it in items]
    assert "admin" in usernames
    assert "alice" in usernames


@pytest.mark.asyncio
async def test_debug_users_picker_shows_level_1_without_profile(client, db_session):
    await _admin_client(client, db_session)
    db_session.add(User(
        username="bob", hashed_password="x", is_active=True, must_change_password=False,
    ))
    await db_session.commit()

    resp = await client.get("/api/portal/admin/debug/users")
    assert resp.status_code == 200
    bob = next(it for it in resp.json()["items"] if it["username"] == "bob")
    assert bob["level"] == 1


@pytest.mark.asyncio
async def test_debug_achievements_catalogue(client, db_session):
    await _admin_client(client, db_session)
    resp = await client.get("/api/portal/admin/debug/achievements")
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert len(items) > 0
    # Shape contract for the picker.
    sample = items[0]
    for key in ("id", "name_key", "category", "tier", "secret"):
        assert key in sample


# ─── audit trail ───────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_grant_xp_records_audit(client, db_session):
    from models.portal.audit import AdminAuditLog

    admin = await _admin_client(client, db_session)
    target, _ = await make_portal_user(db_session, username="audit_target")

    resp = await client.post(
        "/api/portal/admin/debug/grant-xp",
        json={"user_id": target.id, "amount": 50},
    )
    assert resp.status_code == 200, resp.text

    rows = (await db_session.execute(
        select(AdminAuditLog).where(AdminAuditLog.action == "debug.xp_granted")
    )).scalars().all()
    assert len(rows) == 1
    assert rows[0].admin_user_id == admin.id
    assert rows[0].target_user_id == target.id


@pytest.mark.asyncio
async def test_reset_achievement_for_all_records_audit(client, db_session):
    from models.portal.achievement import Achievement
    from models.portal.audit import AdminAuditLog

    admin = await _admin_client(client, db_session)
    await seed_achievements(db_session)
    ach_id = (await db_session.execute(select(Achievement.id).limit(1))).scalar_one()

    resp = await client.post(
        "/api/portal/admin/debug/reset-achievement-for-all",
        json={"achievement_id": ach_id},
    )
    assert resp.status_code == 200, resp.text

    rows = (await db_session.execute(
        select(AdminAuditLog).where(
            AdminAuditLog.action == "debug.achievement_reset_all"
        )
    )).scalars().all()
    assert len(rows) == 1
    assert rows[0].admin_user_id == admin.id
    # Multi-user mutation → no single target.
    assert rows[0].target_user_id is None


@pytest.mark.asyncio
async def test_set_level_records_audit(client, db_session):
    from models.portal.audit import AdminAuditLog

    admin = await _admin_client(client, db_session)
    target, _ = await make_portal_user(db_session, username="lvl_target")
    resp = await client.post(
        "/api/portal/admin/debug/set-level", json={"user_id": target.id, "level": 5},
    )
    assert resp.status_code == 200, resp.text
    rows = (await db_session.execute(
        select(AdminAuditLog).where(AdminAuditLog.action == "debug.level_set")
    )).scalars().all()
    assert len(rows) == 1
    assert rows[0].admin_user_id == admin.id
    assert rows[0].target_user_id == target.id


@pytest.mark.asyncio
async def test_unlock_and_lock_achievement_record_audit(client, db_session):
    from models.portal.achievement import Achievement
    from models.portal.audit import AdminAuditLog

    admin = await _admin_client(client, db_session)
    target, _ = await make_portal_user(db_session, username="ach_audit_target")
    await seed_achievements(db_session)
    ach_id = (await db_session.execute(select(Achievement.id).limit(1))).scalar_one()

    u = await client.post(
        "/api/portal/admin/debug/unlock-achievement",
        json={"user_id": target.id, "achievement_id": ach_id},
    )
    assert u.status_code == 200, u.text
    locked = await client.post(
        "/api/portal/admin/debug/lock-achievement",
        json={"user_id": target.id, "achievement_id": ach_id},
    )
    assert locked.status_code == 200, locked.text

    actions = {r.action for r in (await db_session.execute(select(AdminAuditLog))).scalars().all()}
    assert "debug.achievement_unlocked" in actions
    assert "debug.achievement_locked" in actions
    assert admin.id is not None


@pytest.mark.asyncio
async def test_recheck_all_records_audit(client, db_session):
    from models.portal.audit import AdminAuditLog

    admin = await _admin_client(client, db_session)
    resp = await client.post("/api/portal/admin/debug/recheck-all-achievements")
    assert resp.status_code == 200, resp.text

    rows = (await db_session.execute(
        select(AdminAuditLog).where(AdminAuditLog.action == "debug.achievement_recheck_all")
    )).scalars().all()
    assert len(rows) == 1
    assert rows[0].admin_user_id == admin.id
    assert rows[0].target_user_id is None
