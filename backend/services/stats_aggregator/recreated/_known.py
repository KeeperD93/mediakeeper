"""What the database says of the titles the relink looks at, read once, before the media server is asked about any."""
from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field
from functools import cached_property
from itertools import batched

from sqlalchemy import Row, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.library_title import LibraryTitle
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.removed_title import RemovedTitle
from services.stats_aggregator.libraries._listing import series_key
from services.stats_aggregator.recreated._journal import CHUNK
from services.stats_aggregator.recreated._played import Group, Past

# A title keeps its line for a week once it is gone, and loses its id to another at once.
IS_THERE = (LibraryTitle.item_id.is_not(None), LibraryTitle.missed_readings == 0)


@dataclass(frozen=True)
class Known:
    # TMDB number of a series, by the id and the name it had: installed again, the server deals its ids anew. Two
    # when it gave this one to a namesake.
    numbers: Mapping[tuple[str, str | None], Collection[int]] = field(default_factory=dict)
    # Episode still there -> the id and the name of its series today.
    places: Mapping[str, tuple[str | None, str | None]] = field(default_factory=dict)
    # The series that never moved: they still bear the id and the name they were played under, or hold an episode
    # that does.
    still_there: Collection[str] = frozenset()

    @cached_property
    def _by_name(self) -> Mapping[str | None, Collection[int]]:
        named = defaultdict(set)
        for (_, key), numbers in self.numbers.items():
            named[key].update(numbers)
        return named

    def is_one(self, key: str | None) -> bool:
        """Whether TMDB gives no two numbers to the series that bore that name here."""
        return len(self._by_name[key]) < 2

    def is_another(self, group: Group, series_id: str, tmdb_id: int | None = None) -> bool:
        """Whether the series played is known not to be this one, of the same name: it is still there, or TMDB
        gives them two numbers."""
        if group.series_id != series_id and group.series_id in self.still_there:
            return True
        played = {number for played_id in group.ids for number in self.numbers.get((played_id, group.key), ())}
        now = {tmdb_id} if tmdb_id else set(self.numbers.get((series_id, group.key), ()))
        return bool(played and now) and played.isdisjoint(now)

    def never_moved(self, play: Row, series_id: str) -> bool:
        """Whether a play is of an episode still there, in a series other than ``series_id``. Not of an id given
        since to another title: its series would have neither the id nor the name the play knows."""
        there, key = self.places.get(play.item_id, (None, None))
        return there not in (None, series_id) and (play.series_id == there or series_key(play.series_name) == key)


async def read_known(db: AsyncSession, history: Iterable[Past], orphans: Collection[Past], alive: Collection[str]) -> Known:
    """``orphans``: those of the ``history`` the server no longer knows. ``alive``: the series it does, by their id."""
    if not orphans:
        return Known()
    gone, series = {past.item_id for past in orphans}, {past.key for past in orphans if past.is_episode}
    beside = {past.item_id: past for past in history if past.is_episode and past.key in series and past.item_id not in gone}
    places = await _places(db, beside)
    played = {(series_id, past.key) for past in orphans if past.is_episode for series_id in past.series_ids}
    still_there = {series_id for item_id, (series_id, _) in places.items() if series_id in beside[item_id].series_ids}
    # A library that is never read whole goes on holding what left it.
    return Known(await _numbers(db), places, {one for one in still_there | await _still_there(db, played) if one in alive})


async def _numbers(db: AsyncSession) -> dict[tuple[str, str | None], set[int]]:
    numbers = defaultdict(set)
    for model in (RemovedTitle, EmbyTmdbIndex):
        for series_id, name, tmdb_id in await db.execute(
            select(model.emby_item_id, model.title, model.tmdb_id).where(model.media_type == "tv")
        ):
            numbers[series_id, series_key(name)].add(tmdb_id)
    return numbers


async def _places(db: AsyncSession, item_ids: Iterable[str]) -> dict[str, tuple[str | None, str | None]]:
    places = {}
    for some in batched(item_ids, CHUNK, strict=False):
        for item_id, series_id, key in await db.execute(
            select(LibraryTitle.item_id, LibraryTitle.series_id, LibraryTitle.series_key).where(*IS_THERE, LibraryTitle.item_id.in_(some))
        ):
            places[item_id] = series_id, key
    return places


async def _still_there(db: AsyncSession, played: Collection[tuple[str, str | None]]) -> set[str]:
    """Those the libraries hold under the same id and the same name."""
    there = set()
    for some in batched({series_id for series_id, _ in played}, CHUNK, strict=False):
        there |= {(row.series_id, row.series_key) for row in await db.execute(
            select(LibraryTitle.series_id, LibraryTitle.series_key).where(*IS_THERE, LibraryTitle.series_id.in_(some)).distinct()
        )}
    return {series_id for series_id, _ in there & set(played)}
