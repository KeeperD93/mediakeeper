"""Says in the journal of a player that plays of theirs were erased, and when.

A trophy won before that may have rested on them. Those that had paid XP leave a gain without its play
(``trophy_rules._doubts``); an imported play, or one that was not watched to the end, leaves nothing.
"""
from datetime import datetime

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.playback import AUDIO_ITEM_TYPES
from core.datetimes import to_utc
from models.playback_stats import PlaybackSession
from models.portal.audit import AdminAuditLog
from services.portal.admin_users_audit import record_audit
from services.portal.admin_users_constants import ACTION_USER_PLAYS_ERASED
from services.portal.playback_owner import load_bearers


async def note_erased_plays(db: AsyncSession, erased: ColumnElement[bool], *, admin_user_id: int | None) -> None:
    """One line for each account that loses some, music aside. Call it before they go: whose they are is
    read from them. The caller commits both together."""
    lost = {
        (emby_user_id, name): plays for emby_user_id, name, plays in await db.execute(
            select(PlaybackSession.user_id, PlaybackSession.user_name, func.count())
            .where(erased, PlaybackSession.item_type.not_in(AUDIO_ITEM_TYPES))
            .group_by(PlaybackSession.user_id, PlaybackSession.user_name)
        )
    }
    if not lost:
        return
    for account, bearers in sorted((await load_bearers(db)).items()):
        if plays := sum(lost.get(bearer, 0) for bearer in bearers):
            await record_audit(
                db, admin_user_id=admin_user_id, target_user_id=account, action=ACTION_USER_PLAYS_ERASED,
                payload={"plays": plays}, commit=False,
            )


async def load_erasures(db: AsyncSession) -> dict[int, datetime]:
    """Account -> the last time some of its plays were erased."""
    rows = await db.execute(
        select(AdminAuditLog.target_user_id, func.max(AdminAuditLog.created_at))
        .where(AdminAuditLog.action == ACTION_USER_PLAYS_ERASED).group_by(AdminAuditLog.target_user_id)
    )
    return {account: at for account, moment in rows if (at := to_utc(moment))}
