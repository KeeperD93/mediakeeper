"""The figures of one year, each asked of whoever already answers for it."""
from datetime import datetime
from typing import Final

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.playback import TICKS_PER_SECOND
from constants.tmdb_media import TMDB_MEDIA_MOVIE, TMDB_MEDIA_TV
from models.playback_stats import PlaybackSession
from models.portal.profile import UserProfile
from models.user import User
from services.instance_time import get_instance_zone
from services.portal.exclusions import get_exclusion_filters
from services.portal.personal_utils import _playback_user_filter
from services.portal.profile_stats_playback import (
    compute_calendar_stats,
    compute_genre_stats,
    compute_media_type_ratio,
    compute_totals,
)
from services.portal.trophy_rules import EPISODE, RULES, Player, load_titles
from services.portal.trophy_rules._rows import PLAY_COLUMNS, play_of
from services.stats_aggregator._titles import title_rankings

from ._awards import best_rank, levels_gained, trophies_won, year_rankings
from ._moments import months_of, seconds_per_day, seconds_per_hour
from ._records import records_of
from ._rival import find_rival
from ._roots import roots_of
from ._titles import TitleKey, Titles
from ._viewer import Habits, viewer_kind
from ._years import Asked, year_to_open, years_watched

_FILMS_SEEN: Final[str] = "watch_movies"
_LONG_DAYS: Final[str] = "marathon_hours"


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

    asked = Asked(user.id, year, now, zone, theirs, excluded)
    plays, minutes = await compute_totals(db, asked.plays, excluded)
    calendar = await compute_calendar_stats(db, asked.plays, excluded, zone)
    player = await _player_of(db, asked)
    titles = Titles(player)
    days = seconds_per_day(player, year)
    hours = [_in_minutes(day) for day in seconds_per_hour(player)]
    roots = roots_of(player)
    # Without the account: when no title says its genres, the whole history would answer for the year.
    genres = await compute_genre_stats(db, None, None, asked.plays, excluded)
    ratio = await compute_media_type_ratio(db, asked.plays, excluded)
    months_ranked = await year_rankings(db, year, now, zone)
    review = {
        "years": years,
        "year": year,
        "in_progress": asked.in_progress,
        "minutes": minutes,
        "plays": plays,
        "movies": _value(_FILMS_SEEN, player),
        "episodes": len({player.apart(play) for play in player.finished if play.item_type == EPISODE}),
        "busiest_month": calendar["record_month"],
        "days": _in_minutes(days),
        "hours": hours,
        "months": months_of(player, days, year, titles),
        "genres": genres,
        "roots": roots.told(titles),
        "records": await records_of(db, asked, years, player, titles),
        "trophies": await trophies_won(db, user.id, asked.start, asked.end),
        "levels": await levels_gained(db, user.id, asked.start, asked.end),
        "best_rank": best_rank(user.id, months_ranked),
        # Who it is, the page only asks once the member wants to know.
        "has_rival": await find_rival(db, user.id, months_ranked) is not None,
        "viewer": viewer_kind(Habits(
            minutes=minutes, hours=hours, long_days=_value(_LONG_DAYS, player), roots=roots,
            movie_minutes=ratio["movie_minutes"], series_minutes=ratio["series_minutes"],
            genres=[genre["percentage"] for genre in genres],
        )),
    }
    rankings = await title_rankings(db, [asked.plays, *excluded])
    films = {TitleKey(TMDB_MEDIA_MOVIE, one["name"], one["item_id"]): one["ticks"] for one in rankings["top_movies"]}
    series = {TitleKey(TMDB_MEDIA_TV, one["name"]): one["ticks"] for one in rankings["top_series"]}
    for key in (*films, *series):
        titles.line(key)
    # Last: it may wait for TMDB, and gives the connection back before.
    await titles.name(db, lang)
    return review | {"top_movies": _favorites(films, titles), "top_series": _favorites(series, titles)}


async def _player_of(db: AsyncSession, asked: Asked) -> Player:
    """This member as the trophies know them, with the plays of the year alone."""
    played = (asked.plays, *asked.excluded)
    rows = await db.execute(
        select(*PLAY_COLUMNS).where(*played).order_by(PlaybackSession.started_at, PlaybackSession.id)
    )
    return Player(
        now=asked.now, zone=asked.zone, plays=[play_of(row, asked.zone) for row in rows],
        titles=await load_titles(db, and_(*played)),
    )


def _value(rule: str, player: Player) -> int:
    progress = RULES[rule].read(player)
    return progress.value if progress else 0


def _in_minutes(seconds: list[int]) -> list[int]:
    return [count // 60 for count in seconds]


def _favorites(ranked: dict[TitleKey, int], titles: Titles) -> list[dict]:
    return [
        titles.line(key) | {"minutes": ticks // TICKS_PER_SECOND // 60, "seen": titles.seen(key)}
        for key, ticks in ranked.items()
    ]
