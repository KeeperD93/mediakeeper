"""Tests for the automatic request-quota engine (services.portal.quota_auto)."""
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import select

from constants.xp_actions import DAILY_VISIT_XP_ACTION
from core.datetimes import assume_utc
from models.portal.profile import UserProfile
from models.portal.request import RequestQuota
from models.portal.xp_ledger import XpLedger
from services.portal import quota_auto as qa
from tests._portal_profile_helpers import make_portal_user
from tests._session_tokens import session_token


def test_compute_score_weights_and_caps():
    # Every signal is capped; plays weigh the most.
    counts = {"play": 100, "visit": 100, "request": 100, "list": 100, "ticket": 100}
    assert qa.compute_score(counts) == pytest.approx(20 * 1.0 + 15 * 0.5 + 10 * 0.4 + 5 * 0.6 + 5 * 0.3)
    assert qa.compute_score({}) == 0


def test_the_admin_reads_the_signals_the_score_counts():
    """The table that explains the automatic quota keeps a copy of them."""
    page = Path(__file__).resolve().parents[2] / "frontend/src/components/portal/admin/AutoQuotaHelp.vue"
    shown = re.findall(r"\{ key: '(\w+)', weight: ([\d.]+), cap: (\d+) \}", page.read_text(encoding="utf-8"))
    assert [(key, float(weight), int(cap)) for key, weight, cap in shown] == [
        (key, weight, qa._CAPS[key]) for key, weight in qa._WEIGHTS.items()
    ]


def test_compute_target_maps_to_band():
    assert qa.compute_target(0, 2, 15) == 2                       # idle -> floor
    assert qa.compute_target(qa._SCORE_FULL, 2, 15) == 15         # full -> ceiling
    assert qa.compute_target(qa._SCORE_FULL * 5, 2, 15) == 15     # over-full clamps
    assert 2 < qa.compute_target(qa._SCORE_FULL / 2, 2, 15) < 15


def test_next_cap_grant_decay_grace_clamp():
    # Grant: target above current rises by up_step.
    assert qa.next_cap(5, 12, days_idle=0, grace_days=14, up_step=2, down_step=1, lo=2, hi=15) == 7
    # Within grace: target below current but idle < grace -> hold (holiday-safe).
    assert qa.next_cap(10, 4, days_idle=5, grace_days=14, up_step=2, down_step=1, lo=2, hi=15) == 10
    # Past grace: decay by down_step.
    assert qa.next_cap(10, 4, days_idle=20, grace_days=14, up_step=2, down_step=1, lo=2, hi=15) == 9
    # Clamp to floor / ceiling.
    assert qa.next_cap(3, 2, days_idle=99, grace_days=14, up_step=2, down_step=1, lo=2, hi=15) == 2
    assert qa.next_cap(15, 20, days_idle=0, grace_days=14, up_step=2, down_step=1, lo=2, hi=15) == 15


def _seed_auto_quota(db_session, admin_user, **over):
    db_session.add(UserProfile(
        user_id=admin_user.id, display_name="Active", role="viewer",
        source="local", account_active=True,
    ))
    db_session.add(RequestQuota(
        user_id=admin_user.id, month="2026-06", max_allowed=over.get("max_allowed", 2),
        mode="auto", unlimited=False, auto_min=2, auto_max=15,
    ))


def _came_every_day(db_session, user, now, days=16):
    db_session.add_all(
        XpLedger(user_id=user.id, action=DAILY_VISIT_XP_ACTION, reference=f"day-{i}", xp=2,
                 created_at=now - timedelta(days=i))
        for i in range(days)
    )


async def test_a_member_who_stays_signed_in_counts_by_their_visits(client, db_session):
    """Through the route every page asks, not rows put there by hand: a signal nothing feeds
    would read as nobody ever coming."""
    alice, profile = await make_portal_user(db_session, username="alice", emby_user_id="emby-alice")
    client.cookies.set("rq_token", session_token("alice", "portal"))
    for _ in range(3):  # Three visits of one day are one day.
        assert (await client.get("/api/portal/auth/me")).status_code == 200
    await db_session.refresh(profile)

    now = datetime.now(timezone.utc)
    counts, last_active = await qa._gather(db_session, alice, profile, now - timedelta(days=30))

    assert counts == {"visit": 1, "request": 0, "list": 0, "ticket": 0, "play": 0}
    assert last_active == assume_utc(profile.last_seen_at)


async def test_only_their_own_days_of_the_window_count(admin_user, make_user, db_session):
    _seed_auto_quota(db_session, admin_user)
    now = datetime.now(timezone.utc)
    _came_every_day(db_session, admin_user, now, days=12)
    _came_every_day(db_session, await make_user("bob"), now)
    # What the ledger keeps besides says nothing of a visit.
    db_session.add(XpLedger(user_id=admin_user.id, action="watch_movie", reference="tt-1", xp=40, created_at=now))
    await db_session.commit()
    profile = await db_session.scalar(select(UserProfile))

    counts, _ = await qa._gather(db_session, admin_user, profile, now - timedelta(days=5, hours=1))

    assert counts["visit"] == 6


