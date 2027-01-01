"""Looks for the series that left the libraries before anything kept their number, one name after the other."""
import json
import logging
from collections import Counter, defaultdict
from collections.abc import Collection, Iterable, Mapping, Sequence
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.full_recalc import NAMED_SERIES_ASKED_KEY
from constants.playback import TICKS_PER_SECOND
from core.database import insert_into
from core.i18n import normalize_locale
from models.library_title import LibraryTitle
from models.playback_stats import PlaybackSession
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.removed_title import RemovedTitle
from models.settings import Setting
from services.library_languages import LIBRARY_LANGUAGES_SETTING
from services.portal.named_ids import is_named
from services.portal.recalc_awaited import is_recalculation_awaited
from services.portal.recalc_lock import outside_recalculation
from services.portal.trophy_rules import (
    EPISODE,
    are_known,
    bears_its_series,
    length_unknown,
    load_libraries,
)
from services.settings import get_setting, set_setting
from services.title_evidence import plain
from services.tmdb import (
    LANGUAGE,
    _get_tmdb_key,
    release_before_tmdb,
    tmdb_language,
)
from services.watchlist_scanner import TmdbSilent, ask_tmdb

from ._lengths import lengths_of
from ._links import NamedSeries, link_plays
from ._proof import Group, PlayedEpisode
from ._recognise import Found, recognise

logger = logging.getLogger("mediakeeper.portal.named_series")

# TMDB may have it by then, or somebody have watched some more of it.
_ASK_AGAIN_AFTER = timedelta(days=30)
# As many names in a row without an answer and TMDB is down: the next pass goes on.
_SILENCES_BEFORE_STOPPING = 5
# The names TMDB did not answer about the last time. They come last: five it always refuses would stop every pass.
_unanswered: set[str] = set()

_AN_EPISODE = and_(PlaybackSession.item_type == EPISODE, PlaybackSession.series_name.is_not(None))
_WITHOUT_SERIES = PlaybackSession.series_id.is_(None)


async def name_gone_series(db: AsyncSession) -> None:
    """Looks for all of them, whatever time it takes, once a full recalculation is awaited. Begun, it goes on to its end
    even if the recalculation comes first.

    Each is written as it is found: a pass cut short only loses the one it was at. A recalculation that runs reads the
    plays: what is found then waits for the next pass."""
    if not await _is_begun(db) or not await _get_tmdb_key(db) or not (names := await _names_to_find(db)):
        return
    every_known, languages = await _known_series(db), await _languages(db)

    async def ask(path: str, language: str, **params: str) -> dict:
        return await ask_tmdb(db, path, language, strict=True, patient=True, **params) or {}

    looked_for = found = silences = 0
    for key in sorted(names, key=lambda key: (key in _unanswered, key)):
        known = every_known.get(key, {})
        group, without_series = await _read(db, names[key], known)
        await release_before_tmdb(db)
        try:
            series = await recognise(ask, group, languages, dict.fromkeys(one.tmdb_id for one in known.values()))
        except TmdbSilent:
            _unanswered.add(key)
            silences += 1
            if silences == _SILENCES_BEFORE_STOPPING:
                logger.warning("[NAMED_SERIES] stopped: TMDB did not answer about %s series in a row", silences)
                break
            continue
        silences = 0
        _unanswered.discard(key)
        if not await _write(db, key, group, series, known.values(), without_series):
            logger.info("[NAMED_SERIES] stopped: everything is being recalculated")
            break
        looked_for, found = looked_for + 1, found + bool(series)
    logger.info("[NAMED_SERIES] series gone, looked for by name: %s found out of %s, %s left", found, looked_for, len(names) - looked_for)


async def _write(
    db: AsyncSession, key: str, group: Group, series: Iterable[Found], known: Collection[NamedSeries], without_series: int,
) -> bool:
    """``False`` when everything is being recalculated: nothing is written then."""
    async with outside_recalculation(db) as is_free:
        if not is_free:
            return False
        for one in series:
            await link_plays(db, _kept(group.name, one, known), one.plays, lengths_of(group, one))
        await _note(db, key, without_series - len(set[int]().union(*(one.plays for one in series))))
    return True


async def count_series_to_find(db: AsyncSession) -> int | None:
    """How many are still to be looked for: a recalculation launched now would miss them. ``None`` when nobody can tell."""
    names = await _names_to_find(db)
    return None if names is None else len(names)


async def _is_begun(db: AsyncSession) -> bool:
    if await get_setting(db, NAMED_SERIES_ASKED_KEY):
        return True
    if not await is_recalculation_awaited(db):
        return False
    # Even before there is anything to look for: the libraries take two readings to be known, a week when one is new.
    await db.execute(insert_into(db, Setting).values(key=NAMED_SERIES_ASKED_KEY, value="{}").on_conflict_do_nothing())
    await db.commit()
    return True


