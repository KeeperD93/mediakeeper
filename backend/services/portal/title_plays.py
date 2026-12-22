"""Which plays belong to a title: a page knows it by its TMDB number, the history by the
ids and the names the media server used at the time.

Neither proves anything alone. A reinstalled server gives an old id to another title, and
two titles can bear one name: a remake, and the film it replaced. ``title_evidence`` says what
proves it, and a play is left out otherwise: better nobody than the wrong person.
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
from services.emby.paths import item_file_name
from services.title_evidence import Clues, compare_series, same_film, same_runtime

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
    clues: Clues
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
    """What the media server lists under ``path``, ``None`` when it does not answer."""
    if not config:
        return None
    url, api_key = config
    try:
        res = await get_internal_client().get(
            f"{url}{path}", params=params, headers={"X-Emby-Token": api_key}, timeout=10.0,
        )
        if res.status_code == 200:
            return res.json().get("Items") or []
        # An id the index still lists after the title was recreated.
        if res.status_code == 404:
            return []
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


def _clues(rows: list) -> Clues:
    return Clues.of(
        (row.item_name for row in rows), (row.runtime_ticks for row in rows), (row.file_name for row in rows),
    )


async def film_plays(db: AsyncSession, title: Title, rows: list) -> list:
    """Those of ``rows`` that are of this film: its id with its name, or either of them with
    what proves the rest. ``CodedError`` when only the media server could tell, and does not.
    """
    def is_named(row) -> bool:
        return row.item_id in title.ids and row.item_name in title.names

    sure = [row for row in rows if is_named(row)]
    # An imported play has nothing to compare: only its id and its name can speak for it.
    doubtful = [row for row in rows if not is_named(row) and (row.runtime_ticks or row.file_name)]
    if not doubtful:
        return sure
    items = await _library_items(
        await _media_server(db), "/Items", {"Ids": ",".join(sorted(title.ids)), "Fields": "RunTimeTicks"},
    )
    if items is None:
        raise CodedError(EMBY_UNREACHABLE)
    now = Clues.of(title.names, [
        *(row.runtime_ticks for row in sure), *(item.get("RunTimeTicks") for item in items),
    ])

    def is_this_film(row) -> bool:
        if row.item_id in title.ids:
            return same_runtime(_clues([row]), now)
        return any(same_film(_clues([row]), now, year) for year in title.years or [None])

    return sure + [row for row in doubtful if is_this_film(row)]


async def held_episodes(db: AsyncSession, title: Title) -> dict[str, Episode]:
    """``{item id: episode}`` of what the library holds of a series. ``CodedError`` when the
    media server does not say: a name alone would mix two series.
    """
    config = await _media_server(db)
    answers = await asyncio.gather(*(
        _library_items(config, f"/Shows/{series_id}/Episodes", {"Fields": "LocationType,RunTimeTicks,Path"})
        for series_id in title.ids
    ))
    held = {}
    for item in chain.from_iterable(answer or () for answer in answers):
        if item.get("LocationType") != "Virtual":
            item_id, number = str(item["Id"]), (item.get("ParentIndexNumber"), item.get("IndexNumber"))
            clues = Clues.of([item.get("Name")], [item.get("RunTimeTicks")], [item_file_name(item)])
            held[item_id] = Episode(number, clues, _episode_key(*number, item_id))
    # Two versions: one that answers is enough, unless it holds nothing.
    if not held and None in answers:
        raise CodedError(EMBY_UNREACHABLE)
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
        and same_runtime(_clues([row]), episode.clues)
    )


def _by_number(held: dict[str, Episode]) -> dict[tuple, Clues]:
    """What the library knows of each number, every version together."""
    versions = defaultdict(list)
    for episode in held.values():
        versions[episode.number].append(episode.clues)
    return {
        number: Clues.of(
            chain.from_iterable(clues.titles for clues in same),
            chain.from_iterable(clues.runtimes for clues in same),
            chain.from_iterable(clues.files for clues in same),
        )
        for number, same in versions.items()
    }


def series_plays(title: Title, held: dict[str, Episode], rows: list) -> list:
    """Those of ``rows`` that are of this series: whatever the id proves, then the plays that
    only have the name, as those of a series recreated, or only an id, under another name.

    The latter are compared with the library all together, whoever played them: one episode
    replaced since must not lose a viewer the others. What nothing speaks for or against, as
    a season removed, counts for whoever is known by another play.
    """
    kept, unknown = [], []
    doubtful = defaultdict(lambda: defaultdict(list))
    for row in rows:
        if _is_proved(title, held, row):
            kept.append(row)
        else:
            doubtful[row.series_name][row.item_id, (row.season_number, row.episode_number)].append(row)

    numbers = _by_number(held)
    for series_name, episodes in doubtful.items():
        compared = [
            (plays, _clues(plays), held[item_id].clues if item_id in held else numbers.get(number))
            for (item_id, number), plays in episodes.items()
        ]
        proof = compare_series([(past, now) for _, past, now in compared if now])
        for plays, past, now in compared:
            if now and proof.covers(past, now):
                kept += plays
            elif series_name in title.own_names and (proof.same is None or (proof.same and now is None)):
                unknown += plays

    known = {row.account_id for row in kept}
    return kept + [row for row in unknown if row.account_id in known]


def watched_episode(held: dict[str, Episode], row) -> EpisodeKey | None:
    """The episode a play finished, under the number it bears today."""
    episode = held.get(row.item_id)
    return episode.key if episode else _episode_key(row.season_number, row.episode_number, row.item_id)
