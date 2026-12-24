"""Admin-facing helpers for login security."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, delete, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from constants.security import (
    ALL_SCOPES,
    BLOCK_REQUIRES_IP_OR_USERNAME,
    FAIL_WINDOW_SECONDS,
    SIGN_IN_SCOPES,
    TEMP_BLOCK_SECONDS,
)
from core.account_names import fold_account_name
from models.portal.account_sign_in import AccountSignIn
from models.portal.profile import UserProfile
from models.security import SecurityAttempt, SecurityBlock
from models.user import User
from services.account_lookup import spellings_of
from services.auth_sessions import revoke_sessions
from services.portal.account_notifications import owners_of
from services.session_gate import forget_gate

# A block in force began at most TEMP_BLOCK_SECONDS ago, and the failures behind it
# are at most FAIL_WINDOW_SECONDS older than that.
_BLOCK_HISTORY = timedelta(seconds=TEMP_BLOCK_SECONDS + FAIL_WINDOW_SECONDS)


async def list_recent_attempts(
    db: AsyncSession,
    limit: int = 100,
    scope: str | None = None,
    only_failures: bool = False,
) -> list[dict]:
    stmt = select(SecurityAttempt).order_by(SecurityAttempt.created_at.desc()).limit(limit)
    if scope:
        stmt = stmt.where(SecurityAttempt.scope == scope)
    if only_failures:
        stmt = stmt.where(SecurityAttempt.success == 0)
    rows = (await db.execute(stmt)).scalars().all()
    return [_serialize_attempt(r) for r in rows]


async def list_active_blocks(db: AsyncSession) -> list[dict]:
    active = or_(
        SecurityBlock.permanent == 1,
        SecurityBlock.blocked_until > datetime.now(timezone.utc),
    )
    stmt = select(SecurityBlock).where(active).order_by(SecurityBlock.created_at.desc())
    rows = (await db.execute(stmt)).scalars().all()
    return [_serialize_block(r) for r in rows]


async def create_block(
    db: AsyncSession,
    *,
    admin_id: int | None,
    ip: str | None,
    username: str | None,
    scope: str,
    permanent: bool,
    blocked_until: datetime | None = None,
    reason: str | None = None,
) -> int:
    """An administrator's block, in force at once. A name signs out whoever it opens: lifted,
    they sign in again. An address holds back what is open there, and lets it go on once
    lifted (``session_gate``)."""
    if not ip and not username:
        raise ValueError(BLOCK_REQUIRES_IP_OR_USERNAME)
    row = SecurityBlock(
        ip=ip or None,
        username=username or None,
        scope=scope,
        permanent=1 if permanent else 0,
        blocked_until=blocked_until,
        reason=reason,
        created_by=admin_id,
    )
    db.add(row)
    if username:
        await _sign_out(db, username, scope, but=admin_id)
    await db.commit()
    forget_gate()
    await db.refresh(row)
    return row.id


async def _sign_out(db: AsyncSession, name: str, scope: str, *, but: int | None) -> None:
    """Close what the owners of this name have open where it is now blocked, but for the
    administrator who blocks it: under a name of theirs, they would lock themselves out."""
    scopes = SIGN_IN_SCOPES if scope == ALL_SCOPES else {scope}.intersection(SIGN_IN_SCOPES)
    if not scopes:
        return
    owners = [user_id for user_id in await owners_of(db, name) if user_id != but]
    # All the profiles, then the accounts, in the order of every other writer (``lock_account``).
    await db.execute(
        select(UserProfile.id).where(UserProfile.user_id.in_(owners))
        .order_by(UserProfile.user_id).with_for_update(key_share=True)
    )
    for user in await db.scalars(select(User).where(User.id.in_(owners)).order_by(User.id)):
        await revoke_sessions(db, user, scopes, only_sign_out=True)


async def is_name_blocked(db: AsyncSession, user_id: int, scope: str) -> bool:
    """Whether a name block shuts this side to the account: those that signed it out
    (``_sign_out``), for as long as they last. Not the automatic ones, that anybody sets by
    typing wrong passwords.

    Holds the account until the commit: a block being set meanwhile either is seen here, or
    comes next and closes what the caller opened."""
    carried = await db.scalars(
        select(User.username).where(User.id == user_id).with_for_update(key_share=True)
    )
    used = await db.scalars(select(AccountSignIn.name).where(AccountSignIn.user_id == user_id))
    theirs = {fold_account_name(name) for name in (*carried, *used)}
    blocked = await db.scalars(
        select(SecurityBlock.username).where(
            SecurityBlock.automatic == 0,
            SecurityBlock.username.is_not(None),
            SecurityBlock.scope.in_((scope, ALL_SCOPES)),
            SecurityBlock.created_by.is_distinct_from(user_id),
            or_(SecurityBlock.permanent == 1, SecurityBlock.blocked_until > datetime.now(timezone.utc)),
        ).distinct()
    )
    # Their names alone, not every blocked one: ``owners_of`` reads all the accounts.
    for name in theirs.intersection(map(fold_account_name, blocked)):
        if user_id in await owners_of(db, name):
            return True
    return False


async def release_block(db: AsyncSession, block_id: int) -> dict | None:
    """Lift a block and say what went with it, or None when it no longer exists.

    An admin's own block only loses its row. Lifting an automatic one frees the
    person: its duplicates go too and the failures behind it stop counting, or the
    next typo would set it again. A name also frees the addresses it recently failed
    from, each able to refuse the person alone; every other name's failures from
    those addresses stop counting with them. An address keeps the name blocks: that
    account may be under attack.
    """
    row = await db.get(SecurityBlock, block_id)
    if row is None:
        return None
    released = [row]
    if row.automatic:
        released = await _release_automatic(db, row)
    summary = {
        "removed": [
            {"id": b.id, "ip": b.ip, "username": b.username, "scope": b.scope} for b in released
        ],
        "linked_addresses": len({b.ip for b in released if b.ip and b.ip != row.ip}),
    }
    await db.execute(
        delete(SecurityBlock)
        .where(SecurityBlock.id.in_([b.id for b in released]))
        .execution_options(synchronize_session="fetch")
    )
    await db.commit()
    forget_gate()
    return summary


async def _release_automatic(db: AsyncSession, row: SecurityBlock) -> list[SecurityBlock]:
    """Neutralise the failures behind automatic block ``row``; return the blocks that go."""
    now = datetime.now(timezone.utc)
    # Up to now only: a failure arriving during the unblock was not behind this block.
    failures = (
        SecurityAttempt.success == 0,
        SecurityAttempt.scope == row.scope,
        SecurityAttempt.created_at >= now - _BLOCK_HISTORY,
        SecurityAttempt.created_at <= now,
    )
    in_force = (
        SecurityBlock.automatic == 1,
        SecurityBlock.scope == row.scope,
        SecurityBlock.blocked_until > now,
    )
    if row.username:
        by_name = SecurityAttempt.username.in_(
            await spellings_of(db, row.username, SecurityAttempt.username, *failures)
        )
        blocked = await spellings_of(db, row.username, SecurityBlock.username, *in_force)
        same_target = or_(
            and_(SecurityBlock.ip.is_(None), SecurityBlock.username.in_(blocked)),
            and_(
                SecurityBlock.username.is_(None),
                # Already neutralised or not, the name did fail from there.
                SecurityBlock.ip.in_(select(SecurityAttempt.ip).where(*failures, by_name)),
            ),
        )
    else:
        by_name = None
        same_target = and_(SecurityBlock.username.is_(None), SecurityBlock.ip == row.ip)

    released = (await db.execute(
        select(SecurityBlock).where(or_(SecurityBlock.id == row.id, and_(same_target, *in_force)))
    )).scalars().all()

    behind_block = SecurityAttempt.ip.in_([b.ip for b in released if b.ip])
    await db.execute(
        update(SecurityAttempt)
        .where(
            *failures,
            SecurityAttempt.cleared_at.is_(None),
            behind_block if by_name is None else or_(behind_block, by_name),
        )
        .values(cleared_at=now)
        .execution_options(synchronize_session="fetch")
    )
    return released


def _serialize_attempt(r: SecurityAttempt) -> dict:
    return {
        "id": r.id,
        "ip": r.ip,
        "username": r.username,
        "scope": r.scope,
        "success": bool(r.success),
        "user_agent": r.user_agent,
        "created_at": r.created_at.isoformat() if r.created_at else None,
        "cleared_at": r.cleared_at.isoformat() if r.cleared_at else None,
    }


def _serialize_block(r: SecurityBlock) -> dict:
    return {
        "id": r.id,
        "ip": r.ip,
        "username": r.username,
        "scope": r.scope,
        "permanent": bool(r.permanent),
        "automatic": bool(r.automatic),
        "blocked_until": r.blocked_until.isoformat() if r.blocked_until else None,
        "reason": r.reason,
        "created_by": r.created_by,
        "created_at": r.created_at.isoformat() if r.created_at else None,
    }
