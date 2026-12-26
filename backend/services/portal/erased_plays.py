"""Says in the journal that plays of a player, or of nobody here, were erased or went to somebody else, and when.

A trophy won before that may have rested on them. Those that had paid XP leave a gain without its play
(``trophy_rules._doubts``); an imported play, or one that was not watched to the end, leaves nothing.
"""
from collections.abc import Collection, Mapping
from datetime import datetime
from typing import NamedTuple

from sqlalchemy import ColumnElement, case, func, select, tuple_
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


class _Lost(NamedTuple):
    plays: int
    # The start of the first of them whose time was measured.
    measured_since: datetime | None


async def _count(db: AsyncSession, some: ColumnElement[bool]) -> dict[_Bearer, _Lost]:
    """Music aside."""
    rows = await db.execute(
        select(
            PlaybackSession.user_id, PlaybackSession.user_name, func.count(),
            func.min(case((PlaybackSession.measured.is_(True), PlaybackSession.started_at))),
        )
        .where(some, PlaybackSession.item_type.not_in(AUDIO_ITEM_TYPES))
        .group_by(PlaybackSession.user_id, PlaybackSession.user_name)
    )
    return {(emby_user_id, name): _Lost(plays, to_utc(first)) for emby_user_id, name, plays, first in rows}


async def _note(
    db: AsyncSession, lost: Mapping[_Bearer, _Lost], theirs: Mapping[int, Collection[_Bearer]], *, admin_user_id: int | None,
) -> None:
    """One line for each account that loses some, and one that names nobody for the plays nobody here had: a trophy
    that looks at the others may have rested on them as well."""
    somebodys = {bearer for bearers in theirs.values() for bearer in bearers}
    for account, bearers in (*sorted(theirs.items()), (None, lost.keys() - somebodys)):
        if some := [lost[bearer] for bearer in bearers if bearer in lost]:
            measured_since = min((one.measured_since for one in some if one.measured_since), default=None)
            await record_audit(
                db, admin_user_id=admin_user_id, target_user_id=account, action=ACTION_USER_PLAYS_ERASED, commit=False,
                payload={"plays": sum(one.plays for one in some)} | ({"measured_since": measured_since.isoformat()} if measured_since else {}),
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


async def load_erasures(db: AsyncSession) -> dict[int | None, datetime]:
    """Account -> the last time some of its plays were erased; ``None`` for those nobody here had."""
    rows = await db.execute(
        select(AdminAuditLog.target_user_id, func.max(AdminAuditLog.created_at))
        .where(AdminAuditLog.action == ACTION_USER_PLAYS_ERASED).group_by(AdminAuditLog.target_user_id)
    )
    return {account: at for account, moment in rows if (at := to_utc(moment))}


async def load_measured_since(db: AsyncSession) -> datetime | None:
    """When the time watched began to be measured: the start of the first play that was, erased or not."""
    first = to_utc(await db.scalar(select(func.min(PlaybackSession.started_at)).where(PlaybackSession.measured.is_(True))))
    erased = await db.scalars(select(AdminAuditLog.payload).where(AdminAuditLog.action == ACTION_USER_PLAYS_ERASED))
    told = [datetime.fromisoformat(moment) for payload in erased if (moment := (payload or {}).get("measured_since"))]
    return min([*told, *([first] if first else [])], default=None)