@pytest.mark.parametrize("days", [0, 3, 16])
async def test_the_update_takes_nothing_from_a_member_who_comes(admin_user, db_session, days):
    """Above what their activity is worth, a quota only waits: it goes down once they are gone."""
    _seed_auto_quota(db_session, admin_user, max_allowed=12)
    now = datetime.now(timezone.utc)
    _came_every_day(db_session, admin_user, now, days=days)
    await db_session.commit()
    (await db_session.scalar(select(UserProfile))).last_seen_at = now - timedelta(days=3)
    await db_session.commit()

    await qa.recompute_auto_quotas(db_session, now=now)

    assert await db_session.scalar(select(RequestQuota.max_allowed)) == 12


@pytest.mark.asyncio
async def test_recompute_grants_active_user(admin_user, db_session):

    _seed_auto_quota(db_session, admin_user)
    now = datetime.now(timezone.utc)
    _came_every_day(db_session, admin_user, now)  # visit score 7.5 -> target 5 > 2
    await db_session.commit()

    res = await qa.recompute_auto_quotas(db_session, now=now)
    assert res == {"processed": 1, "changed": 1}

    refreshed = (await db_session.execute(
        select(RequestQuota).where(RequestQuota.user_id == admin_user.id)
    )).scalar_one()
    assert refreshed.max_allowed == 3  # 2 + up_step
    assert refreshed.last_recomputed_at is not None


@pytest.mark.asyncio
async def test_recompute_records_system_audit_on_grant(admin_user, db_session):
    """A cap change emits a system audit row (actor=None, source=auto) carrying
    the from/to and the grant/reduction direction — the auto branch's audit
    content differs from the admin path and must be pinned."""
    from models.portal.audit import AdminAuditLog
    from services.portal.admin_users_constants import ACTION_USER_QUOTA_CHANGED

    _seed_auto_quota(db_session, admin_user)
    now = datetime.now(timezone.utc)
    _came_every_day(db_session, admin_user, now)
    await db_session.commit()

    await qa.recompute_auto_quotas(db_session, now=now)

    audit = (await db_session.execute(
        select(AdminAuditLog).where(
            AdminAuditLog.target_user_id == admin_user.id,
            AdminAuditLog.action == ACTION_USER_QUOTA_CHANGED,
        )
    )).scalar_one()
    assert audit.admin_user_id is None  # system actor, not an admin
    assert audit.payload["source"] == "auto"
    assert audit.payload["direction"] == "grant"
    assert audit.payload["changed"]["max_allowed"] == {"from": 2, "to": 3}
    assert audit.payload["score"] == 7.5  # 16 days capped at 15 * weight 0.5
    assert audit.payload["target"] == 5   # score 7.5 mapped onto band [2, 15]


@pytest.mark.asyncio
async def test_recompute_is_idempotent_within_guard(admin_user, db_session):

    _seed_auto_quota(db_session, admin_user)
    now = datetime.now(timezone.utc)
    _came_every_day(db_session, admin_user, now)
    await db_session.commit()

    await qa.recompute_auto_quotas(db_session, now=now)
    # Second pass moments later: the row is within the rerun guard -> skipped.
    res = await qa.recompute_auto_quotas(db_session, now=now + timedelta(minutes=5))
    assert res == {"processed": 0, "changed": 0}

    refreshed = (await db_session.execute(
        select(RequestQuota).where(RequestQuota.user_id == admin_user.id)
    )).scalar_one()
    assert refreshed.max_allowed == 3  # unchanged by the skipped pass


@pytest.mark.asyncio
async def test_recompute_disabled_is_noop(admin_user, db_session):
    from models.settings import Setting

    _seed_auto_quota(db_session, admin_user)
    db_session.add(Setting(key="quota.auto.enabled", value="false"))
    await db_session.commit()

    res = await qa.recompute_auto_quotas(db_session)
    assert res == {"skipped": "disabled"}


@pytest.mark.asyncio
async def test_recompute_decays_idle_user_past_grace(admin_user, db_session):

    # Cap above the floor, zero recent activity -> idle past grace -> decay.
    _seed_auto_quota(db_session, admin_user, max_allowed=10)
    await db_session.commit()

    res = await qa.recompute_auto_quotas(db_session, now=datetime.now(timezone.utc))
    assert res == {"processed": 1, "changed": 1}

    refreshed = (await db_session.execute(
        select(RequestQuota).where(RequestQuota.user_id == admin_user.id)
    )).scalar_one()
    assert refreshed.max_allowed == 9  # 10 - down_step


@pytest.mark.asyncio
async def test_recompute_skips_unlimited_auto_row(admin_user, db_session):

    db_session.add(UserProfile(
        user_id=admin_user.id, display_name="Unl", role="viewer",
        source="local", account_active=True,
    ))
    db_session.add(RequestQuota(
        user_id=admin_user.id, month="2026-06", max_allowed=10,
        mode="auto", unlimited=True, auto_min=2, auto_max=15,
    ))
    await db_session.commit()

    res = await qa.recompute_auto_quotas(db_session, now=datetime.now(timezone.utc))
    assert res == {"processed": 0, "changed": 0}

    refreshed = (await db_session.execute(
        select(RequestQuota).where(RequestQuota.user_id == admin_user.id)
    )).scalar_one()
    assert refreshed.max_allowed == 10  # unlimited rows are never recomputed


