"""Role / permissions / access window / Emby toggle.

Lifecycle (notes, tags, soft-delete, restore, RGPD, bulk) lives in
``admin_users_lifecycle`` to keep both files under the line cap.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from core.datetimes import assume_utc
from models.portal.profile import UserProfile
from models.user import User
from services.auth_sessions import lock_account, revoke_sessions
from services.emby.users import set_emby_user_enabled
from services.portal import daily_digest as dd_svc
from services.portal.display_name_rules import (
    is_display_name_taken,
    is_team_display_name,
    lock_name_state,
    same_name,
    stored_name_refused,
)

from .admin_users_audit import record_audit
from .admin_users_constants import (
    ACTION_USER_ACCESS_EXTENDED,
    ACTION_USER_ACCESS_WINDOW,
    ACTION_USER_ACTIVATED,
    ACTION_USER_DEACTIVATED,
    ACTION_USER_EMBY_DISABLED,
    ACTION_USER_EMBY_ENABLED,
    ACTION_USER_PERMISSIONS_CHANGED,
    ACTION_USER_ROLE_CHANGED,
    ERR_SELF_ACTION_FORBIDDEN,
    PERMISSION_KEYS,
    ROLE_ADMIN,
    ROLE_PRESETS,
    ROLES,
)
from .admin_users_serialize import now_utc


async def _owe_a_name_if_no_member_may_wear_it(db: AsyncSession, profile: UserProfile) -> None:
    """A former admin keeps their name only if a member may wear it. An admin's
    stored name may be their sign-in name (only the admin label is shown), a
    reserved name, one that passes for the team, or one another member shows (the
    unique name key would refuse it at the save). Otherwise they pick a new one at
    the next visit. A name already owed stays as it is: reset, it stays refused."""
    if profile.display_name_must_set:
        return
    with db.no_autoflush:  # the role change must not reach the key before the check
        user = await db.get(User, profile.user_id)
        taken = await is_display_name_taken(
            db, profile.display_name or "", exclude_user_id=profile.user_id,
        )
    name = profile.display_name or ""
    if same_name(name, user.username) or taken or stored_name_refused(profile) or is_team_display_name(name):
        profile.display_name_must_set = True
        # The role takes it back, nobody reset it: undated, it reads as a name to confirm,
        # which its owner may keep again once back among the staff.
        profile.display_name_changed_at = None


def _apply_role_preset(profile: UserProfile, role: str) -> None:
    preset = ROLE_PRESETS.get(role)
    if not preset:
        return
    profile.role = role
    for key, value in preset.items():
        setattr(profile, key, value)


async def update_role(
    db: AsyncSession,
    profile: UserProfile,
    *,
    role: str,
    admin_user_id: int | None,
    ip: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    if role not in ROLES:
        return {"error": "invalid_role"}
    await lock_name_state(db, profile)
    previous = profile.role
    _apply_role_preset(profile, role)
    if previous == ROLE_ADMIN and role != ROLE_ADMIN:
        await _owe_a_name_if_no_member_may_wear_it(db, profile)
    db.add(profile)
    await record_audit(
        db,
        admin_user_id=admin_user_id,
        target_user_id=profile.user_id,
        action=ACTION_USER_ROLE_CHANGED,
        payload={"from": previous, "to": role},
        ip=ip,
        user_agent=user_agent,
        commit=False,
    )
    await db.commit()
    if role != previous:
        dd_svc.clear_cache()  # a former admin may be back to their provisional pseudo on the digest podiums
    return {"ok": True, "role": role}


async def update_permissions(
    db: AsyncSession,
    profile: UserProfile,
    *,
    permissions: dict[str, bool],
    admin_user_id: int | None,
    ip: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    changed: dict[str, dict[str, bool]] = {}
    for key, value in permissions.items():
        if key not in PERMISSION_KEYS:
            continue
        previous = bool(getattr(profile, key))
        new_value = bool(value)
        if previous != new_value:
            changed[key] = {"from": previous, "to": new_value}
            setattr(profile, key, new_value)
    if not changed:
        return {"ok": True, "changed": {}}
    db.add(profile)
    if "can_chat" in changed:
        # Mirror the legacy column until it is dropped at v1.0.
        profile.chat_enabled = profile.can_chat
    await record_audit(
        db,
        admin_user_id=admin_user_id,
        target_user_id=profile.user_id,
        action=ACTION_USER_PERMISSIONS_CHANGED,
        payload={"changed": changed},
        ip=ip,
        user_agent=user_agent,
        commit=False,
    )
    await db.commit()
    return {"ok": True, "changed": changed}


async def set_access_window(
    db: AsyncSession,
    profile: UserProfile,
    *,
    start: datetime | None,
    end: datetime | None,
    admin_user_id: int | None,
    ip: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    profile.access_start_date = start
    profile.access_end_date = end
    db.add(profile)
    await record_audit(
        db,
        admin_user_id=admin_user_id,
        target_user_id=profile.user_id,
        action=ACTION_USER_ACCESS_WINDOW,
        payload={
            "start": start.isoformat() if start else None,
            "end": end.isoformat() if end else None,
        },
        ip=ip,
        user_agent=user_agent,
        commit=False,
    )
    await db.commit()
    return {"ok": True}


async def extend_access(
    db: AsyncSession,
    profile: UserProfile,
    *,
    months: int,
    admin_user_id: int | None,
    ip: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    if months <= 0 or months > 60:
        return {"error": "invalid_months"}
    # assume_utc() pins SQLite tz-naive datetimes to UTC so the comparison
    # below never raises in the test env.
    base = assume_utc(profile.access_end_date) or now_utc()
    if base < now_utc():
        base = now_utc()
    profile.access_end_date = base + timedelta(days=30 * months)
    if not profile.access_start_date:
        profile.access_start_date = now_utc()
    db.add(profile)
    await record_audit(
        db,
        admin_user_id=admin_user_id,
        target_user_id=profile.user_id,
        action=ACTION_USER_ACCESS_EXTENDED,
        payload={
            "months": months,
            "new_end": profile.access_end_date.isoformat(),
        },
        ip=ip,
        user_agent=user_agent,
        commit=False,
    )
    await db.commit()
    return {"ok": True, "access_end_date": profile.access_end_date.isoformat()}


async def set_account_active(
    db: AsyncSession,
    profile: UserProfile,
    user: User,
    *,
    active: bool,
    admin_user_id: int | None,
    ip: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    # An admin cannot deactivate their own account: the next request
    # would 401 and they would be locked out of MK with no escape hatch.
    if not active and admin_user_id is not None and admin_user_id == user.id:
        return {"error": ERR_SELF_ACTION_FORBIDDEN}
    if active:
        await lock_account(db, user)
    else:
        # Stamp the revocation pivot on both scopes so any JWT minted
        # before the deactivation is rejected by the auth deps even if
        # the ``is_active`` / ``account_active`` checks were bypassed.
        # Re-activation deliberately keeps the pivot in place — a fresh
        # login mints a JWT with a newer ``iat`` that beats the stamp.
        await revoke_sessions(db, user)
    profile.account_active = active
    user.is_active = active
    db.add(profile)
    db.add(user)
    await record_audit(
        db,
        admin_user_id=admin_user_id,
        target_user_id=user.id,
        action=ACTION_USER_ACTIVATED if active else ACTION_USER_DEACTIVATED,
        ip=ip,
        user_agent=user_agent,
        commit=False,
    )
    await db.commit()
    dd_svc.clear_cache()  # the digest podiums leave out a closed account
    return {"ok": True}


async def set_emby_account(
    db: AsyncSession,
    profile: UserProfile,
    *,
    enabled: bool,
    admin_user_id: int | None,
    ip: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    if not profile.emby_user_id:
        return {"error": "no_emby_link"}
    res = await set_emby_user_enabled(db, profile.emby_user_id, enabled=enabled)
    # On success, mirror the new state into ``emby_is_disabled`` so the
    # list view reflects the change without a manual sync round-trip.
    if not res.get("error"):
        profile.emby_is_disabled = not enabled
        db.add(profile)
    # Always record an audit entry — successful toggles for traceability,
    # failed ones so an admin debugging Emby connectivity can see the
    # attempts in the user's audit tab.
    await record_audit(
        db,
        admin_user_id=admin_user_id,
        target_user_id=profile.user_id,
        action=ACTION_USER_EMBY_ENABLED if enabled else ACTION_USER_EMBY_DISABLED,
        payload=({"error": res["error"]} if res.get("error") else None),
        ip=ip,
        user_agent=user_agent,
    )
    if res.get("error"):
        return res
    return {"ok": True}
