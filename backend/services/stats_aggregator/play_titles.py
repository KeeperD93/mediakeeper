"""Learn from the media server what the history never kept of its titles.

The series of an episode, by its id: a play only kept its name, which a rename moves and two
series can share. And how long an imported title lasts: the tools a history comes from log the
time played and nothing else, so nothing tells whether such a play went to the end.

What is written stays for good, as only what is missing is ever asked about. So a title is
believed when the server holds it under that very id and it is still the one played: an id
counts from one on a server installed again, and lands on another episode, often of the series
next to it. The name of a series is no proof, since a remake bears the name of the one it
replaced: the episode itself has to be the same. Whatever is in doubt stays empty, and is asked
about again. An import says nothing of a film but its name: the title index has to know that film,
and no other under the same name. A title the server recreated is not for here either:
``recreated`` runs just before, and moves the plays it proves to be of a series onto its id.

One question answers both for a whole batch of titles, with the periodic library-cache pass. A film
gone from the library is known to TMDB alone: the title index keeps the length it gives, to the minute,
for the plays there are and those an import brings later.
No XP and no trophy comes out of it: the length stays apart from ``duration_ticks``, and no play
is declared watched to the end.
"""
import logging
from collections import defaultdict
from collections.abc import Collection, Mapping

from sqlalchemy import (
    ColumnElement,
    Row,
    and_,
    bindparam,
    case,
    null,
    or_,
    select,
    update,
)
from sqlalchemy.ext.asyncio import AsyncSession

from constants.playback import (
    IMPORTED_SESSION_KEY_PREFIXES,
    TICKS_PER_SECOND,
    WATCH_ITEM_TYPES,
)
from core.database import release_connection
from models.playback_stats import PlaybackCompletion, PlaybackSession
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.removed_title import RemovedTitle
from services.portal.named_ids import is_named
from services.settings import get_active_media_source
from services.title_evidence import Clues, plain, same_runtime, same_title

from ._media_server import MediaServer
from ._waits import space_out

logger = logging.getLogger("mediakeeper.stats.aggregator")

_TASK = "PLAY_TITLES"
_EPISODE = "Episode"
_MOVIE = "Movie"
_SERIES = "Series"
# The place and the length of an episode prove it when its title does not.
_PROOF = "LocationType,ParentIndexNumber,IndexNumber,RunTimeTicks"
_MAX_EPISODES = 5000
_TICKS_PER_MINUTE = 60 * TICKS_PER_SECOND
# Titles written between two commits, so nobody waits long for a row.
_WRITTEN_AT_ONCE = 200

# Nor one its name alone gave: what the media server says of an episode is worth more, once it is back.
_WITHOUT_SERIES = and_(
    PlaybackSession.item_type == _EPISODE, or_(PlaybackSession.series_id.is_(None), is_named(PlaybackSession.series_id)),
)
# A play of no time at all says nothing about its title: its length would only mislead. That of a series found by its
# name comes from TMDB, and is worth no more than its id.
_WITHOUT_LENGTH = and_(
    or_(PlaybackSession.runtime_ticks.is_(None), is_named(PlaybackSession.series_id)),
    # Not an IN: the updates sent together cannot carry its list.
    or_(*(PlaybackSession.item_type == kind for kind in sorted(WATCH_ITEM_TYPES))),
    PlaybackSession.watched_seconds > 0,
    or_(*(PlaybackSession.session_key.startswith(prefix, autoescape=True) for prefix in IMPORTED_SESSION_KEY_PREFIXES)),
)
# What a play says of its title. Plays that say the same are filled in together: all that proves
# the title is here, or one play would answer for another.
_SAID = (
    PlaybackSession.item_id, PlaybackSession.item_type, PlaybackSession.item_name,
    PlaybackSession.series_name, PlaybackSession.season_number, PlaybackSession.episode_number,
    PlaybackSession.duration_ticks,
)


class _Server(MediaServer):
    """The media server, which also lists the episodes of a series."""

    def __init__(self, url: str, api_key: str) -> None:
        super().__init__(url, api_key, _TASK)
        self._episodes: dict[str, dict[str, list[dict]]] = {}

    async def episodes(self, series_id: str, title: str) -> list[dict]:
        """The episodes of a series that bear this title. The series is read once and sorted by
        title: an import can bring a thousand of its episodes, and each looks for its own."""
        if series_id not in self._episodes:
            by_title = self._episodes[series_id] = defaultdict(list)
            for episode in await self.items(
                f"/Shows/{series_id}/Episodes", {"Fields": _PROOF, "Limit": str(_MAX_EPISODES)},
            ) or []:
                by_title[plain(episode.get("Name"))].append(episode)
        return self._episodes[series_id].get(plain(title), [])


