"""Which plays belong to a title: a page knows it by its TMDB number, the history by the
ids and the names of the media server."""
import asyncio
import logging
from dataclasses import dataclass

from sqlalchemy import ColumnElement, and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.emby_errors import EMBY_UNREACHABLE
from constants.tmdb_media import TMDB_MEDIA_MOVIE
from core.database import release_connection
from core.errors import CodedError
from core.http_client import get_internal_client
from models.playback_stats import PlaybackSession
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from services.emby import _get_emby_config

logger = logging.getLogger("mediakeeper.portal.title_plays")

# One episode, whichever file was played: its season and number, else its own id.
EpisodeKey = tuple[int, int] | str


@dataclass(frozen=True)
class TitlePlays:
    clause: ColumnElement[bool]
    # The episodes of a series the library holds, ``None`` when it could not say.
    episodes: frozenset[EpisodeKey] | None = None


def episode_key(season: int | None, number: int | None, item_id: str) -> EpisodeKey | None:
    """Two versions of an episode, or a recreated one, share a key. ``None`` for a special:
    as on the profile pages, a series is complete without them."""
    if season == 0:
        return None
    return item_id if season is None or number is None else (season, number)


async def _library_entries(
    db: AsyncSession, media_type: str, tmdb_id: int,
) -> tuple[list[str], set[str], bool]:
    """The title's ids, the names that are its alone, and whether another title bears one."""
    entries = (await db.execute(
        select(EmbyTmdbIndex.emby_item_id, EmbyTmdbIndex.title).where(
            EmbyTmdbIndex.tmdb_id == tmdb_id, EmbyTmdbIndex.media_type == media_type,
        )
    )).all()
    names = {entry.title for entry in entries if entry.title}
    namesakes = set((await db.execute(
        select(EmbyTmdbIndex.title).where(
            EmbyTmdbIndex.title.in_(names),
            EmbyTmdbIndex.media_type == media_type,
            EmbyTmdbIndex.tmdb_id != tmdb_id,
        )
    )).scalars())
    return [entry.emby_item_id for entry in entries], names - namesakes, bool(namesakes)


async def _held_episodes(db: AsyncSession, series_ids: list[str]) -> dict[str, EpisodeKey | None] | None:
    """``{item id: key}`` of the episodes the library holds, ``None`` when it did not answer."""
    config = await _get_emby_config(db)
    if not config:
        return None
    url, api_key = config
    await release_connection(db)

    async def read(series_id: str) -> list[dict] | None:
        try:
            res = await get_internal_client().get(
                f"{url}/Shows/{series_id}/Episodes",
                params={"Fields": "LocationType"},
                headers={"X-Emby-Token": api_key},
                timeout=10.0,
            )
            if res.status_code == 200:
                return res.json().get("Items") or []
            logger.warning("[TITLE_PLAYS] episodes of %s: HTTP %s", series_id, res.status_code)
        except Exception as exc:  # noqa: BLE001 -- the page does without the total
            logger.warning("[TITLE_PLAYS] episodes of %s unreadable: %s", series_id, exc)
        return None

    # Two versions, or an id the index still lists after the series was recreated:
    # one that answers is enough.
    answers = [items for items in await asyncio.gather(*map(read, series_ids)) if items is not None]
    if not answers:
        return None
    return {
        str(item["Id"]): episode_key(item.get("ParentIndexNumber"), item.get("IndexNumber"), str(item["Id"]))
        for items in answers for item in items
        if item.get("LocationType") != "Virtual"
    }


async def find_title_plays(db: AsyncSession, media_type: str, tmdb_id: int) -> TitlePlays | None:
    """How to select the plays of a title, all its versions together, ``None`` when the
    library does not hold it.

    The name catches the plays left on an id the server dropped when it recreated the title,
    and every play of a series, whose own id the history does not keep. A name two titles
    share names neither: a series then needs its episodes, and ``CodedError`` says they
    could not be read rather than mixing the two.
    """
    ids, names, has_namesake = await _library_entries(db, media_type, tmdb_id)
    if not ids:
        return None
    if media_type == TMDB_MEDIA_MOVIE:
        dropped = PlaybackSession.item_id.not_in(select(EmbyTmdbIndex.emby_item_id))
        return TitlePlays(and_(
            PlaybackSession.item_type == "Movie",
            or_(PlaybackSession.item_id.in_(ids), and_(PlaybackSession.item_name.in_(names), dropped)),
        ))
    held = await _held_episodes(db, ids)
    if held is None and has_namesake:
        raise CodedError(EMBY_UNREACHABLE)
    return TitlePlays(
        and_(
            PlaybackSession.item_type == "Episode",
            or_(PlaybackSession.series_name.in_(names), PlaybackSession.item_id.in_(held or ())),
        ),
        None if held is None else frozenset(key for key in held.values() if key is not None),
    )
