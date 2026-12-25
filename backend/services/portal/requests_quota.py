"""Quota management for media requests.

Each user has a monthly quota row (``RequestQuota``) — created lazily on
first request, reset to ``used = 0`` whenever the month of the instance changes.
``unlimited = True`` skips the cap entirely. Admin accounts bypass the
quota at the route layer (``is_admin`` flag in :func:`create_request`),
so the DB row is left untouched for them.
"""
from datetime import UTC, datetime, timedelta, timezone, tzinfo

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from models.portal.profile import UserProfile
from models.portal.request import RequestQuota
from services.instance_time import get_instance_zone
from services.portal.admin_users_constants import ROLE_ADMIN, ROLE_MODERATOR

# Ahead of every other clock: a month it has not begun has begun nowhere.
_FIRST_CLOCK = timezone(timedelta(hours=14))


def _month_at(moment: datetime, zone: tzinfo) -> str:
    return f"{moment.astimezone(zone):%Y-%m}"


async def current_month(db: AsyncSession) -> str:
    """Current month of the instance as ``YYYY-MM``, on its clock."""
    return _month_at(datetime.now(UTC), await get_instance_zone(db))


async def _month_to_begin(db: AsyncSession, quota: RequestQuota) -> str | None:
    """The month ``quota`` has yet to begin, None while the one it counts in lasts.

    A month already begun stays spent when the clock steps back before it: the zone was
    moved, or the former version began it at midnight UTC. One that has begun nowhere
    was written by a server set ahead, and is not waited for.
    """
    now = datetime.now(UTC)
    month = _month_at(now, await get_instance_zone(db))
    return None if month <= quota.month <= _month_at(now, _FIRST_CLOCK) else month


async def begin_month(db: AsyncSession, quota: RequestQuota) -> None:
    """Set ``quota``, whose row the caller holds, back to zero when a new month has begun."""
    if month := await _month_to_begin(db, quota):
        quota.month, quota.used = month, 0


async def _load_quota(
    db: AsyncSession,
    user_id: int,
    *,
    lock_row: bool = False,
) -> RequestQuota | None:
    """SELECT the user's quota row, optionally with ``FOR UPDATE``.

    Extracted so the lazy-create path in :func:`get_or_create_quota` can
    reload the winning row after a unique-constraint conflict — and so
    tests can monkeypatch this single seam to force the INSERT branch.
    """
    stmt = select(RequestQuota).where(RequestQuota.user_id == user_id)
    if lock_row:
        bind = db.get_bind()
        if bind is not None and bind.dialect.name != "sqlite":
            stmt = stmt.with_for_update()
        # The session may hold the row from before the lock: read what it says now.
        stmt = stmt.execution_options(populate_existing=True)
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def get_or_create_quota(
    db: AsyncSession,
    user_id: int,
    *,
    commit: bool = True,
    lock_row: bool = False,
) -> RequestQuota:
    """Return the user's quota row, creating it on first access.

    ``commit=False`` lets the caller batch the insert with another
    transaction (e.g. inside ``create_request`` where the quota update
    is part of the same write).

    ``lock_row=True`` adds ``FOR UPDATE`` on the SELECT so concurrent
    request creations serialize on the quota row — prevents check-then-
    increment races that let a user slip past ``max_allowed`` with
    rapid-fire clicks. The flag is ignored on SQLite (tests).

    Concurrent first-access is absorbed by a SAVEPOINT around the
    INSERT: if a parallel call wins the ``user_id`` unique race, the
    nested rollback keeps the caller's session usable and we reload
    the winning row instead of leaking the ``IntegrityError``.
    """
    quota = await _load_quota(db, user_id, lock_row=lock_row)
    if quota is not None:
        return quota

    new_quota = RequestQuota(user_id=user_id, month=await current_month(db))
    # Admins and moderators start unlimited by default (an admin can still
    # untick it per user later); degrade to the column default on an
    # unresolved role.
    role = (await db.execute(
        select(UserProfile.role).where(UserProfile.user_id == user_id)
    )).scalar_one_or_none()
    if role in (ROLE_ADMIN, ROLE_MODERATOR):
        new_quota.unlimited = True
    try:
        async with db.begin_nested():
            db.add(new_quota)
            await db.flush()
        quota = new_quota
    except IntegrityError:
        quota = await _load_quota(db, user_id, lock_row=lock_row)
        if quota is None:
            raise
    if commit:
        await db.commit()
        await db.refresh(quota)
    return quota


async def get_user_quota(db: AsyncSession, user_id: int) -> dict:
    """Public quota snapshot — used by ``GET /api/portal/requests/quota``.

    Resets ``used`` to 0 when the stored month is stale before returning
    the snapshot, so the frontend never sees last month's leftover.
    """
    quota = await get_or_create_quota(db, user_id)
    if await _month_to_begin(db, quota):
        # A request sent meanwhile may have begun the month, and counted in it.
        quota = await get_or_create_quota(db, user_id, commit=False, lock_row=True)
        await begin_month(db, quota)
        await db.commit()
    return {
        "used": quota.used,
        "max_allowed": quota.max_allowed,
        "unlimited": quota.unlimited,
        "auto_approve": quota.auto_approve,
        "mode": quota.mode,
        "month": quota.month,
        "auto_min": quota.auto_min,
        "auto_max": quota.auto_max,
        "last_recomputed_at": (
            quota.last_recomputed_at.isoformat() if quota.last_recomputed_at else None
        ),
    }
