"""The titles the Surprise button draws from, one pool for each of its tabs.

A genre is told by the number TMDB gives it, which the index of the library keeps for each title: the
name Emby gives it follows the language the server was set to. That name only serves a title whose
numbers are not known, or that TMDB files under nothing, and is read in French and in English.
"""
import random
from typing import NamedTuple

from sqlalchemy import String, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.tmdb_media import (
    TMDB_GENRE_ANIMATION,
    TMDB_GENRE_DOCUMENTARY,
    TMDB_MEDIA_MOVIE,
    TMDB_MEDIA_TV,
)
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from services.portal.available import fetch_items, present
from services.portal.personal_utils import TMDB_GENRE_NAME_TO_ID

_FIELDS = "ProviderIds,Overview,PremiereDate,RunTimeTicks,CommunityRating,Genres"
_EMBY_TYPE = {TMDB_MEDIA_MOVIE: "Movie", TMDB_MEDIA_TV: "Series"}
_GENRE_OF_NAME = {name.lower(): number for name, number in TMDB_GENRE_NAME_TO_ID.items()}


class _Kind(NamedTuple):
    media: tuple[str, ...]
    genre: int | None = None
    without: frozenset[int] = frozenset()

    def takes(self, genres: set[int]) -> bool:
        return (self.genre is None or self.genre in genres) and genres.isdisjoint(self.without)


_FILMED = frozenset({TMDB_GENRE_ANIMATION, TMDB_GENRE_DOCUMENTARY})
_NO_DOCUMENTARY = frozenset({TMDB_GENRE_DOCUMENTARY})
# Each title is in one of them only.
_KINDS = {
    "movie": _Kind((TMDB_MEDIA_MOVIE,), without=_FILMED),
    "animation": _Kind((TMDB_MEDIA_MOVIE,), TMDB_GENRE_ANIMATION, _NO_DOCUMENTARY),
    "tv": _Kind((TMDB_MEDIA_TV,), without=_FILMED),
    "manga": _Kind((TMDB_MEDIA_TV,), TMDB_GENRE_ANIMATION, _NO_DOCUMENTARY),
    "documentary": _Kind((TMDB_MEDIA_MOVIE, TMDB_MEDIA_TV), TMDB_GENRE_DOCUMENTARY),
}


async def get_surprise_pool(db: AsyncSession, kind: str, limit: int = 50) -> list[dict]:
    """Up to ``limit`` titles of ``kind`` drawn at random, ready to be shown."""
    wanted = _KINDS[kind]
    drawn = {item["Id"]: item for item in [
        *await _known_by_number(db, wanted, limit), *await _found_by_name(db, wanted, limit),
    ]}
    return await present(db, random.sample(list(drawn.values()), min(limit, len(drawn))))  # noqa: S311


async def _known_by_number(db: AsyncSession, wanted: _Kind, limit: int) -> list[dict]:
    """Titles whose numbers say they are of this kind."""
    # "[16, 99]" as ",16,99,": no number is taken for a part of another.
    numbers = "," + func.replace(func.replace(func.replace(
        cast(EmbyTmdbIndex.genre_ids, String), " ", ""), "[", ""), "]", "") + ","
    query = select(EmbyTmdbIndex.emby_item_id).where(
        EmbyTmdbIndex.media_type.in_(wanted.media), EmbyTmdbIndex.genre_ids.is_not(None), numbers != ",,",
        *(~numbers.contains(f",{genre},") for genre in wanted.without),
    )
    if wanted.genre:
        query = query.where(numbers.contains(f",{wanted.genre},"))
    ids = (await db.scalars(query.order_by(func.random()).limit(limit))).all()
    return await fetch_items(db, {"Ids": ",".join(ids), "Fields": _FIELDS}) if ids else []


async def _found_by_name(db: AsyncSession, wanted: _Kind, limit: int) -> list[dict]:
    """Titles Emby draws, but for those whose numbers, or else the names of their genres, say otherwise."""
    params = {
        "IncludeItemTypes": ",".join(_EMBY_TYPE[media] for media in wanted.media),
        "SortBy": "Random",
        "Recursive": "true",
        "Limit": str(limit),
        "Fields": _FIELDS,
    }
    if wanted.genre:
        params["Genres"] = "|".join(name for name, number in TMDB_GENRE_NAME_TO_ID.items() if number == wanted.genre)
    items = await fetch_items(db, params)
    numbers = dict((await db.execute(
        select(EmbyTmdbIndex.emby_item_id, EmbyTmdbIndex.genre_ids).where(
            EmbyTmdbIndex.emby_item_id.in_([item["Id"] for item in items]), EmbyTmdbIndex.genre_ids.is_not(None),
        )
    )).all()) if items else {}
    return [item for item in items if wanted.takes(_genres_of(item, numbers.get(item["Id"])))]


def _genres_of(item: dict, numbers: list[int] | None) -> set[int]:
    if numbers:
        return set(numbers)
    return {_GENRE_OF_NAME[name.lower()] for name in item.get("Genres") or [] if name.lower() in _GENRE_OF_NAME}
