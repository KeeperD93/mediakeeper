"""From when what a recalculation reads may miss something that counted in its time.

A date is worked out from what is left. Whatever was erased since, or went to somebody else, may
have counted: the steps after it would look later, or earlier, than they were. This is where the
traces of a loss are read, whichever rule asks. Any of them is enough, and a rule then dates
nothing from there on.

Most of these traces are XP a watched title brought. A recalculation erases them, but for its journal: whatever
recalculates more reads the doubts first.
"""
from collections import defaultdict
from collections.abc import Collection, Iterable
from datetime import datetime, timedelta
from itertools import batched
from string import digits
from typing import NamedTuple

from sqlalchemy import (
    ColumnElement,
    String,
    and_,
    case,
    cast,
    column,
    extract,
    func,
    or_,
    select,
    values,
)
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from constants.full_recalc import LAST_TRACES
from constants.playback import COMPLETION_WINDOW
from core.datetimes import assume_utc, to_utc
from models.playback_stats import PlaybackCompletion, PlaybackSession
from models.portal.audit import AdminAuditLog
from models.portal.profile import UserProfile
from models.portal.xp_ledger import XpLedger
from models.user import User
from services.portal._leaderboard_helpers import excluded_from_leaderboard
from services.portal.achievements_utils import PlayerIdentity
from services.portal.admin_users_constants import (
    ACTION_DEBUG_FULL_RECALC_PLAYER,
    ACTION_DEBUG_WATCH_XP_RECALC_PLAYER,
    SOURCE_EMBY,
)
from services.portal.gdpr_erased import is_erased, load_erased_identities
from services.portal.playback_owner import load_bearers, played_by
from services.portal.xp import ACTIVITY_XP_ACTIONS, COMPLETION_MARK, WATCH_XP_ACTIONS

from ._player import ALWAYS, Need
from ._shared import Shared

_ON_THE_PLAYS = frozenset({Need.PLAYS, Need.BREAKS, Need.OTHERS})
_WATCH_XP = tuple(WATCH_XP_ACTIONS.values())
# A question holds so many parameters: one for an id, five for a row of the journal.
_IDS_AT_ONCE, _ROWS_AT_ONCE = 5000, 1000


def _without_last(text: ColumnElement[str], count: int) -> ColumnElement[str]:
    return func.substr(text, 1, func.length(text) - count)


# The columns of a gain: a row of the ledger, or one the journal kept (``_from_the_journal``).
type _Gains = type[XpLedger]


def _item_paid(gain: _Gains) -> ColumnElement[str]:
    """A gain names a title counted as watched, « film:c12 »: the reference ``completion_reference``
    gives it. The former rule named the item alone or, most often, with the day: « film:2026-03-10 »."""
    return case(
        (_names_a_title(gain), _without_last(func.rtrim(gain.reference, digits), len(COMPLETION_MARK))),
        (gain.reference.like("%:____-__-__"), _without_last(gain.reference, len(":2026-03-10"))),
        else_=gain.reference,
    )


def _names_a_title(gain: _Gains) -> ColumnElement[bool]:
    return gain.reference.contains(COMPLETION_MARK, autoescape=True)


def _of_the_gain(gain: _Gains) -> ColumnElement[bool]:
    """The play, joined to what it finished, that brought ``gain``."""
    of_the_title = gain.reference == PlaybackCompletion.item_id + COMPLETION_MARK + cast(PlaybackCompletion.id, String)
    # The former rule paid when a playback closed: at once, unless the server was stopped meanwhile.
    of_the_playback = and_(
        ~_names_a_title(gain),
        PlaybackSession.started_at <= gain.created_at,
        extract("epoch", gain.created_at)
        - extract("epoch", func.coalesce(PlaybackSession.ended_at, PlaybackSession.last_seen_at))
        <= timedelta(days=1).total_seconds(),
    )
    return and_(PlaybackSession.item_id == _item_paid(gain), or_(of_the_title, of_the_playback))


async def find_doubts(
    shared: Shared, user_id: int, identity: PlayerIdentity, needs: Collection[Need],
) -> dict[Need, datetime]:
    """The moment each of ``needs`` stops being certain, for those that do."""
    doubts: dict[Need, datetime | None] = {}
    if not _ON_THE_PLAYS.isdisjoint(needs):
        ids = await shared.once(_shared_ids)
        names = (await shared.once(load_bearers)).get(user_id, frozenset())
        alone = await shared.once(_gains_alone)
        # What came from somebody else brought plays that never paid, from any time.
        mixed = (
            identity.emby_user_id in ids or await _bears_an_erased_name(shared, names)
            or await _hold_what_paid_another(shared, user_id, names)
        )
        doubts[Need.PLAYS] = doubts[Need.BREAKS] = ALWAYS if mixed else _begun_by(gain for gain in alone if gain.user_id == user_id)
        doubts[Need.OTHERS] = ALWAYS if ids else _begun_by(alone)
    if Need.PODIUMS in needs:
        doubts[Need.PODIUMS] = await shared.once(_rival_gone_since)
    return {need: moment for need, moment in doubts.items() if moment}


async def _shared_ids(db: AsyncSession) -> set[str]:
    """The media server accounts several profiles hold, switched off included: who the plays
    belong to depends on which of them are live today."""
    return set((await db.execute(
        select(UserProfile.emby_user_id).where(UserProfile.emby_user_id.is_not(None))
        .group_by(UserProfile.emby_user_id).having(func.count() > 1)
    )).scalars())


