"""Says in the journal of a player that plays of theirs were erased, or went to somebody else, and when.

A trophy won before that may have rested on them. Those that had paid XP leave a gain without its play
(``trophy_rules._doubts``); an imported play, or one that was not watched to the end, leaves nothing.
"""
from collections.abc import Collection, Mapping
from datetime import datetime

from sqlalchemy import ColumnElement, func, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from constants.playback import AUDIO_ITEM_TYPES
from core.datetimes import to_utc
from models.playback_stats import PlaybackSession
from models.portal.audit import AdminAuditLog
from services.portal.admin_users_audit import record_audit
from services.portal.admin_users_constants import ACTION_USER_PLAYS_ERASED
from services.portal.playback_owner import load_bearers

# What a play bears of whoever watched it: their media server id, and their name there.
type _Bearer = tuple[str, str]


async def _count(db: AsyncSession, some: ColumnElement[bool]) -> dict[_Bearer, int]:
    """Music aside."""
    rows = await db.execute(
        select(PlaybackSession.user_id, PlaybackSession.user_name, func.count())
        .where(some, PlaybackSession.item_type.not_in(AUDIO_ITEM_TYPES))
        .group_by(PlaybackSession.user_id, PlaybackSession.user_name)
    )
    return {(emby_user_id, name): plays for emby_user_id, name, plays in rows}


async def _note(
    db: AsyncSession, lost: Mapping[_Bearer, int], theirs: Mapping[int, Collection[_Bearer]], *, admin_user_id: int | None,
) -> None:
    """One line for each account that loses some."""
    for account, bearers in sorted(theirs.items()):
        if plays := sum(lost.get(bearer, 0) for bearer in bearers):
            await record_audit(
                db, admin_user_id=admin_user_id, target_user_id=account, action=ACTION_USER_PLAYS_ERASED,
                payload={"plays": plays}, commit=False,
            )


async def note_erased_plays(db: AsyncSession, erased: ColumnElement[bool], *, admin_user_id: int | None) -> None:
    """Call it before they go: whose they are is read from them. The caller commits both together."""
    if lost := await _count(db, erased):
        await _note(db, lost, await load_bearers(db), admin_user_id=admin_user_id)


async def note_plays_left(db: AsyncSession, before: Mapping[int, Collection[_Bearer]], *, admin_user_id: int | None) -> None:
    """The same once accounts were linked to others of the media server: the plays stay with the one a member
    leaves, unless the name of the member still claims them. ``before``: ``load_bearers`` as it answered then."""
    await db.flush()
    after = await load_bearers(db)
    left = {account: {*bearers} - after.get(account, frozenset()) for account, bearers in before.items()}
    if some := {bearer for bearers in left.values() for bearer in bearers}:
        lost = await _count(db, tuple_(PlaybackSession.user_id, PlaybackSession.user_name).in_(sorted(some)))
        await _note(db, lost, left, admin_user_id=admin_user_id)


async def load_erasures(db: AsyncSession) -> dict[int, datetime]:
    """Account -> the last time some of its plays were erased."""
    rows = await db.execute(
        select(AdminAuditLog.target_user_id, func.max(AdminAuditLog.created_at))
        .where(AdminAuditLog.action == ACTION_USER_PLAYS_ERASED).group_by(AdminAuditLog.target_user_id)
    )
    return {account: at for account, moment in rows if (at := to_utc(moment))}