def same_name(said: str | None, held: str | None) -> bool:
    """Two empty names are no match."""
    return plain(said) != "" and plain(said) == plain(held)


def _numbers(play: Row) -> tuple[int, int] | None:
    numbers = (play.season_number, play.episode_number)
    return None if None in numbers else numbers


def _has_numbers(numbers: tuple[int, int] | None, episode: Mapping) -> bool:
    return numbers is not None and numbers == (episode.get("ParentIndexNumber"), episode.get("IndexNumber"))


def _is_the_episode(play: Row, episode: Mapping, *, same_series: bool) -> bool:
    """By its own title. One that has none, « Episode 5 », has to be at the same place and last
    the same, and so does any episode of a series that bears another name now."""
    played = Clues.of([play.item_name], [play.duration_ticks])
    held = Clues.of([episode.get("Name")], [episode.get("RunTimeTicks")])
    titled = same_title(played, held)
    if titled and same_series:
        return True
    in_place = _has_numbers(_numbers(play), episode) and same_runtime(played, held)
    return in_place and (titled is None if same_series else bool(titled))


def _length(title: Mapping) -> int:
    """Not that of an episode gone from the disk: the server lists the one its catalogue announces."""
    return 0 if title.get("LocationType") == "Virtual" else title.get("RunTimeTicks") or 0


async def films_by_name_alone(db: AsyncSession, *, gone: bool = False) -> dict[str, str]:
    """The films of the library, or those ``gone`` from it, whose name is enough to tell them, by id: no
    other bears it, there or gone.

    Of a gone one, only TMDB can speak. Without a year, the media server had not recognised it: it was found by its
    name alone (``_resolve_by_search``), and TMDB may be speaking of another film."""
    names: dict[str, str] = {}
    films: dict[str, set[int]] = defaultdict(set)
    for model in (RemovedTitle, EmbyTmdbIndex):
        for item_id, name, tmdb_id, year in await db.execute(
            select(model.emby_item_id, model.title, model.tmdb_id, model.production_year).where(model.media_type == "movie"),
        ):
            films[plain(name)].add(tmdb_id)
            if (model is RemovedTitle) is gone and (year or not gone):
                names[item_id] = plain(name)
    return {item_id: name for item_id, name in names.items() if len(films[name]) == 1}


async def _described(play: Row, title: Mapping, server: _Server, films: Mapping[str, str]) -> tuple[str, int]:
    """The series and the length of what was played, each empty when in doubt: ``title`` is what
    the server holds under that id today."""
    if play.item_type != _EPISODE:
        known = (
            title.get("Type") == play.item_type and same_name(play.item_name, title.get("Name"))
            and films.get(play.item_id) == plain(play.item_name)
        )
        return "", _length(title) if known else 0
    if title.get("Type") == _SERIES:
        # An import can name the series in place of its episode, which the series then has to hold.
        # A collected play, which has a length, never did: the ids have moved, and all has to agree.
        named = same_name(play.series_name, title.get("Name"))
        numbers = _numbers(play)
        episodes = [
            episode for episode in (await server.episodes(play.item_id, play.item_name) if named else [])
            if (numbers is None or _has_numbers(numbers, episode))
            and _is_the_episode(play, episode, same_series=not play.duration_ticks)
        ]
        # Two episodes that cannot be told apart are of the same series, and may not last the same.
        return play.item_id if episodes else "", _length(episodes[0]) if len(episodes) == 1 else 0
    known = title.get("Type") == _EPISODE and _is_the_episode(
        play, title, same_series=same_name(play.series_name, title.get("SeriesName")),
    )
    return (str(title.get("SeriesId") or ""), _length(title)) if known else ("", 0)


async def _fill(db: AsyncSession, column, missing, found: list[tuple[Row, str | int]], **also: ColumnElement) -> None:
    """Write ``column`` on the plays that say the same of their title and still miss it, and ``also`` with it."""
    def is_said(said) -> ColumnElement[bool]:
        value = bindparam(f"said_{said.key}", type_=said.type)
        # Only a plain equality can use an index, and it would miss the columns left empty.
        return said.is_not_distinct_from(value) if said.nullable else said == value

    stmt = (
        update(PlaybackSession.__table__)
        .where(missing, *map(is_said, _SAID))
        .values({column.key: bindparam("found", type_=column.type), **also})
    )
    for start in range(0, len(found), _WRITTEN_AT_ONCE):
        await db.execute(stmt, [
            {"found": value, **{f"said_{said.key}": getattr(play, said.key) for said in _SAID}}
            for play, value in found[start:start + _WRITTEN_AT_ONCE]
        ])
        await db.commit()


