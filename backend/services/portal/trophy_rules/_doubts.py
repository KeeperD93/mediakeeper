"""From when what a recalculation reads may miss something that counted in its time.

A date is worked out from what is left. Whatever was erased since, or went to somebody else, may
have counted: the steps after it would look later, or earlier, than they were. This is where the
traces of a loss are read, whichever rule asks. Any of them is enough, and a rule then dates
nothing from there on.

Most of these traces are XP a watched title brought, and a recalculation of the watch XP erases
them: it has to come after the doubts are read.
"""
from collections.abc import Collection
from datetime import datetime, timedelta
from string import digits

from sqlalchemy import (
    ColumnElement,
    String,
    and_,
    case,
    cast,
    extract,
    func,
    or_,
    select,
)
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from constants.playback import COMPLETION_WINDOW
from core.datetimes import to_utc
from models.playback_stats import PlaybackCompletion, PlaybackSession
from models.portal.profile import UserProfile
from models.portal.xp_ledger import XpLedger
from models.user import User
from services.portal._leaderboard_helpers import excluded_from_leaderboard
from services.portal.achievements_utils import PlayerIdentity
from services.portal.admin_users_constants import SOURCE_EMBY
from services.portal.gdpr_erased import is_erased, load_erased_identities
from services.portal.playback_owner import played_by
from services.portal.xp import ACTIVITY_XP_ACTIONS, COMPLETION_MARK, WATCH_XP_ACTIONS

from ._player import ALWAYS, Need

_ON_THE_PLAYS = frozenset({Need.PLAYS, Need.BREAKS, Need.OTHERS})


def _without_last(text: ColumnElement[str], count: int) -> ColumnElement[str]:
    return func.substr(text, 1, func.length(text) - count)


_WATCH_XP = XpLedger.action.in_(tuple(WATCH_XP_ACTIONS.values()))
# A gain names a title counted as watched, « film:c12 »: the reference ``completion_reference``
# gives it. The former rule named the item alone or, most often, with the day: « film:2026-03-10 ».
_NAMES_A_TITLE = XpLedger.reference.contains(COMPLETION_MARK, autoescape=True)
_ITEM_PAID = case(
    (_NAMES_A_TITLE, _without_last(func.rtrim(XpLedger.reference, digits), len(COMPLETION_MARK))),
    (XpLedger.reference.like("%:____-__-__"), _without_last(XpLedger.reference, len(":2026-03-10"))),
    else_=XpLedger.reference,
)
_OF_THE_TITLE = XpLedger.reference == PlaybackCompletion.item_id + COMPLETION_MARK + cast(PlaybackCompletion.id, String)
# The former rule paid when a playback closed: at once, unless the server was stopped meanwhile.
_OF_THE_PLAYBACK = and_(
    ~_NAMES_A_TITLE,
    PlaybackSession.started_at <= XpLedger.created_at,
    extract("epoch", XpLedger.created_at)
    - extract("epoch", func.coalesce(PlaybackSession.ended_at, PlaybackSession.last_seen_at))
    <= timedelta(days=1).total_seconds(),
)


async def find_doubts(
    db: AsyncSession, user_id: int, identity: PlayerIdentity, needs: Collection[Need],
) -> dict[Need, datetime]:
    """The moment each of ``needs`` stops being certain, for those that do."""
    doubts: dict[Need, datetime | None] = {}
    if not _ON_THE_PLAYS.isdisjoint(needs):
        shared = await _shared_ids(db)
        lost, lost_by_anybody, came = await _plays_gone(db, user_id, identity)
        # What came from somebody else brought plays that never paid, from any time.
        mixed = came or identity.emby_user_id in shared or await _bears_an_erased_name(db, identity)
        doubts[Need.PLAYS] = doubts[Need.BREAKS] = ALWAYS if mixed else lost
        doubts[Need.OTHERS] = ALWAYS if shared else lost_by_anybody
    if Need.PODIUMS in needs:
        doubts[Need.PODIUMS] = await _rival_gone_since(db)
    return {need: moment for need, moment in doubts.items() if moment}


async def _shared_ids(db: AsyncSession) -> set[str]:
    """The media server accounts several profiles hold, switched off included: who the plays
    belong to depends on which of them are live today."""
    return set((await db.execute(
        select(UserProfile.emby_user_id).where(UserProfile.emby_user_id.is_not(None))
        .group_by(UserProfile.emby_user_id).having(func.count() > 1)
    )).scalars())


async def _bears_an_erased_name(db: AsyncSession, identity: PlayerIdentity) -> bool:
    if not (erased := await load_erased_identities(db)):
        return False
    names = await db.execute(
        select(PlaybackSession.user_name).where(played_by(PlaybackSession, *identity)).distinct()
    )
    return any(is_erased(erased, None, name) for name in names.scalars())


def _play_paid(whose: ColumnElement[bool]) -> ColumnElement[bool]:
    """Whether the play a gain came from is still there, among those ``whose`` keeps."""
    return (
        select(PlaybackSession.id)
        .outerjoin(PlaybackCompletion, PlaybackCompletion.session_id == PlaybackSession.id)
        .where(whose, PlaybackSession.item_id == _ITEM_PAID, or_(_OF_THE_TITLE, _OF_THE_PLAYBACK))
        .exists()
    )


async def _plays_gone(
    db: AsyncSession, user_id: int, identity: PlayerIdentity,
) -> tuple[datetime | None, datetime | None, bool]:
    """From when plays of this player are gone, then plays of anybody, and whether some of another are
    now theirs. A gain went to whoever watched the title, so the ledger and the plays have to agree."""
    profile, account, own = aliased(UserProfile), aliased(User), aliased(XpLedger)
    # An id shared with a closed account: each is left the plays under its own name.
    by_its_owner = played_by(PlaybackSession, profile.emby_user_id, account.username, live=False)
    # Two members can watch a title the same day: a play that paid its player came from nobody.
    paid_here = select(own.id).where(own.user_id == user_id, own.reference == XpLedger.reference).exists()
    by_this_player = and_(played_by(PlaybackSession, *identity), PlaybackSession.completed_at.is_not(None))
    mine, anybody, came = (await db.execute(
        select(
            func.min(case((XpLedger.user_id == user_id, XpLedger.created_at))),
            func.min(XpLedger.created_at),
            func.max(case((and_(~paid_here, _play_paid(by_this_player)), 1), else_=0)),
        )
        .join(account, account.id == XpLedger.user_id)
        .outerjoin(profile, profile.user_id == XpLedger.user_id)
        .where(_WATCH_XP, ~_play_paid(by_its_owner))
    )).one()
    return _begun_by(mine), _begun_by(anybody), bool(came)


def _begun_by(paid_at: datetime | None) -> datetime | None:
    """A title watched over several evenings pays at the end of the last one."""
    moment = to_utc(paid_at)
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
