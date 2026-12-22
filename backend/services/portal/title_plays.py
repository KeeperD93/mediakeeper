"""Which plays belong to a title: a page knows it by its TMDB number, the history by the
ids and the names the media server used at the time.

Neither proves anything alone. A reinstalled server gives an old id to another title, and
two titles can bear one name: a remake, and the film it replaced. A play counts once two
clues agree, and is left out otherwise: better nobody than the wrong person.
"""
import asyncio
import logging
from collections import defaultdict
from dataclasses import dataclass
from itertools import chain

from sqlalchemy import ColumnElement, and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.emby_errors import EMBY_UNREACHABLE
from core.database import release_connection
from core.errors import CodedError
from core.http_client import get_internal_client
from models.playback_stats import PlaybackSession
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from services.emby import _get_emby_config
from services.title_evidence import other_year, same_cut, same_file

logger = logging.getLogger("mediakeeper.portal.title_plays")

# One episode, whichever file was played: its season and number, else its own id.
EpisodeKey = tuple[int, int] | str


@dataclass(frozen=True)
class Title:
    """What the library calls a title: every id and name of its versions."""

    ids: frozenset[str]
    names: frozenset[str]
    # Those no other title of the library bears.
    own_names: frozenset[str]
    years: frozenset[int]


@dataclass(frozen=True)
class Episode:
    number: tuple[int | None, int | None]
    runtime_ticks: int
    # ``None`` for a special.
    key: EpisodeKey | None


def _episode_key(season: int | None, number: int | None, item_id: str) -> EpisodeKey | None:
    """Two versions of an episode share a key. ``None`` for a special: as on the profile
    pages, a series is complete without them."""
    if season == 0:
        return None
    return item_id if season is None or number is None else (season, number)


async def find_title(db: AsyncSession, media_type: str, tmdb_id: int) -> Title:
    """The title as the library holds it, without any id when it does not."""
    entries = (await db.execute(
        select(EmbyTmdbIndex.emby_item_id, EmbyTmdbIndex.title, EmbyTmdbIndex.production_year).where(
            EmbyTmdbIndex.tmdb_id == tmdb_id, EmbyTmdbIndex.media_type == media_type,
        )
    )).all()
    names = frozenset(entry.title for entry in entries if entry.title)
    namesakes = (await db.execute(
        select(EmbyTmdbIndex.title).where(
            EmbyTmdbIndex.title.in_(names),
            EmbyTmdbIndex.media_type == media_type,
            EmbyTmdbIndex.tmdb_id != tmdb_id,
        )
    )).scalars()
    return Title(
        ids=frozenset(entry.emby_item_id for entry in entries),
        names=names,
        own_names=names.difference(namesakes),
        years=frozenset(entry.production_year for entry in entries if entry.production_year),
    )


async def _media_server(db: AsyncSession) -> tuple[str, str] | None:
    """Its address and key; the connection is given back before anything is asked of it."""
    config = await _get_emby_config(db)
    await release_connection(db)
    return config


async def _library_items(
    config: tuple[str, str] | None, path: str, params: dict[str, str],
) -> list[dict] | None:
    """What the media server lists under ``path``, ``None`` when it does not answer. An
    empty list is no answer either: the index says the title is there."""
    if not config:
        return None
    url, api_key = config
    try:
        res = await get_internal_client().get(
            f"{url}{path}", params=params, headers={"X-Emby-Token": api_key}, timeout=10.0,
        )
        if res.status_code == 200:
            return res.json().get("Items") or None
        logger.warning("[TITLE_PLAYS] %s: HTTP %s", path, res.status_code)
    except Exception as exc:  # noqa: BLE001 -- the caller does without the answer, or says so
        logger.warning("[TITLE_PLAYS] %s unreadable: %s", path, exc)
    return None


def film_candidates(title: Title) -> ColumnElement[bool]:
    """The name reaches the plays left on an id the server dropped when it recreated the
    film; those of an id another film holds are that film's."""
    dropped = PlaybackSession.item_id.not_in(select(EmbyTmdbIndex.emby_item_id))
    return and_(
        PlaybackSession.item_type == "Movie",
        or_(
            PlaybackSession.item_id.in_(title.ids),
            and_(PlaybackSession.item_name.in_(title.own_names), dropped),
        ),
    )