async def give_lengths_of_gone_films(db: AsyncSession, unsure: Collection[str] = ()) -> int:
    """To the imported plays of the films that left the library, as TMDB says it. To the minute is enough to tell
    one watched to the end from one left half way. ``unsure``: those the relink could not ask about, which may be
    back under another id. Returns how many films."""
    plays = (await db.execute(
        select(*_SAID, RemovedTitle.runtime_minutes)
        .join(RemovedTitle, RemovedTitle.emby_item_id == PlaybackSession.item_id)
        .where(PlaybackSession.item_type == _MOVIE, _WITHOUT_LENGTH, RemovedTitle.runtime_minutes > 0).distinct()
    )).all()
    films = await films_by_name_alone(db, gone=True) if plays else {}
    found = [
        (play, play.runtime_minutes * _TICKS_PER_MINUTE) for play in plays
        if play.item_id not in unsure and same_name(play.item_name, films.get(play.item_id))
    ]
    await _fill(db, PlaybackSession.runtime_ticks, _WITHOUT_LENGTH, found)
    if given := len({play.item_id for play, _ in found}):
        logger.info("[PLAY_TITLES] %s imported films that left the library got their length", given)
    return given


async def _align_completions(db: AsyncSession) -> None:
    """A title counted as watched is a copy of its play: it takes the series the play now has."""
    series_id = (
        select(PlaybackSession.series_id).where(PlaybackSession.id == PlaybackCompletion.session_id).scalar_subquery()
    )
    await db.execute(
        update(PlaybackCompletion)
        .where(
            PlaybackCompletion.item_type == _EPISODE, series_id.is_not(None),
            or_(
                PlaybackCompletion.series_id.is_(None),
                and_(is_named(PlaybackCompletion.series_id), series_id != PlaybackCompletion.series_id),
            ),
        )
        .values(series_id=series_id)
        .execution_options(synchronize_session=False)
    )
    await db.commit()


async def repair_play_titles(db: AsyncSession) -> dict:
    """Fill in the series of the episodes and the length of the imported titles still unknown.

    Counts titles, not plays: ``missing`` something, ``asked`` about, then found."""
    source = await get_active_media_source(db)
    if not source or source.get("source") not in ("emby", "jellyfin"):
        return {"error": "no_active_media_source"}
    url = source.get("url", "").rstrip("/")
    api_key = source.get("api_key", "")
    if not url or not api_key:
        return {"error": "missing_url_or_api_key"}

    plays = (await db.execute(
        select(
            *_SAID, _WITHOUT_SERIES.label("no_series"), _WITHOUT_LENGTH.label("no_length"),
        ).where(or_(_WITHOUT_SERIES, _WITHOUT_LENGTH)).distinct()
    )).all()
    films = await films_by_name_alone(db) if any(play.no_length for play in plays) else {}
    # The answers can take minutes: they are awaited without a connection of the pool.
    await release_connection(db)
    server = _Server(url, api_key)
    titles = await server.titles(sorted({play.item_id for play in plays} - {""}), f"SeriesId,SeriesName,{_PROOF}")
    series, lengths, still_missing = [], [], set()
    for play in plays:
        title = titles.get(play.item_id)
        if title is None:
            continue
        series_id, length = await _described(play, title, server, films)
        if play.no_series:
            series.append((play, series_id)) if series_id else still_missing.add(play.item_id)
        if play.no_length:
            lengths.append((play, length)) if length else still_missing.add(play.item_id)
    for item_id in titles:
        space_out(_TASK, item_id, settled=item_id not in still_missing)
    # The length that came with an id of ours goes with it, even when the media server does not know that of the file yet.
    await _fill(
        db, PlaybackSession.series_id, _WITHOUT_SERIES, series,
        runtime_ticks=case((is_named(PlaybackSession.series_id), null()), else_=PlaybackSession.runtime_ticks),
    )
    await _fill(db, PlaybackSession.runtime_ticks, _WITHOUT_LENGTH, lengths)
    await _align_completions(db)
    result = {
        "missing": len({play.item_id for play in plays}), "asked": len(titles),
        "series": len({play.item_id for play, _ in series}), "lengths": len({play.item_id for play, _ in lengths}),
        "calls": server.calls,
    }
    if server.calls:
        logger.info(
            "[PLAY_TITLES] %s titles missing something, %s asked about in %s calls: %s series and %s lengths found",
            result["missing"], result["asked"], result["calls"], result["series"], result["lengths"],
        )
    return result