async def _names_to_find(db: AsyncSession) -> dict[str, list[str]] | None:
    """The names no library holds and that some plays have nothing but, more of them than the last search left, each as the
    history writes it. ``None`` as long as the libraries are not known: every series would pass for gone."""
    libraries = await load_libraries(db)
    if not libraries or not are_known(libraries):
        return None
    here = set(await db.scalars(select(LibraryTitle.series_key).where(LibraryTitle.series_key.is_not(None)).distinct()))
    here |= {plain(title) for title in await db.scalars(select(EmbyTmdbIndex.title).where(EmbyTmdbIndex.media_type == "tv"))}
    left = {key: plays for key, (_, plays) in (await _asked(db)).items()}
    spellings, wanting = defaultdict(set), Counter[str]()
    for name, without_series in await db.execute(
        select(PlaybackSession.series_name, func.count().filter(_WITHOUT_SERIES)).where(_AN_EPISODE).group_by(PlaybackSession.series_name)
    ):
        if (key := plain(name)) and key not in here:
            spellings[key].add(name)
            wanting[key] += without_series
    return {key: sorted(spellings[key]) for key, plays in wanting.items() if plays > left.get(key, 0)}


async def _known_series(db: AsyncSession) -> dict[str, dict[str, NamedSeries]]:
    """The series that left with their number, and those found again since: by name, then by id."""
    known = defaultdict(dict)
    for item_id, *kept in await db.execute(
        select(
            RemovedTitle.emby_item_id, RemovedTitle.tmdb_id, RemovedTitle.title, RemovedTitle.production_year,
            RemovedTitle.original_language, RemovedTitle.genre_ids, RemovedTitle.enriched_at,
        ).where(RemovedTitle.media_type == "tv").order_by(RemovedTitle.id)
    ):
        series = NamedSeries(*kept)
        known[plain(series.title)][item_id] = series
    return known


async def _languages(db: AsyncSession) -> list[str]:
    """Those the titles may be in: that of each library, of its region then of the usual one, that of the
    instance, and the one TMDB knows best."""
    libraries = json.loads(await get_setting(db, LIBRARY_LANGUAGES_SETTING) or "{}")
    theirs = [tmdb_language(one) for code in libraries.values() if code for one in (code, normalize_locale(code))]
    return list(dict.fromkeys([*theirs, LANGUAGE, "en-US"]))


async def _read(db: AsyncSession, spellings: Sequence[str], known: Collection[str]) -> tuple[Group, int]:
    """Every play of a name, and how many have no series. One imported under the id of its series is not looked for when
    that id is ``known``."""
    rows = (await db.execute(
        select(
            PlaybackSession.id, PlaybackSession.session_key, PlaybackSession.item_type, PlaybackSession.user_id, PlaybackSession.user_name,
            PlaybackSession.item_id, PlaybackSession.item_name, PlaybackSession.series_id,
            PlaybackSession.season_number, PlaybackSession.episode_number,
            PlaybackSession.duration_ticks, PlaybackSession.runtime_ticks, PlaybackSession.watched_seconds,
        ).where(_AN_EPISODE, PlaybackSession.series_name.in_(spellings))
    )).all()
    plays = [
        PlayedEpisode(
            play_id=row.id, witness=(row.user_id or row.user_name, bears_its_series(row) and row.item_id),
            item_id=row.item_id, title=row.item_name,
            place=(row.season_number, row.episode_number) if row.season_number and row.episode_number is not None else None,
            played=row.watched_seconds * TICKS_PER_SECOND,
            # Played for no time at all, it says nothing of its title.
            without_length=length_unknown(row) and row.watched_seconds > 0,
            # Under an id of ours, the length came from TMDB.
            length=max(row.duration_ticks or 0, 0 if is_named(row.series_id or "") else row.runtime_ticks or 0),
        ) for row in rows
    ]
    without_series = [row for row in rows if row.series_id is None]
    return Group(spellings[0], plays, {row.id for row in without_series if row.item_id not in known}), len(without_series)


def _kept(name: str, found: Found, known: Collection[NamedSeries]) -> NamedSeries:
    """What is kept of a series found: what was already, or else what the search said."""
    if same := next((one for one in known if one.tmdb_id == found.tmdb_id), None):
        return same._replace(title=name)
    year = (found.details.get("first_air_date") or "")[:4]
    return NamedSeries(
        tmdb_id=found.tmdb_id, title=name, production_year=int(year) if year.isdecimal() else None,
        original_language=(found.details.get("original_language") or "")[:2].lower() or None,
        genre_ids=found.details.get("genre_ids") or [], enriched_at=datetime.now(UTC),
    )


async def _asked(db: AsyncSession) -> Mapping[str, tuple[str, int]]:
    """When each name was looked for, found or not, and how many plays that left without a series: of those it is too early
    to look for again, unless there are more."""
    now = datetime.now(UTC)
    noted: dict[str, tuple[str, int]] = json.loads(await get_setting(db, NAMED_SERIES_ASKED_KEY) or "{}")
    # Either way round: noted under a clock ahead, a name would wait until that day.
    return {key: (moment, left) for key, (moment, left) in noted.items() if abs(now - datetime.fromisoformat(moment)) < _ASK_AGAIN_AFTER}


async def _note(db: AsyncSession, key: str, left: int) -> None:
    """Commits it with what was linked. ``left``: of the plays that were read, not of those that came meanwhile."""
    asked = {**await _asked(db), key: (datetime.now(UTC).isoformat(timespec="seconds"), left)}
    await set_setting(db, NAMED_SERIES_ASKED_KEY, json.dumps(asked))