async def film_plays(db: AsyncSession, title: Title, rows: list) -> list:
    """Those of ``rows`` that are of this film: its id with its name, its id with the very
    runtime of its file, or its name with the runtime of one of its versions.

    An imported play carries no runtime: only its id and its name can speak for it.
    """
    sure, doubtful = [], []
    for row in rows:
        named = row.item_id in title.ids and row.item_name in title.names
        (sure if named else doubtful).append(row)
    doubtful = [row for row in doubtful if row.runtime_ticks]
    if not doubtful:
        return sure
    items = await _library_items(
        await _media_server(db), "/Items", {"Ids": ",".join(sorted(title.ids)), "Fields": "RunTimeTicks"},
    )
    known = {row.runtime_ticks for row in sure} | {item.get("RunTimeTicks") for item in items or ()}
    known -= {None, 0}

    def is_this_film(row) -> bool:
        if row.item_id in title.ids:
            return same_file(row.runtime_ticks, known)
        return same_cut(row.runtime_ticks, known) and not other_year(row.file_name, title.years)

    return sure + [row for row in doubtful if is_this_film(row)]


async def held_episodes(db: AsyncSession, title: Title) -> dict[str, Episode]:
    """``{item id: episode}`` of what the library holds of a series. ``CodedError`` when the
    media server does not say: a name alone would mix two series.
    """
    config = await _media_server(db)
    answers = await asyncio.gather(*(
        _library_items(config, f"/Shows/{series_id}/Episodes", {"Fields": "LocationType,RunTimeTicks"})
        for series_id in title.ids
    ))
    # Two versions, or an id the index still lists after the series was recreated: one
    # that answers is enough.
    if not any(answers):
        raise CodedError(EMBY_UNREACHABLE)
    held = {}
    for item in chain.from_iterable(answer or () for answer in answers):
        if item.get("LocationType") != "Virtual":
            item_id, number = str(item["Id"]), (item.get("ParentIndexNumber"), item.get("IndexNumber"))
            held[item_id] = Episode(number, item.get("RunTimeTicks") or 0, _episode_key(*number, item_id))
    return held


def series_candidates(title: Title, held: dict[str, Episode]) -> ColumnElement[bool]:
    return and_(
        PlaybackSession.item_type == "Episode",
        or_(
            PlaybackSession.series_name.in_(title.own_names),
            PlaybackSession.item_id.in_([*held, *title.ids]),
        ),
    )


def _is_proved(title: Title, held: dict[str, Episode], row) -> bool:
    """The id with the name of the series, or with the very episode it names today."""
    if row.series_name in title.names:
        # Plays imported from another tool are kept under the id of the series.
        return row.item_id in held or row.item_id in title.ids
    episode = held.get(row.item_id)
    return (
        episode is not None
        and episode.number == (row.season_number, row.episode_number)
        and same_file(row.runtime_ticks, [episode.runtime_ticks])
    )


def _agrees(title: Title, runtimes: dict, row) -> bool | None:
    """Whether a play that only has the name could be of this series, ``None`` when nothing
    speaks for or against it."""
    if other_year(row.file_name, title.years):
        return False
    known = runtimes.get((row.season_number, row.episode_number))
    return same_cut(row.runtime_ticks, known) if known and row.runtime_ticks else None


def series_plays(title: Title, held: dict[str, Episode], rows: list) -> list:
    """Those of ``rows`` that are of this series, one viewer at a time.

    Whatever the id proves, then the plays that only have the name, as those of a series
    recreated or of a season removed. These count when none speaks against the name and one
    at least is proved, by its id or by the runtime of the episode of its number.
    """
    runtimes = defaultdict(set)
    for episode in held.values():
        if episode.runtime_ticks:
            runtimes[episode.number].add(episode.runtime_ticks)

    by_viewer = defaultdict(lambda: ([], []))
    for row in rows:
        proved, named = by_viewer[row.account_id]
        if _is_proved(title, held, row):
            proved.append(row)
        elif row.series_name in title.own_names:
            named.append(row)

    kept = []
    for proved, named in by_viewer.values():
        clues = {_agrees(title, runtimes, row) for row in named}
        kept += proved
        if False not in clues and (proved or True in clues):
            kept += named
    return kept


def watched_episode(held: dict[str, Episode], row) -> EpisodeKey | None:
    """The episode a play finished, under the number it bears today."""
    episode = held.get(row.item_id)
    return episode.key if episode else _episode_key(row.season_number, row.episode_number, row.item_id)
