"""Who is told what about the titles they keep an eye on."""
from collections import defaultdict
from collections.abc import Collection

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.notifications import NOTIF_FOLLOWED_SERIES
from constants.tmdb_media import TMDB_MEDIA_TV
from models.portal.follow import FollowedSeries, SeriesFollow
from models.portal.profile import UserProfile
from models.user import User
from services.portal.account_state import ACTIVE_ACCOUNT
from services.portal.notification_prefs import readers_of

# A title: its TMDB id and its kind, as a film and a series can carry the same id.
type TitleKey = tuple[int, str]


async def readers_among(db: AsyncSession, user_ids: Collection[int], *, hidden: bool) -> list[int]:
    """Of these members, those whose account is live. ``hidden``: the title was marked as adult, so
    whoever hides these is left out."""
    readers = (
        select(User.id).join(UserProfile, UserProfile.user_id == User.id)
        .where(User.id.in_(user_ids), ACTIVE_ACCOUNT).order_by(User.id)
    )
    if hidden:
        readers = readers.where(UserProfile.hide_adult.is_(False))
    return list(await db.scalars(readers))


async def followers_to_tell(db: AsyncSession, series: Collection[int]) -> dict[int, set[TitleKey]]:
    """By member, those of these series whose episodes they will be told about: nothing else has
    to tell them that the series is there. Not one they followed once it was, before anybody
    listed its episodes: these will be no news."""
    follows = (await db.execute(
        select(SeriesFollow.user_id, SeriesFollow.tmdb_id)
        .join(FollowedSeries, FollowedSeries.tmdb_id == SeriesFollow.tmdb_id)
        .where(SeriesFollow.tmdb_id.in_(series), FollowedSeries.known_episodes.is_not(None))
    )).all()
    readers = set(await readers_of(db, [follow.user_id for follow in follows], NOTIF_FOLLOWED_SERIES))
    told = defaultdict(set)
    for user_id, tmdb_id in follows:
        if user_id in readers:
            told[user_id].add((tmdb_id, TMDB_MEDIA_TV))
    return told
