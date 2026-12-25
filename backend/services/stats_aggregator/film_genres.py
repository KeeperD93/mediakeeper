"""Give the imported films their genres: an import keeps none, so such a film counted for no trophy of genres.

The media server says those of a film it holds, in the words the collector writes. It knows nothing of one that
left the library. TMDB does, by number (``removed_titles``), and each number takes the word most films already
bear for it, French or English: the trophies count the two as one. One no film bears is left out, and added the
day a film bears it: the media server may name it in another language, that nothing here reads, and it would make
two genres of one.

Runs with the periodic library-cache pass. An import says nothing of a film but its name: as for its length
(``play_titles``), the title index has to know that film, and no other under the same name.
"""
import logging
from collections import Counter, defaultdict

from sqlalchemy import Row, and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from constants.playback import IMPORTED_SESSION_KEY_PREFIXES
from core.database import release_connection
from models.playback_stats import PlaybackSession
from models.portal.removed_title import RemovedTitle
from services.portal.personal_utils import genres_by_number
from services.settings import get_active_media_source

from ._media_server import MediaServer
from ._waits import space_out
from .play_titles import films_by_name_alone, same_name

logger = logging.getLogger("mediakeeper.stats.aggregator")

_TASK = "FILM_GENRES"
_MOVIE = "Movie"
_IMPORTED_FILM = and_(
    PlaybackSession.item_type == _MOVIE,
    or_(*(PlaybackSession.session_key.startswith(prefix, autoescape=True) for prefix in IMPORTED_SESSION_KEY_PREFIXES)),
)
_WITHOUT_GENRES = func.coalesce(PlaybackSession.genres, "") == ""


async def _write(db: AsyncSession, play: Row, genres: str) -> None:
    """On the imported plays of that film under that name, which all bear the same genres as ``play``."""
    await db.execute(
        update(PlaybackSession)
        .where(
            _IMPORTED_FILM, PlaybackSession.item_id == play.item_id, PlaybackSession.item_name == play.item_name,
            func.coalesce(PlaybackSession.genres, "") == (play.genres or ""),
        )
        .values(genres=genres).execution_options(synchronize_session=False)
    )


async def _from_the_media_server(db: AsyncSession) -> int:
    """The films it still holds. Returns how many got their genres."""
    from services.stats_collector import genres

    source = await get_active_media_source(db) or {}
    url, api_key = source.get("url", "").rstrip("/"), source.get("api_key", "")
    if source.get("source") not in ("emby", "jellyfin") or not url or not api_key:
        return 0
    plays = (await db.execute(
        select(PlaybackSession.item_id, PlaybackSession.item_name, PlaybackSession.genres)
        .where(_IMPORTED_FILM, _WITHOUT_GENRES).distinct()
    )).all()
    films = await films_by_name_alone(db) if plays else {}
    plays = [play for play in plays if same_name(play.item_name, films.get(play.item_id))]
    # The answers can take minutes: they are awaited without a connection of the pool.
    await release_connection(db)
    titles = await MediaServer(url, api_key, _TASK).titles(sorted({play.item_id for play in plays}), "Genres")
    found = {
        item_id: said for item_id, title in titles.items()
        if title.get("Type") == _MOVIE and same_name(title.get("Name"), films[item_id]) and (said := genres(title))
    }
    for item_id in titles:
        space_out(_TASK, item_id, settled=item_id in found)
    for play in plays:
        if play.item_id in found:
            await _write(db, play, found[play.item_id])
    await db.commit()
    return len(found)


async def _words(db: AsyncSession) -> dict[int | str, str]:
    """The word most films bear for each genre. Those of the series can come from another service, in another language."""
    borne: dict[int | str, Counter[str]] = defaultdict(Counter)
    for said, plays in await db.execute(
        select(PlaybackSession.genres, func.count())
        .where(PlaybackSession.item_type == _MOVIE, ~_WITHOUT_GENRES).group_by(PlaybackSession.genres)
    ):
        for genre, word in genres_by_number(said).items():
            borne[genre][word] += plays
    return {genre: min(words, key=lambda word: (-words[word], word)) for genre, words in borne.items()}


async def _from_tmdb(db: AsyncSession) -> int:
    """The films that left it. Returns how many got a genre more, and never takes one back: the words the media
    server gave while it held the film stay."""
    told = RemovedTitle.genre_ids.is_not(None)
    plays = (await db.execute(
        select(PlaybackSession.item_id, PlaybackSession.item_name, PlaybackSession.genres)
        .where(_IMPORTED_FILM, PlaybackSession.item_id.in_(select(RemovedTitle.emby_item_id).where(told))).distinct()
    )).all()
    if not plays:
        return 0
    words = await _words(db)
    known = {
        item_id: {number: words[number] for number in numbers if number in words}
        for item_id, numbers in await db.execute(select(RemovedTitle.emby_item_id, RemovedTitle.genre_ids).where(told))
    }
    # One a scan has just found back in the library is no longer among them.
    found = [play for play in plays if known.get(play.item_id, {}).keys() > genres_by_number(play.genres).keys()]
    films = await films_by_name_alone(db, gone=True) if found else {}
    written = set()
    for play in found:
        if same_name(play.item_name, films.get(play.item_id)):
            await _write(db, play, ",".join(known[play.item_id].values()))
            written.add(play.item_id)
    await db.commit()
    return len(written)


async def repair_film_genres(db: AsyncSession) -> dict[str, int]:
    """Give their genres to the imported films that miss them. Counts the films, ``here`` or ``gone``."""
    result = {"here": await _from_the_media_server(db), "gone": await _from_tmdb(db)}
    if any(result.values()):
        logger.info("[FILM_GENRES] %s imported films of the library got their genres, and %s that left it", result["here"], result["gone"])
    return result
