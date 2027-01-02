"""The names a relink wrote, when the media server changes its mind since: a folder it had not recognised, or had
taken for another series. The ids stay then, and nothing else would ever look at those plays again."""
import logging
from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping

from sqlalchemy import Row, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.base import storable
from models.library_title import LibraryTitle
from models.playback_stats import PlaybackSession
from services.portal.recalc_lock import outside_recalculation
from services.stats_aggregator.libraries._listing import series_key
from services.stats_aggregator.recreated._journal import (
    Renamed,
    journal_relink,
    plays_named_by_us,
)
from services.stats_aggregator.recreated._known import IS_THERE
from services.stats_aggregator.recreated._library import at_rest
from services.stats_aggregator.recreated._played import by_item
from services.stats_aggregator.recreated._series import Moves, write_moves
from services.title_evidence import Clues, are_same_files, compare_series

logger = logging.getLogger("mediakeeper.stats.aggregator")

_NAME_LENGTH = PlaybackSession.series_name.type.length
# The id of a series, and a name it was played under.
type Named = tuple[str, str]


async def follow_new_names(
    db: AsyncSession, history: Iterable[Row], alive: Mapping[str, str], *, admin_user_id: int | None,
) -> None:
    """``alive``: what the media server calls today each series it knows, by its id."""
    # As the history writes it, or one it had to cut would look new every hour.
    names = {series_id: storable(name, _NAME_LENGTH) for series_id, name in alive.items() if name}
    played: dict[Named, list[Row]] = defaultdict(list)
    for row in history:
        if row.series_name and names.get(row.series_id, row.series_name) != row.series_name:
            played[row.series_id, row.series_name].append(row)
    # In another language since, a whole library differs from its plays: only the names a relink wrote are compared.
    ours = await plays_named_by_us(db) if played else {}
    written = {one.name for one in ours.values()}
    played = {named: rows for named, rows in played.items() if named[1] in written}
    if not played:
        return
    async with outside_recalculation(db) as is_free:
        if not is_free:
            return
        moves = [
            {"from": name, "to": names[series_id], "plays": plays, "of": series_id}
            for (series_id, name), plays in (await _to_rename(db, await _proved(db, played, names), names, ours)).items()
        ]
        if moves:
            await journal_relink(db, {}, moves, [], [], admin_user_id=admin_user_id)
            await write_moves(db, Moves([], moves))
            await db.commit()
            logger.info("[RECREATED] %s series called otherwise since their plays were relinked", len(moves))


async def _proved(db: AsyncSession, played: Mapping[Named, list[Row]], names: Mapping[str, str]) -> set[Named]:
    """Those whose id is still that of the series played: installed again, the server deals it to another, and those of
    its episodes as well. Only a library just read whole can tell."""
    title, libraries = LibraryTitle, await at_rest(db)
    today = {row.item_id: row for row in await db.execute(
        select(title.item_id, title.series_id, title.season_number, title.episode_number, title.name, title.runtime_ticks)
        .where(*IS_THERE, title.library_id.in_(libraries), title.series_id.in_({series_id for series_id, _ in played}))
    )}
    proved = set()
    for (series_id, name), rows in played.items():
        pairs = [
            (past.clues, Clues.of([now.name], [now.runtime_ticks])) for past in by_item(rows)
            if (now := today.get(past.item_id)) and now.series_id == series_id and (now.season_number, now.episode_number) in past.numbers
        ]
        proof = compare_series(pairs)
        is_respelled = series_key(name) == series_key(names[series_id])
        if proof.by_titles or is_respelled and proof.same or are_same_files(pairs, len(pairs), is_akin=True):
            proved.add((series_id, name))
    return proved


async def _to_rename(
    db: AsyncSession, proved: Collection[Named], names: Mapping[str, str], ours: Mapping[int, Renamed],
) -> dict[Named, list[int]]:
    """All the plays of a series under a name that a relink wrote, or it would be cut in two."""
    plays: dict[Named, list[int]] = defaultdict(list)
    for play in await db.execute(
        select(PlaybackSession.id, PlaybackSession.series_id, PlaybackSession.series_name)
        .where(PlaybackSession.series_name.in_({name for _, name in proved})).order_by(PlaybackSession.id)
    ):
        series_id = play.series_id
        if series_id not in names:
            # Left aside by the relink, that took it along for a spelling: it only follows another one.
            if not (one := ours.get(play.id)) or series_key(names.get(one.series_id)) != series_key(play.series_name):
                continue
            series_id = one.series_id
        if (series_id, play.series_name) in proved:
            plays[series_id, play.series_name].append(play.id)
    return {named: some for named, some in plays.items() if not ours.keys().isdisjoint(some)}
