"""Security service: login attempts log, rate-limit, manual blocks, alerts.

Every login attempt (success or failure) is persisted so an admin can audit
abuse, manually unban or permanently block an IP or username.

Thresholds:
  - ``FAIL_BLOCK_THRESHOLD`` (3) failed attempts within ``FAIL_WINDOW_SECONDS``
    (5 min), from one address or on one name → automatic temporary block for
    ``TEMP_BLOCK_SECONDS`` (10 min).
  - ``ALERT_THRESHOLD`` (3) failed attempts in the same window → a structured
    warning line for log pipelines.

A neutralised failure (``cleared_at`` set) is kept but no counter counts it: a
successful sign-in neutralises its name's recent failures in the same scope, and
lifting an automatic block those behind it (``release_block``).

Retention: ``RETENTION_DAYS`` (90), dropped by the admin purge.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from math import ceil

from fastapi import HTTPException, status
from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from constants.security import (
    ALL_SCOPES,
    FAIL_WINDOW_SECONDS,
    LOGIN_BLOCKED,
    TEMP_BLOCK_SECONDS,
)
from core.datetimes import assume_utc
from models.security import SecurityAttempt, SecurityBlock
from services.account_lookup import spellings_of
from services.security_admin import (
    create_block as create_block,
    is_name_blocked as is_name_blocked,
    list_active_blocks as list_active_blocks,
    list_recent_attempts as list_recent_attempts,
    release_block as release_block,
)

logger = logging.getLogger("mediakeeper.security")

FAIL_BLOCK_THRESHOLD = 3
ALERT_THRESHOLD = 3
RETENTION_DAYS = 90


def _counted_failures(scope: str) -> tuple:
    """The failures of ``scope`` that still count: recent and not neutralised."""
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=FAIL_WINDOW_SECONDS)
    return (
        SecurityAttempt.success == 0,
        SecurityAttempt.scope == scope,
        SecurityAttempt.created_at >= cutoff,
        SecurityAttempt.cleared_at.is_(None),
    )


async def _count_recent_ip_failures(db: AsyncSession, ip: str, scope: str) -> int:
    stmt = select(func.count()).select_from(SecurityAttempt).where(
        *_counted_failures(scope), SecurityAttempt.ip == ip, SecurityAttempt.on_address == 1,
    )
    return (await db.execute(stmt)).scalar() or 0


async def _count_recent_username_failures(db: AsyncSession, username: str | None, scope: str) -> int:
    if not username:
        return 0
    stmt = select(func.count()).select_from(SecurityAttempt).where(
        *_counted_failures(scope), SecurityAttempt.username == username,
    )
    return (await db.execute(stmt)).scalar() or 0


async def active_blocks(
    db: AsyncSession, ip: str, username: str | None, scope: str
) -> list[SecurityBlock]:
    """The block rows currently refusing the caller, whatever version stored their name."""
    in_force = (
        SecurityBlock.scope.in_([scope, ALL_SCOPES]),
        or_(SecurityBlock.permanent == 1, SecurityBlock.blocked_until > datetime.now(timezone.utc)),
    )
    names = await spellings_of(db, username, SecurityBlock.username, *in_force) if username else []
    stmt = select(SecurityBlock).where(
        *in_force, or_(SecurityBlock.ip == ip, SecurityBlock.username.in_(names))
    )
    return list((await db.execute(stmt)).scalars().all())


def _retry_after(blocks: list[SecurityBlock]) -> dict[str, str] | None:
    """The wait until the last of these blocks ends; none when one never does."""
    if any(block.permanent for block in blocks):
        return None
    # SQLite hands dates back without their time zone.
    ends = [assume_utc(b.blocked_until) for b in blocks]
    seconds = ceil((max(ends) - datetime.now(timezone.utc)).total_seconds())
    return {"Retry-After": str(max(1, seconds))}


async def ensure_not_blocked(
    db: AsyncSession, ip: str, username: str | None, scope: str
) -> None:
    """Raise 429 if the caller is currently blocked, with the wait when it has an
    end. Call before auth."""
    blocks = await active_blocks(db, ip, username, scope)
    if not blocks:
        return
    raise HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail=LOGIN_BLOCKED,
        headers=_retry_after(blocks),
    )


async def _record_failed_attempt(
    db: AsyncSession,
    ip: str,
    username: str | None,
    scope: str,
    user_agent: str | None = None,
    *,
    on_address: bool = True,
) -> None:
    """Persist a failed attempt row; ``record_failure`` then counts it."""
    db.add(SecurityAttempt(
        ip=ip,
        username=username,
        scope=scope,
        success=0,
        user_agent=(user_agent or "")[:300] or None,
        on_address=int(on_address),
    ))
    await db.commit()


async def record_success(
    db: AsyncSession,
    ip: str,
    username: str | None,
    scope: str,
    user_agent: str | None = None,
) -> int:
    """Log a successful sign-in: the name's recent failures in this scope stop counting.

    Keyed on the name and the scope only: someone else signing in from the same
    address never clears a victim's failures, and an Emby success never clears
    the admin password's. Returns the id of the logged row.
    """
    attempt = SecurityAttempt(
        ip=ip,
        username=username,
        scope=scope,
        success=1,
        user_agent=(user_agent or "")[:300] or None,
    )
    db.add(attempt)
    if username:
        await db.execute(
            update(SecurityAttempt)
            .where(*_counted_failures(scope), SecurityAttempt.username == username)
            .values(cleared_at=datetime.now(timezone.utc))
            .execution_options(synchronize_session="fetch")
        )
    await db.commit()
    return attempt.id


async def _auto_block(
    db: AsyncSession,
    *,
    ip: str | None,
    username: str | None,
    scope: str,
    reason_suffix: str,
) -> None:
    """Auto-block after ``FAIL_BLOCK_THRESHOLD`` failures on one identity.

    Only an earlier automatic block is reused: an admin's own temporary block on
    the same identity keeps its end and reason.
    """
    until = datetime.now(timezone.utc) + timedelta(seconds=TEMP_BLOCK_SECONDS)
    reason = f"auto_block_bruteforce_{reason_suffix}:{scope}"
    filters = [
        SecurityBlock.scope == scope,
        SecurityBlock.automatic == 1,
        SecurityBlock.ip.is_(ip) if ip is None else SecurityBlock.ip == ip,
        SecurityBlock.username.is_(username) if username is None else SecurityBlock.username == username,
    ]
    existing_id = (await db.execute(
        select(SecurityBlock.id).where(and_(*filters))
    )).scalars().first()
    if existing_id is not None:
        # By id, not on a loaded row: an admin lifting it right now must not fail this sign-in.
        await db.execute(
            update(SecurityBlock)
            .where(SecurityBlock.id == existing_id)
            .values(blocked_until=until, reason=reason)
            .execution_options(synchronize_session="fetch")
        )
    else:
        db.add(SecurityBlock(
            ip=ip,
            username=username,
            scope=scope,
            permanent=0,
            automatic=1,
            blocked_until=until,
            reason=reason,
        ))
    await db.commit()
    logger.warning(
        "[SECURITY] auto-block scope=%s ip=%s user=%r reason=%s",
        scope,
        ip,
        username,
        reason_suffix,
    )


async def _maybe_alert(
    db: AsyncSession,
    ip: str,
    username: str | None,
    scope: str,
    ip_failures: int,
    username_failures: int,
) -> None:
    """Log a structured warning when ``ALERT_THRESHOLD`` is reached.

    The dashboard reads the attempts table directly; this line also lets
    any external log pipeline (Discord webhook, Grafana) pick up the event.
    """
    if ip_failures < ALERT_THRESHOLD and username_failures < ALERT_THRESHOLD:
        return
    if ip_failures != ALERT_THRESHOLD and username_failures != ALERT_THRESHOLD:
        return
    logger.warning(
        "[SECURITY_ALERT] scope=%s ip=%s ip_failures=%d user=%r user_failures=%d",
        scope,
        ip,
        ip_failures,
        username or "-",
        username_failures,
    )


async def record_failure(
    db: AsyncSession,
    ip: str,
    username: str | None,
    scope: str,
    user_agent: str | None = None,
    *,
    on_address: bool = True,
) -> bool:
    """Log a failed attempt, then decide whether to alert or auto-block. ``on_address``
    False: it may block the name, now or with the next ones, never everyone who signs in
    from there.

    Returns whether it got the name blocked, somebody's or not.
    """
    await _record_failed_attempt(db, ip, username, scope, user_agent, on_address=on_address)
    ip_failures = await _count_recent_ip_failures(db, ip, scope) if on_address else 0
    username_failures = await _count_recent_username_failures(db, username, scope)
    if ip_failures >= FAIL_BLOCK_THRESHOLD:
        await _auto_block(
            db,
            ip=ip,
            username=None,
            scope=scope,
            reason_suffix="ip",
        )
    name_blocked = bool(username) and username_failures >= FAIL_BLOCK_THRESHOLD
    if name_blocked:
        await _auto_block(
            db,
            ip=None,
            username=username,
            scope=scope,
            reason_suffix="username",
        )
    await _maybe_alert(db, ip, username, scope, ip_failures, username_failures)
    return name_blocked


async def purge_old_attempts(db: AsyncSession) -> int:
    """Called by the admin purge. Drops rows older than ``RETENTION_DAYS``."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=RETENTION_DAYS)
    result = await db.execute(
        delete(SecurityAttempt).where(SecurityAttempt.created_at < cutoff)
    )
    await db.commit()
    return result.rowcount or 0