async def _bears_an_erased_name(shared: Shared, names: Collection[tuple[str, str]]) -> bool:
    erased = await shared.once(load_erased_identities)
    return any(is_erased(erased, None, name) for _, name in names)


class _Gain(NamedTuple):
    """XP a watched title brought, whose play is no longer with whoever earned it: erased, or somebody else's
    now. A gain went to whoever watched the title, so the ledger and the plays have to agree."""

    user_id: int
    reference: str
    created_at: datetime
    # Who the plays watched to the end that would bring it bear today.
    borne_by: frozenset[tuple[str, str]]


async def _gains_alone(db: AsyncSession) -> list[_Gain]:
    alone = await _alone_among(db, XpLedger)
    for some in batched(await _made_again(db), _ROWS_AT_ONCE, strict=False):
        alone += await _alone_among(db, _from_the_journal(some))
    return alone


async def _alone_among(db: AsyncSession, gain: _Gains) -> list[_Gain]:
    profile, account = aliased(UserProfile), aliased(User)
    still_theirs = (
        select(PlaybackSession.id)
        .outerjoin(PlaybackCompletion, PlaybackCompletion.session_id == PlaybackSession.id)
        .where(played_by(PlaybackSession, profile.emby_user_id, account.username), _of_the_gain(gain))
        .exists()
    )
    alone = (await db.execute(
        select(gain.id, gain.user_id, gain.reference, gain.created_at)
        .join(account, account.id == gain.user_id)
        .outerjoin(profile, profile.user_id == gain.user_id)
        .where(gain.action.in_(_WATCH_XP), ~still_theirs)
    )).all()
    borne_by: dict[int, set[tuple[str, str]]] = defaultdict(set)
    for some in batched((row.id for row in alone), _IDS_AT_ONCE, strict=False):
        for gain_id, emby_user_id, name in await db.execute(
            select(gain.id, PlaybackSession.user_id, PlaybackSession.user_name)
            .select_from(gain).join(PlaybackSession, PlaybackSession.item_id == _item_paid(gain))
            .outerjoin(PlaybackCompletion, PlaybackCompletion.session_id == PlaybackSession.id)
            .where(gain.id.in_(some), PlaybackSession.completed_at.is_not(None), _of_the_gain(gain))
        ):
            borne_by[gain_id].add((emby_user_id, name))
    return [_Gain(row.user_id, row.reference, _moment(row.created_at), frozenset(borne_by[row.id])) for row in alone]


def _moment(value: datetime) -> datetime:
    """SQLite gives it without its zone."""
    return assume_utc(value) or value


async def _made_again(db: AsyncSession) -> list[dict]:
    """The watch XP that a recalculation took back, as its journal has it: the proof of what was lost before. That of
    everything keeps the rows that are one alone."""
    entries = await db.execute(
        select(AdminAuditLog.target_user_id, AdminAuditLog.payload)
        .where(AdminAuditLog.action.in_((ACTION_DEBUG_WATCH_XP_RECALC_PLAYER, ACTION_DEBUG_FULL_RECALC_PLAYER))).order_by(AdminAuditLog.id)
    )
    rows = (
        {"user_id": user_id, "action": row["action"], "reference": row["reference"], "created_at": datetime.fromisoformat(row["created_at"])}
        for user_id, payload in entries if payload
        for row in ((payload.get("undo") or {}).get("deleted", ()) or payload.get(LAST_TRACES, ())) if row["created_at"]
    )
    return [{"id": number, **row} for number, row in enumerate(rows, 1)]


async def load_lost_gains(shared: Shared) -> frozenset[str]:
    """What the rows of watch XP name whose play is no longer with whoever it paid."""
    return frozenset(gain.reference for gain in await shared.once(_gains_alone))


def _from_the_journal(rows: Iterable[dict]) -> _Gains:
    columns = [column(name, XpLedger.__table__.c[name].type) for name in ("id", "user_id", "action", "reference", "created_at")]
    told = values(*columns, name="told").data([tuple(row[one.name] for one in columns) for row in rows])
    return aliased(XpLedger, told.cte("made_again"), adapt_on_names=True)


async def _hold_what_paid_another(shared: Shared, user_id: int, names: Collection[tuple[str, str]]) -> bool:
    """Whether plays of another are now theirs. Two members can watch a title the same day: a play that
    paid its player came from nobody."""
    references = {gain.reference for gain in await shared.once(_gains_alone) if not gain.borne_by.isdisjoint(names)}
    if not references:
        return False
    paid_them = {row["reference"] for row in await shared.once(_made_again) if row["user_id"] == user_id} | set(await shared.db.scalars(
        select(XpLedger.reference).where(XpLedger.user_id == user_id, XpLedger.action.in_(_WATCH_XP))
    ))
    return not references <= paid_them


def _begun_by(gains: Iterable[_Gain]) -> datetime | None:
    """A title watched over several evenings pays at the end of the last one."""
    moment = min((gain.created_at for gain in gains), default=None)
    return moment and moment - COMPLETION_WINDOW


async def _rival_gone_since(db: AsyncSession) -> datetime | None:
    """When somebody the ranking leaves out today first earned XP: gone private, switched off or
    deleted, they may have been ahead until then. An erased account took its XP along."""
    if await load_erased_identities(db):
        return ALWAYS
    return to_utc(await db.scalar(
        select(func.min(XpLedger.created_at)).join(UserProfile, UserProfile.user_id == XpLedger.user_id).where(
            XpLedger.action.in_(ACTIVITY_XP_ACTIONS), UserProfile.source == SOURCE_EMBY,
            XpLedger.user_id.in_(await excluded_from_leaderboard(db)),
        )
    ))
