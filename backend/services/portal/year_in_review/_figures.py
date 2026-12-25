"""The figures of one year, each asked of whoever already answers for it."""
from collections.abc import Sequence
from datetime import datetime, tzinfo
from typing import Final

from sqlalchemy import ColumnElement, and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.playback import TICKS_PER_SECOND
from constants.tmdb_media import TMDB_MEDIA_MOVIE, TMDB_MEDIA_TV
from core.datetimes import to_utc
from models.playback_stats import PlaybackSession
from models.portal.achievement import Achievement, UserAchievement
from models.portal.profile import UserProfile
from models.user import User
from services.instance_time import get_instance_zone
from services.portal.achievements_profile import _rarity_label
from services.portal.exclusions import get_exclusion_filters
from services.portal.media_title_localize import localize_titles
from services.portal.personal_utils import _playback_user_filter
from services.portal.profile_stats_playback import (
    compute_calendar_stats,
    compute_genre_stats,
    compute_totals,
)
from services.portal.trophy_rules import (
    EPISODE,
    RULES,
    Play,
    Player,
    load_player,
    load_titles,
)
from services.portal.trophy_rules._rows import PLAY_COLUMNS, play_of
from services.stats_aggregator._titles import title_rankings

from ._years import started_in, year_bounds, year_to_open, years_watched

_FILMS_SEEN: Final[str] = "watch_movies"
_LEVEL: Final[str] = "profile_level"
# Trophies shown by name, the hardest first: the others are only counted.
_TROPHIES_NAMED: Final[int] = 6


async def get_year_in_review(
    db: AsyncSession, user: User, profile: UserProfile, year: int | None = None, *, lang: str = "fr",
) -> dict | None:
    """``year``, or the one to open on. ``None`` for a year this member watched nothing in; one who
    never watched anything has no year at all, and is told so."""
    zone = await get_instance_zone(db)
    now = datetime.now(zone)
    excluded = await get_exclusion_filters(db)
    theirs = _playback_user_filter(user, profile)
    years = await years_watched(db, (theirs, *excluded), now, zone)
    if year is None:
        if not years:
            return {"years": [], "year": None}
        year = year_to_open(years, now)
    elif year not in years:
        return None

    that_year = and_(theirs, *started_in(year, zone))
    _, minutes = await compute_totals(db, that_year, excluded)
    calendar = await compute_calendar_stats(db, that_year, excluded, zone)
    # Without the account: when no title says its genres, the whole history would answer for the year.
    genres = await compute_genre_stats(db, None, None, that_year, excluded)
    player = await _player_of(db, (that_year, *excluded), now, zone)
    films_seen = RULES[_FILMS_SEEN].read(player)
    review = {
        "years": years,
        "year": year,
        "in_progress": year == now.year,
        "minutes": minutes,
        "movies": films_seen.value if films_seen else 0,
        "episodes": len({player.apart(play) for play in player.finished if play.item_type == EPISODE}),
        "busiest_month": calendar["record_month"],
        "genres": genres,
        "trophies": await _trophies(db, user.id, *year_bounds(year, zone)),
        "levels": await _levels(db, user.id, *year_bounds(year, zone)),
    }
    rankings = await title_rankings(db, [that_year, *excluded])
    films = [_favorite(entry, TMDB_MEDIA_MOVIE, player) for entry in rankings["top_movies"]]
    series = [_favorite(entry, TMDB_MEDIA_TV, player) for entry in rankings["top_series"]]
    # Last: it may wait for TMDB, and gives the connection back before.
    named = await localize_titles(db, [*films, *series], lang, item_key="emby_item_id")
    return review | {"top_movies": named[:len(films)], "top_series": named[len(films):]}


async def _player_of(
    db: AsyncSession, played: Sequence[ColumnElement[bool]], now: datetime, zone: tzinfo,
) -> Player:
    """This member as the trophies know them, with the plays of the year alone."""
    rows = await db.execute(
        select(*PLAY_COLUMNS).where(*played).order_by(PlaybackSession.started_at, PlaybackSession.id)
    )
    return Player(
        now=now, zone=zone, plays=[play_of(row, zone) for row in rows], titles=await load_titles(db, and_(*played)),
    )


def _plays_of(entry: dict, media_type: str, player: Player) -> list[Play]:
    """Those one line of the rankings adds up."""
    if media_type == TMDB_MEDIA_TV:
        return [play for play in player.plays if play.item_type == EPISODE and play.series_name == entry["name"]]
    return [play for play in player.plays if play.item_id == entry["item_id"] and play.item_name == entry["name"]]


def _favorite(entry: dict, media_type: str, player: Player) -> dict:
    """A line of the rankings with its page and its poster, once a play proves which title it was: a
    media server installed again gives its ids to others."""
    line = {
        "title": entry["name"],
        "media_type": media_type,
        "tmdb_id": None,
        "emby_item_id": None,
        "poster_url": None,
        "minutes": entry["ticks"] // TICKS_PER_SECOND // 60,
    }
    for play in reversed(_plays_of(entry, media_type, player)):
        if title := player.title_of(play):
            line["tmdb_id"] = title.tmdb_id
            if not title.removed:
                line |= {"emby_item_id": play.index_id, "poster_url": f"/api/emby/image/{play.index_id}?type=Primary"}
            break
    return line


async def _trophies(db: AsyncSession, user_id: int, start: datetime, end: datetime) -> dict:
    """Those won between the two moments. One without a date is of no year."""
    won = (await db.execute(
        select(Achievement.id, Achievement.name_key, Achievement.icon, Achievement.tier, Achievement.next_tier_id)
        .join(UserAchievement, UserAchievement.achievement_id == Achievement.id)
        .where(
            UserAchievement.user_id == user_id, UserAchievement.unlocked.is_(True),
            UserAchievement.unlocked_at >= start, UserAchievement.unlocked_at < end,
        )
        .order_by(Achievement.tier.desc(), UserAchievement.unlocked_at, Achievement.id)
    )).all()
    ids = {trophy.id for trophy in won}
    # The tiers of a trophy share its name: the last one won speaks for them.
    named = [trophy for trophy in won if trophy.next_tier_id not in ids][:_TROPHIES_NAMED]
    return {
        "count": len(won),
        "hardest": [
            {
                "id": trophy.id, "name_key": trophy.name_key, "icon": trophy.icon, "rarity": _rarity_label(trophy.tier),
            } for trophy in named
        ],
    }


async def _levels(db: AsyncSession, user_id: int, start: datetime, end: datetime) -> dict | None:
    """How many levels were gained between the two moments, and the one held at the end. ``None``
    when the XP kept does not say when each was reached: a level is then of no certain year."""
    player = await load_player(db, user_id, [_LEVEL], dated=True)
    progress = RULES[_LEVEL].read(player) if player else None
    # The first level is where everybody starts: it has no date.
    reached = progress.steps[1:] if progress else ()
    dated = [at for moment in reached if (at := to_utc(moment))]
    if len(dated) < len(reached):
        return None
    return {"gained": sum(start <= at < end for at in dated), "reached": 1 + sum(at < end for at in dated)}
