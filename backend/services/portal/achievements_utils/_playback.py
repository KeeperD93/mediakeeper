"""Helpers over PlaybackSession: user filters, watch time."""
from typing import NamedTuple

from sqlalchemy import Row, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.playback import WATCH_ITEM_TYPES
from core.datetimes import to_utc
from models.playback_stats import PlaybackPauseEvent, PlaybackSession
from models.portal.profile import UserProfile
from models.user import User
from services.portal.account_state import ACTIVE_ACCOUNT
from services.portal.playback_owner import played_by


class PlayerIdentity(NamedTuple):
    """What :func:`played_by` needs to know of an account, nothing for no account."""

    emby_user_id: str | None = None
    login: str | None = None
    live: bool = True


async def _player_identity(db: AsyncSession, user_id: int) -> PlayerIdentity:
    row = (await db.execute(
        select(UserProfile.emby_user_id, User.username, ACTIVE_ACCOUNT)
        .select_from(User)
        .outerjoin(UserProfile, UserProfile.user_id == User.id)
        .where(User.id == user_id)
    )).first()
    return PlayerIdentity(*row) if row else PlayerIdentity()


async def _build_playback_user_filter(db: AsyncSession, user_id: int):
    return played_by(PlaybackSession, *await _player_identity(db, user_id))


async def _build_pause_user_filter(db: AsyncSession, user_id: int):
    return played_by(PlaybackPauseEvent, *await _player_identity(db, user_id))


def _session_duration_seconds(row: PlaybackSession | Row) -> int:
    """Seconds of this session that count as the user's watch time.

    The collector measures it at every poll (``exclusive_seconds``: video
    only, concurrent devices counted once); history rows carry the estimate
    stored by migration 062 or by the import. A row with nothing stored falls
    back to that same estimate."""
    if row.measured or row.watched_seconds or row.exclusive_seconds:
        return row.exclusive_seconds or 0
    if row.item_type not in WATCH_ITEM_TYPES:
        return 0
    return _estimated_seconds(row)


def _estimated_seconds(row: PlaybackSession | Row) -> int:
    """Best-effort estimate when no measurement exists.

    Three signals available, ranked by reliability:
      - ``position_ticks``: absolute position inside the media; bounds the
        real watch time from above (a paused session can't have advanced
        the position). Trustworthy when non-zero.
      - ``runtime_ticks``: media duration; a single session can't watch
        more than this regardless of how long it stayed open.
      - wall clock (``ended_at - started_at``): inflated by long pauses
        or by stale sessions closed late by the collector.

    We take the wall clock and clamp it down with whichever upper bound
    is tighter — anti-cheat for the marathon trophies."""
    started = to_utc(row.started_at)
    ended = to_utc(row.ended_at) or to_utc(row.last_seen_at)
    wall = int((ended - started).total_seconds()) if (
        started and ended and ended >= started
    ) else 0

    position_seconds = int((row.position_ticks or 0) / 10_000_000)
    runtime_seconds = int((row.duration_ticks or 0) / 10_000_000)

    candidates = [c for c in (wall, position_seconds, runtime_seconds) if c > 0]
    if not candidates:
        return 0
    return min(candidates)


def _normalize_library_name(name: str | None) -> str:
    return (name or "").strip().casefold()
