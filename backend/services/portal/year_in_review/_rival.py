"""The rival of a year: whom a member kept ending one place away from, month after month."""
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Final

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.portal.achievement import UserAchievement
from models.portal.profile import UserProfile
from models.user import User
from services.instance_time import get_instance_zone
from services.portal.account_state import SEEN_BY_MEMBERS
from services.portal.exclusions import get_exclusion_filters
from services.portal.personal_utils import _playback_user_filter
from services.portal.profile_serializers import serialize_public_profile

from ._awards import Rankings, year_rankings
from ._years import year_bounds, years_watched

_LEAST_MONTHS: Final[int] = 3
# What the public profile of the rival already shows, and the scene with it.
_SHOWN: Final[tuple[str, ...]] = ("user_id", "display_name", "avatar_url", "avatar_effect", "tier")


@dataclass
class Duel:
    """The finished months two members were ranked in together."""

    together: int = 0
    # One place away, or level.
    close: int = 0
    # Of these, for the first place, and the XP that made the difference in all of them.
    for_first: int = 0
    gap: int = 0
    # Months each ended before the other.
    ahead: list[int] = field(default_factory=lambda: [0, 0])


def _duels(user_id: int, rankings: Rankings) -> dict[int, Duel]:
    duels: dict[int, Duel] = {}
    for entries in rankings.values():
        mine = next((entry for entry in entries if entry.user_id == user_id), None)
        if mine is None:
            continue
        for theirs in entries:
            if theirs is mine:
                continue
            duel = duels.setdefault(theirs.user_id, Duel())
            duel.together += 1
            if abs(mine.rank - theirs.rank) <= 1:
                duel.close += 1
                duel.gap += abs(mine.xp - theirs.xp)
                duel.for_first += min(mine.rank, theirs.rank) == 1
            if mine.rank != theirs.rank:
                duel.ahead[mine.rank > theirs.rank] += 1
    return duels


def _closest_first(duels: dict[int, Duel]) -> list[int]:
    contenders = {
        user_id: duel for user_id, duel in duels.items() if duel.together >= _LEAST_MONTHS and duel.close
    }
    return sorted(contenders, key=lambda one: (-contenders[one].close, -contenders[one].for_first, contenders[one].gap, one))


async def find_rival(db: AsyncSession, user_id: int, rankings: Rankings) -> tuple[UserProfile, Duel] | None:
    """The first of them whose profile the members can open today: one gone private, or closed, leaves the
    place to the next."""
    duels = _duels(user_id, rankings)
    contenders = _closest_first(duels)
    seen = {profile.user_id: profile for profile in await _open_profiles(db, contenders)}
    return next(((seen[one], duels[one]) for one in contenders if one in seen), None)


async def _open_profiles(db: AsyncSession, user_ids: Iterable[int]) -> list[UserProfile]:
    rows = await db.scalars(
        select(UserProfile).join(User, User.id == UserProfile.user_id)
        .where(UserProfile.user_id.in_(user_ids), SEEN_BY_MEMBERS)
    )
    return list(rows)


async def get_rival(
    db: AsyncSession, user: User, profile: UserProfile, year: int, *, lang: str = "fr",
) -> dict | None:
    """Nothing here says more of the rival than their public profile does, their place of each month aside,
    that the ranking showed to everybody."""
    zone = await get_instance_zone(db)
    now = datetime.now(zone)
    played = (_playback_user_filter(user, profile), *await get_exclusion_filters(db))
    if year not in await years_watched(db, played, now, zone):
        return None
    found = await find_rival(db, user.id, await year_rankings(db, year, now, zone))
    if not found:
        return None
    rival, duel = found
    shown = serialize_public_profile(rival, lang=lang)
    return {key: shown[key] for key in _SHOWN} | {
        "months_together": duel.together,
        "months_apart": duel.close,
        "duel": {
            "months_ahead": duel.ahead,
            "trophies": await _trophies_counted(db, [user.id, rival.user_id], *year_bounds(year, zone)),
            "level": [profile.level, rival.level],
        },
    }


async def _trophies_counted(db: AsyncSession, user_ids: list[int], start: datetime, end: datetime) -> list[int]:
    """How many each won between the two moments, in the same order."""
    rows = await db.execute(
        select(UserAchievement.user_id, func.count(UserAchievement.id)).where(
            UserAchievement.user_id.in_(user_ids), UserAchievement.unlocked.is_(True),
            UserAchievement.unlocked_at >= start, UserAchievement.unlocked_at < end,
        ).group_by(UserAchievement.user_id)
    )
    counts = {user_id: count for user_id, count in rows.all()}
    return [counts.get(user_id, 0) for user_id in user_ids]
