"""From when what a recalculation reads may miss something that counted in its time.

A date is worked out from what is left. Whatever was erased since, or went to somebody else, may
have counted: the steps after it would look later, or earlier, than they were. This is where the
traces of a loss are read, whichever rule asks. Any of them is enough, and a rule then dates
nothing from there on.
"""
from collections.abc import Collection
from datetime import datetime

from sqlalchemy import String, cast, exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.datetimes import to_utc
from models.playback_stats import PlaybackCompletion, PlaybackSession
from models.portal.profile import UserProfile
from models.portal.xp_ledger import XpLedger
from services.portal._leaderboard_helpers import excluded_from_leaderboard
from services.portal.achievements_utils import PlayerIdentity
from services.portal.admin_users_constants import SOURCE_EMBY
from services.portal.gdpr_erased import is_erased, load_erased_identities
from services.portal.playback_owner import played_by
from services.portal.xp import ACTIVITY_XP_ACTIONS, COMPLETION_MARK, WATCH_XP_ACTIONS

from ._player import ALWAYS, Need

_OF_THE_PLAYER = frozenset({Need.PLAYS, Need.BREAKS})
_WATCH_XP = XpLedger.action.in_(tuple(WATCH_XP_ACTIONS.values()))
# The gain a watched title brought: the reference ``completion_reference`` gives it.
_PAID = XpLedger.reference == PlaybackCompletion.item_id + COMPLETION_MARK + cast(PlaybackCompletion.id, String)


async def find_doubts(
    db: AsyncSession, user_id: int, identity: PlayerIdentity, needs: Collection[Need],
) -> dict[Need, datetime]:
    """The moment each of ``needs`` stops being certain, for those that do."""
    doubts: dict[Need, datetime] = {}
    if not _OF_THE_PLAYER.isdisjoint(needs) and await _plays_changed_hands(db, user_id, identity):
        doubts |= dict.fromkeys(_OF_THE_PLAYER, ALWAYS)
    if Need.OTHERS in needs and (await _shared_ids(db) or await _a_title_paid_is_gone(db)):
        doubts[Need.OTHERS] = ALWAYS
    if Need.PODIUMS in needs and (moment := await _rival_gone_since(db)):
        doubts[Need.PODIUMS] = moment
    return doubts


async def _found(db: AsyncSession, query) -> bool:
    return await db.scalar(query.limit(1)) is not None


async def _shared_ids(db: AsyncSession) -> set[str]:
    """The media server accounts several profiles hold, switched off included: who the plays
    belong to depends on which of them are live today."""
    return set((await db.execute(
        select(UserProfile.emby_user_id).where(UserProfile.emby_user_id.is_not(None))
        .group_by(UserProfile.emby_user_id).having(func.count() > 1)
    )).scalars())


async def _plays_changed_hands(db: AsyncSession, user_id: int, identity: PlayerIdentity) -> bool:
    """Whether some of the player's plays were erased, or were somebody else's before."""
    if identity.emby_user_id in await _shared_ids(db):
        return True
    plays, watched = played_by(PlaybackSession, *identity), played_by(PlaybackCompletion, *identity)
    if erased := await load_erased_identities(db):
        names = (await db.execute(select(PlaybackSession.user_name).where(plays).distinct())).scalars()
        if any(is_erased(erased, None, name) for name in names):
            return True
    # The XP of a title went to whoever watched it, so the ledger and the plays have to agree.
    theirs = XpLedger.user_id == user_id
    by_title = XpLedger.reference.contains(COMPLETION_MARK, autoescape=True)
    if await _found(db, select(XpLedger.id).where(theirs, _WATCH_XP, by_title, ~exists().where(_PAID, watched))):
        return True
    if await _found(db, select(XpLedger.id).join(PlaybackCompletion, _PAID).where(~theirs, _WATCH_XP, watched)):
        return True
    # Under the former rule a gain only names the item: gone when no play of it is left.
    paid = (await db.execute(select(XpLedger.reference).where(theirs, _WATCH_XP, ~by_title))).scalars()
    items = (await db.execute(select(PlaybackSession.item_id).where(plays).distinct())).scalars()
    return not {reference.partition(":")[0] for reference in paid} <= set(items)


async def _a_title_paid_is_gone(db: AsyncSession) -> bool:
    """Whether anybody lost a play: they may have been first, or there, or ahead."""
    return await _found(db, select(XpLedger.id).where(
        _WATCH_XP, XpLedger.reference.contains(COMPLETION_MARK, autoescape=True), ~exists().where(_PAID),
    ))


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
