"""From when what a recalculation reads may miss something that counted in its time.

A date is worked out from what is left. Whatever was erased since, or went to somebody else, may
have counted: the steps after it would look later, or earlier, than they were. This is where the
traces of a loss are read, whichever rule asks. Any of them is enough, and a rule then dates
nothing from there on.

Most of these traces are XP a watched title brought, and a recalculation of the watch XP erases
them: it has to come after the doubts are read.
"""
from collections import defaultdict
from collections.abc import Collection, Iterable, Sequence
from datetime import datetime, timedelta
from itertools import batched
from string import digits

from sqlalchemy import (
    ColumnElement,
    Row,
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
from services.portal.playback_owner import load_bearers, played_by
from services.portal.xp import ACTIVITY_XP_ACTIONS, COMPLETION_MARK, WATCH_XP_ACTIONS

from ._player import ALWAYS, Need
from ._shared import Shared

_ON_THE_PLAYS = frozenset({Need.PLAYS, Need.BREAKS, Need.OTHERS})
# As many parameters as a question may hold, and to spare.
_AT_ONCE = 5000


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


_PLAY_OF_THE_GAIN = and_(PlaybackSession.item_id == _ITEM_PAID, or_(_OF_THE_TITLE, _OF_THE_PLAYBACK))


async def _gains_alone(db: AsyncSession) -> Sequence[Row]:
    """The gains whose play is no longer with whoever earned them: erased, or somebody else's now. A gain
    went to whoever watched the title, so the ledger and the plays have to agree."""
    profile, account = aliased(UserProfile), aliased(User)
    still_theirs = (
        select(PlaybackSession.id)
        .outerjoin(PlaybackCompletion, PlaybackCompletion.session_id == PlaybackSession.id)
        .where(played_by(PlaybackSession, profile.emby_user_id, account.username), _PLAY_OF_THE_GAIN)
        .exists()
    )
    return (await db.execute(
        select(XpLedger.id, XpLedger.user_id, XpLedger.created_at)
        .join(account, account.id == XpLedger.user_id)
        .outerjoin(profile, profile.user_id == XpLedger.user_id)
        .where(_WATCH_XP, ~still_theirs)
    )).all()


async def _plays_that_paid_another(db: AsyncSession, *alone: int) -> dict[tuple[str, str], set[str]]:
    """Of these gains, those that a play watched to the end would have brought: who it bears now -> their
    references."""
    found: dict[tuple[str, str], set[str]] = defaultdict(set)
    for some in batched(alone, _AT_ONCE, strict=False):
        for reference, emby_user_id, name in await db.execute(
            select(XpLedger.reference, PlaybackSession.user_id, PlaybackSession.user_name)
            .select_from(XpLedger).join(PlaybackSession, PlaybackSession.item_id == _ITEM_PAID)
            .outerjoin(PlaybackCompletion, PlaybackCompletion.session_id == PlaybackSession.id)
            .where(XpLedger.id.in_(some), PlaybackSession.completed_at.is_not(None), _PLAY_OF_THE_GAIN)
        ):
            found[emby_user_id, name].add(reference)
    return found


async def _hold_what_paid_another(shared: Shared, user_id: int, names: Collection[tuple[str, str]]) -> bool:
    """Whether plays of another are now theirs. Two members can watch a title the same day: a play that
    paid its player came from nobody."""
    paid_another = await shared.once(_plays_that_paid_another, *(gain.id for gain in await shared.once(_gains_alone)))
    references = set().union(*(paid_another.get(name, ()) for name in names))
    if not references:
        return False
    paid_them = await shared.db.scalars(
        select(XpLedger.reference).where(XpLedger.user_id == user_id, XpLedger.action.in_(tuple(WATCH_XP_ACTIONS.values())))
    )
    return not references <= set(paid_them)


def _begun_by(gains: Iterable[Row]) -> datetime | None:
    """A title watched over several evenings pays at the end of the last one."""
    moment = to_utc(min((gain.created_at for gain in gains), default=None))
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