@pytest.mark.asyncio
async def test_recompute_runs_when_enabled_setting_blank(admin_user, db_session):
    from models.settings import Setting

    _seed_auto_quota(db_session, admin_user)
    # A blank value reads as ON; only an explicit false-y string disables.
    db_session.add(Setting(key="quota.auto.enabled", value=""))
    await db_session.commit()

    res = await qa.recompute_auto_quotas(db_session, now=datetime.now(timezone.utc))
    assert "skipped" not in res
    assert res["processed"] == 1


@pytest.mark.asyncio
async def test_handler_always_invokes_engine(db_session, monkeypatch):
    """The handler no longer self-gates on the hour: the once-a-day cadence
    lives in the scheduler's daily-cadence dispatch, so a manual "Run Now"
    reaches the engine at any time. The handler simply delegates."""
    from services.scheduler import _handlers

    calls = []

    async def fake_recompute(_db, *, now=None):
        calls.append(True)
        return {"processed": 0, "changed": 0}

    monkeypatch.setattr("services.portal.quota_auto.recompute_auto_quotas", fake_recompute)

    await _handlers._handler_quota_recompute(db_session)
    assert calls == [True]  # delegates unconditionally; cadence gate is elsewhere


def test_quota_band_and_defaults_single_source():
    """The registry defaults and cap band come from constants/quota.py, so the
    schema, engine and bulk sanitiser can't drift from the settings registry."""
    from constants.quota import QUOTA_AUTO_DEFAULTS, QUOTA_BAND_MAX, QUOTA_BAND_MIN
    from services.portal.admin_settings import PORTAL_SETTING_INTS

    for key, default in QUOTA_AUTO_DEFAULTS.items():
        assert PORTAL_SETTING_INTS[f"quota.auto.{key}"][0] == default
    for key in ("min", "max"):
        _, lo, hi = PORTAL_SETTING_INTS[f"quota.auto.{key}"]
        assert (lo, hi) == (QUOTA_BAND_MIN, QUOTA_BAND_MAX)


@pytest.mark.asyncio
async def test_instance_band_reorder_equalizes_min_over_max(db_session):
    """update_portal_settings keeps quota.auto.min <= max the same way it does
    for the event-capacity pair: a min pushed above max is equalised (max := min),
    resolved against stored values so a single-field PATCH can't invert the band."""
    from services.portal.admin import get_portal_settings, update_portal_settings

    # Both keys in one PATCH: min above max -> max bumps up to match min.
    await update_portal_settings(db_session, {"quota.auto.min": 40, "quota.auto.max": 10})
    s = await get_portal_settings(db_session)
    assert s["quota.auto.min"] == 40
    assert s["quota.auto.max"] == 40

    # Single-field PATCH resolved against stored values: lowering max below the
    # stored min equalises (max := min) rather than inverting the band.
    await update_portal_settings(db_session, {"quota.auto.max": 5})
    s = await get_portal_settings(db_session)
    assert s["quota.auto.min"] == 40
    assert s["quota.auto.max"] == 40


@pytest.mark.asyncio
async def test_recompute_treats_last_seen_as_presence(admin_user, db_session):
    """A portal-active member (recent last_seen_at) with no streams is
    held, not decayed: last_seen_at counts as presence. Without it the member
    would read as fully idle and lose a step the first night."""

    _seed_auto_quota(db_session, admin_user, max_allowed=10)
    now = datetime.now(timezone.utc)
    profile = (await db_session.execute(
        select(UserProfile).where(UserProfile.user_id == admin_user.id)
    )).scalar_one()
    profile.last_seen_at = now  # visited the portal today, but never streamed
    await db_session.commit()

    await qa.recompute_auto_quotas(db_session, now=now)

    refreshed = (await db_session.execute(
        select(RequestQuota).where(RequestQuota.user_id == admin_user.id)
    )).scalar_one()
    assert refreshed.max_allowed == 10  # within grace -> not decayed


@pytest.mark.asyncio
async def test_flip_to_auto_seeds_grace_stamp(admin_user, db_session):
    """Flipping a user to auto stamps last_recomputed_at so the first nightly
    pass skips the freshly-seeded START_CAP for one grace cycle."""
    from services.portal.admin import update_user_quota

    db_session.add(RequestQuota(
        user_id=admin_user.id, month="2026-06", max_allowed=20,
        mode="manual", unlimited=False, auto_min=2, auto_max=15,
    ))
    await db_session.commit()

    res = await update_user_quota(db_session, admin_user.id, {"mode": "auto"})
    assert res["success"] is True

    quota = (await db_session.execute(
        select(RequestQuota).where(RequestQuota.user_id == admin_user.id)
    )).scalar_one()
    assert quota.mode == "auto"
    assert quota.last_recomputed_at is not None  # grace stamp set at flip
