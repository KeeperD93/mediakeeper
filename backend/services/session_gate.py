"""What holds back a session that is otherwise good: an address the administrator blocked, and
the maintenance of the portal.

Every call asks, so both are kept in memory: two small reads at most every 30 seconds, and at
once when an administrator changes one of them here. The application runs as a single process.
"""
import time
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.security import ALL_SCOPES
from core.datetimes import assume_utc
from models.security import SecurityBlock

_KEPT_SECONDS = 30


@dataclass(frozen=True, slots=True)
class _Gate:
    maintenance: bool
    # Address, side, and when its block ends: never for a permanent one.
    blocked: tuple[tuple[str, str, datetime | None], ...]


_gate: _Gate | None = None
_read_at = 0.0
# Moves with every change: a read that began before it is not kept.
_changes = 0


def forget_gate() -> None:
    """Something changed: the next call reads again. Once it is committed."""
    global _gate, _changes
    _gate, _changes = None, _changes + 1


async def _read(db: AsyncSession) -> _Gate:
    # Imported here: the maintenance tells the members, through what checks their sessions.
    from services.portal.maintenance import is_maintenance_enabled

    # The administrator's own blocks alone: three wrong passwords must not sign a household out.
    rows = await db.execute(
        select(SecurityBlock.ip, SecurityBlock.scope, SecurityBlock.permanent, SecurityBlock.blocked_until).where(
            SecurityBlock.automatic == 0,
            SecurityBlock.ip.is_not(None),
            or_(SecurityBlock.permanent == 1, SecurityBlock.blocked_until > datetime.now(UTC)),
        )
    )
    return _Gate(
        maintenance=await is_maintenance_enabled(db),
        blocked=tuple((ip, scope, None if permanent else assume_utc(until)) for ip, scope, permanent, until in rows),
    )


async def _current(db: AsyncSession) -> _Gate:
    global _gate, _read_at
    if _gate is None or time.monotonic() - _read_at > _KEPT_SECONDS:
        changes, began = _changes, time.monotonic()
        gate = await _read(db)
        if changes != _changes:
            return gate
        _gate, _read_at = gate, began
    return _gate


async def is_address_blocked(db: AsyncSession, address: str, scope: str) -> bool:
    """Whether the administrator blocked this address on this side."""
    now = datetime.now(UTC)
    return any(
        ip == address and side in (scope, ALL_SCOPES) and (until is None or until > now)
        for ip, side, until in (await _current(db)).blocked
    )


async def is_portal_closed(db: AsyncSession) -> bool:
    """Whether the portal is in maintenance."""
    return (await _current(db)).maintenance
