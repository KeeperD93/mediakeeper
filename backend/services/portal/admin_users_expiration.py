"""Automatic expiration of user accounts.

When ``UserProfile.access_end_date`` passes, this module deactivates the
account on both Emby (``Policy.IsDisabled = True`` + active sessions
killed) and MediaKeeper (``profile.account_active`` and ``user.is_active``
flipped off, JWTs invalidated). Triggered periodically by the scheduler
(``expire_users`` task) and as a defensive check during portal login.
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.datetimes import assume_utc
from core.instance_role import may_reach_outside, unattended_work
from models.portal.audit import AdminAuditLog
from models.portal.profile import UserProfile
from models.user import User
from services.auth_sessions import revoke_sessions
from services.emby.users import set_emby_user_enabled
from services.portal import notifications as notifs
from services.portal.staff_notifications import tell_account_expired

from .admin_users_audit import record_audit
from .admin_users_constants import (
    ACTION_USER_ACCESS_EXPIRED,
    ACTION_USER_EMBY_DISABLED,
    ACTION_USER_EMBY_ENABLED,
)
from .admin_users_serialize import now_utc

logger = logging.getLogger("mediakeeper.portal.expiration")


async def _select_due_profiles(
    db: AsyncSession, ref: datetime, user_id: int | None = None,
) -> list[tuple[UserProfile, User]]:
    """Profiles past their ``access_end_date``, or this one alone, that still need processing:
    the account is open here, or its Emby user is not disabled there yet."""
    stmt = (
        select(UserProfile, User)
        .join(User, User.id == UserProfile.user_id)
        .where(
            UserProfile.access_end_date.is_not(None),
            UserProfile.access_end_date <= ref,
            UserProfile.deleted_at.is_(None),
            or_(
                UserProfile.account_active.is_(True),
                User.is_active.is_(True),
                and_(
                    UserProfile.emby_user_id.is_not(None),
                    UserProfile.emby_is_disabled.is_not(True),
                ),
            ),
        )
    )
    if user_id is not None:
        stmt = stmt.where(UserProfile.user_id == user_id)
    rows = (await db.execute(stmt.execution_options(populate_existing=True))).all()
    return [(profile, user) for profile, user in rows]


async def _deactivate_one(
    db: AsyncSession,
    profile: UserProfile,
    user: User,
    *,
    reason: str,
) -> dict[str, Any] | None:
    """Disable Emby (best-effort) + MediaKeeper, audit, no commit. ``None`` for an access
    extended meanwhile: it stays open.

    A test instance only closes its own copy of the account: the date it goes by
    may have been extended on the real one since.

    The caller is expected to commit so a batch run gets a single
    transaction per profile (we already commit inside the helper to
    keep partial progress on error)."""
    emby_result: dict[str, Any] | None = None
    # A copy, that a change made on the media server itself leaves behind for a while.
    said_disabled = profile.emby_is_disabled is True
    trail = select(func.max(AdminAuditLog.id)).where(AdminAuditLog.target_user_id == user.id)
    last_line = await db.scalar(trail) or 0
    if profile.emby_user_id and may_reach_outside():
        emby_result = await set_emby_user_enabled(
            db, profile.emby_user_id, enabled=False
        )
    emby_disabled = bool(emby_result and emby_result.get("ok"))
    already = bool((emby_result or {}).get("already"))

    # Locked and read again: a sign-in and the timer can meet here, and a pass
    # comes back for an account the media server would not disable. Whoever
    # closes it tells.
    await db.refresh(
        profile, attribute_names=["account_active", "emby_is_disabled", "access_end_date"], with_for_update=True,
    )
    just_disabled = emby_disabled and (not already if said_disabled else profile.emby_is_disabled is not True)
    if not _is_over(profile):
        # Only what this call closed, unless another pass, or an administrator, closed it since. The trail
        # has their last word, not the copy: the hourly check may have written this very closing there.
        last_word = await db.scalar(
            select(AdminAuditLog.action).where(
                AdminAuditLog.target_user_id == user.id, AdminAuditLog.id > last_line,
                AdminAuditLog.action.in_((ACTION_USER_ACCESS_EXPIRED, ACTION_USER_EMBY_DISABLED, ACTION_USER_EMBY_ENABLED)),
            ).order_by(AdminAuditLog.id.desc()).limit(1)
        )
        ours = emby_disabled and (last_word == ACTION_USER_EMBY_ENABLED or (last_word is None and not already))
        await _open_again(db, profile, on_emby=ours)
        return None
    await db.refresh(user, attribute_names=["is_active"])
    just_closed = profile.account_active
    was_open = just_closed or user.is_active
    if just_disabled:
        profile.emby_is_disabled = True
    elif said_disabled and emby_result and not emby_disabled:
        profile.emby_is_disabled = None  # the copy may be wrong: the next pass asks again
    if was_open:
        # Stamped once the Emby calls are done: re-activation must not revive a
        # session minted before the deactivation.
        await revoke_sessions(db, user)
        profile.account_active = user.is_active = False

    # A pass that changed nothing leaves no line: the next one comes minutes later.
    if was_open or (just_disabled and not said_disabled):
        payload: dict[str, Any] = {
            "reason": reason,
            "access_end_date": assume_utc(profile.access_end_date).isoformat()
            if profile.access_end_date
            else None,
        }
        if emby_result is not None:
            payload["emby"] = emby_result
        await record_audit(
            db,
            admin_user_id=None,
            target_user_id=user.id,
            action=ACTION_USER_ACCESS_EXPIRED,
            payload=payload,
            commit=False,
        )
    if just_closed:
        async with notifs.best_effort(db, "an expired account"):
            await tell_account_expired(db, profile, user)
    await db.commit()

    return {
        "user_id": user.id,
        "username": user.username,
        "emby_disabled": emby_disabled,
        "emby_error": (emby_result or {}).get("error"),
    }


def _is_over(profile: UserProfile) -> bool:
    end = assume_utc(profile.access_end_date)
    return end is not None and end <= now_utc()


async def _open_again(db: AsyncSession, profile: UserProfile, *, on_emby: bool) -> None:
    """The administrator extended the access while the media server was asked to close it. ``on_emby``:
    this closing closed them there. The caller holds the profile."""
    logger.info("[EXPIRE] user_id=%s extended meanwhile, left open", profile.user_id)
    if on_emby:
        # Until it is open again: cut short here, the screen says it is closed there, and offers to open it.
        profile.emby_is_disabled = True
    await db.commit()
    if on_emby and (await set_emby_user_enabled(db, profile.emby_user_id, enabled=True)).get("ok"):
        profile.emby_is_disabled = False
        await db.commit()


async def expire_due_users(db: AsyncSession) -> dict[str, Any]:
    """Process every profile whose ``access_end_date`` has passed.

    Returns ``{"processed": n, "emby_disabled": n, "errors": [...]}``."""
    ref = now_utc()
    due = await _select_due_profiles(db, ref)
    if not due:
        return {"processed": 0, "emby_disabled": 0, "errors": []}

    logger.info("[EXPIRE] %s profile(s) due for deactivation", len(due))

    processed = 0
    emby_disabled = 0
    errors: list[dict[str, Any]] = []

    for user_id in [user.id for _, user in due]:
        try:
            # Read again: the rollback after a failure expires every loaded row, and Emby may
            # have taken long over the one before.
            again = await _select_due_profiles(db, now_utc(), user_id)
            if not again:
                continue
            profile, user = again[0]
            res = await _deactivate_one(db, profile, user, reason="scheduler")
            if res is None:
                continue
            processed += 1
            if res["emby_disabled"]:
                emby_disabled += 1
            elif res["emby_error"]:
                errors.append(
                    {"user_id": user.id, "emby_error": res["emby_error"]}
                )
            logger.info(
                "[EXPIRE] user_id=%s username=%s emby_disabled=%s err=%s",
                user.id, user.username,
                res["emby_disabled"], res["emby_error"],
            )
        except Exception as e:
            await db.rollback()
            logger.exception(
                "[EXPIRE] failed for user_id=%s: %s", user_id, e
            )
            errors.append({"user_id": user_id, "error": str(e)})

    return {
        "processed": processed,
        "emby_disabled": emby_disabled,
        "errors": errors,
    }


async def expire_profile_if_due(
    db: AsyncSession, profile: UserProfile, user: User
) -> bool:
    """Just-in-time check used at portal login.

    Returns ``True`` if the profile was expired (and therefore
    deactivated), ``False`` otherwise. Safe to call on any profile —
    no-ops when ``access_end_date`` is null or in the future."""
    if not _is_over(profile):
        return False
    if not (profile.account_active or user.is_active) and profile.emby_is_disabled is True:
        # Already deactivated, nothing left to do but the caller still
        # needs to know the account is expired.
        return True
    # Read now: the rollback after a failure expires every loaded row.
    user_id, username = user.id, user.username
    try:
        # Signing in asks for a session, not for this.
        with unattended_work():
            closed = await _deactivate_one(db, profile, user, reason="login_gate")
        if closed is None:
            return False
        logger.info(
            "[EXPIRE] just-in-time deactivation user_id=%s username=%s",
            user_id, username,
        )
    except Exception as e:
        await db.rollback()
        logger.exception(
            "[EXPIRE] just-in-time failed for user_id=%s: %s", user_id, e
        )
    return True
