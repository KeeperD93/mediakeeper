"""What changes on the plays of a series found again: its id, then its name.

Another series can bear that name: it left, it was found again too, or it never moved. So what is written goes to
the plays proved to be of this one, and to those that bear the id it had once most of its episodes are back. Its name
and its id go together: what has the one without the other would not follow when the series is called otherwise again.
"""
from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import cached_property
from itertools import batched
from typing import NamedTuple

from sqlalchemy import Row, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from models.playback_stats import PlaybackCompletion, PlaybackSession
from models.portal.removed_title import RemovedTitle
from services.portal.named_ids import is_named
from services.stats_aggregator.libraries._listing import series_key
from services.stats_aggregator.recreated._journal import CHUNK
from services.stats_aggregator.recreated._known import Known
from services.stats_aggregator.recreated._lookup import Number
from services.stats_aggregator.recreated._played import Group


@dataclass
class SeriesFound:
    """A series the server recreated, next to what the history holds of it."""

    id: str
    name: str
    group: Group
    # Its episodes today.
    today: Collection[str]
    # Those played, by the id they had, that are proved to be one of them.
    back: set[str]
    # What it was found by.
    by: str
    # Where it holds an episode today.
    numbers: Collection[Number]
    # Whether nothing tells of another series that would have borne the name it was played under.
    is_alone: bool = True
    # ``{(old id, name)}``: what else it is proved to have been played as.
    known_as: set[tuple[str, str | None]] = field(default_factory=set)

    @cached_property
    def _last_of(self) -> Mapping[int, int]:
        """The last episode it holds of each season."""
        last: dict[int, int] = {}
        for season, number in self.numbers:
            if season is not None and number is not None:
                last[season] = max(number, last.get(season, number))
        return last

    @property
    def new_names(self) -> dict[str, str]:
        """Every spelling it was played under that is not that of today."""
        return dict.fromkeys(self.group.names - {self.name}, self.name) if self.name else {}

    @property
    def is_respelled(self) -> bool:
        """Whether its name is the same, but for its spelling."""
        return series_key(self.name) == self.group.key

    @property
    def former_ids(self) -> set[str | None]:
        """Those the plays of its episodes that are back bore."""
        return {series_id for past in self.group.pasts if past.item_id in self.back for series_id in past.values("series_id")}

    def is_of(self, play: Row) -> bool:
        """Whether a play is of the series as it was: one of its episodes gone, or its id."""
        key = series_key(play.series_name)
        if key != self.group.key:
            return (play.series_id, key) in self.known_as
        return play.item_id in self.group.items or play.series_id in self.group.ids

    def has_lost(self, play: Row) -> bool:
        """Whether a play of its name can only be of an episode deleted from a season it still holds."""
        number = play.season_number, play.episode_number
        return (
            self.is_alone and (not play.series_id or play.series_id in self.group.ids)
            and None not in number and number not in self.numbers and play.episode_number < self._last_of.get(play.season_number, 0)
        )


class Moves(NamedTuple):
    """``{"from", "to", "plays"}`` each: no old value tells a series by itself, two can have borne it. And for a name,
    the series it is now that ``of``."""

    series_ids: list[dict]
    names: list[dict]


async def plan_moves(db: AsyncSession, found: Sequence[SeriesFound], known: Known) -> Moves:
    ids: dict[int, tuple[str | None, str]] = {}
    names: dict[int, tuple[str, str, str]] = {}
    found_in = {item_id: one.id for one in found for item_id in one.back}
    bearers: dict[str | None, set[str]] = defaultdict(set)
    for one in found:
        bearers[one.group.key].add(one.id)
    for one in found:
        has_a_rival = len(bearers[one.group.key]) > 1
        plays = []
        for play in await _plays_near(db, one):
            if play.item_id in one.back or not (found_in.get(play.item_id, one.id) != one.id or known.never_moved(play, one.id)):
                plays.append(play)
            elif play.series_name in one.group.names:
                has_a_rival = True

        followed = _followed(one, plays)
        new_names = one.new_names
        moved = [
            play for play in plays if play.item_id in one.back or play.series_id in followed and one.is_of(play)
            # Left behind, they would cut a series in two, and a day of it with them: at once, or the next time it is renamed.
            # Under the only name it ever had, nothing is cut, and an episode can just be on its way.
            or new_names and play.series_name in one.group.names and not has_a_rival and one.has_lost(play)
        ]
        ids |= {play.id: (play.series_id, one.id) for play in moved if play.series_id != one.id}

        # Only spelled another way, it takes along whatever is left of that name, that nobody else has a claim on.
        all_follow = one.is_respelled and not has_a_rival
        sure = {play.id for play in moved}
        names |= {
            play.id: (play.series_name, one.name, one.id) for play in plays if play.series_name in new_names and (
                all_follow or play.id in sure or play.series_id == one.id or play.item_id in one.today
            )
        }
    return Moves(_by_value(ids, "from", "to"), _by_value(names, "from", "to", "of"))


async def _plays_near(db: AsyncSession, one: SeriesFound) -> Sequence[Row]:
    """Those of its names, and of its ids under any other. Read again: some came while the server answered."""
    return (await db.execute(
        select(
            PlaybackSession.id, PlaybackSession.item_id, PlaybackSession.series_name, PlaybackSession.series_id, PlaybackSession.season_number,
            PlaybackSession.episode_number,
        ).where(or_(PlaybackSession.series_name.in_(one.group.names), PlaybackSession.series_id.in_(one.group.ids)))
        .order_by(PlaybackSession.id)
    )).all()


def _followed(one: SeriesFound, plays: Iterable[Row]) -> set[str]:
    """The old ids most episodes of are back: one episode proves little of the others, since two series can share a title."""
    under: dict[str, set[str]] = defaultdict(set)
    for play in plays:
        if play.series_id and one.is_of(play):
            under[play.series_id].add(play.item_id)
    return {series_id for series_id, items in under.items() if 2 * len(items & one.back) > len(items)}


def _by_value(moves: Mapping[int, tuple], *said: str) -> list[dict]:
    plays: dict[tuple, list[int]] = defaultdict(list)
    for play_id, move in moves.items():
        plays[move].append(play_id)
    return [{**dict(zip(said, move, strict=True)), "plays": ids} for move, ids in plays.items()]


async def write_moves(db: AsyncSession, moves: Moves) -> int:
    """Returns how many rows took another name."""
    renamed = 0
    for column, some in (("series_id", moves.series_ids), ("series_name", moves.names)):
        for move in some:
            for plays in batched(move["plays"], CHUNK, strict=False):
                for model, play_id in ((PlaybackSession, PlaybackSession.id), (PlaybackCompletion, PlaybackCompletion.session_id)):
                    res = await db.execute(update(model).where(play_id.in_(plays)).values({column: move["to"]}))
                    renamed += (res.rowcount or 0) if column == "series_name" else 0
    return renamed


async def forget_given_lengths(db: AsyncSession, item_ids: Iterable[str]) -> None:
    """The length that came with an id of ours goes once its episode is back, and only then: the server says how
    long its file lasts, and nothing would say it again of one that is gone. The play may bear another id by then:
    the name of its series tells that we gave it."""
    named = await db.scalars(select(RemovedTitle.title).where(is_named(RemovedTitle.emby_item_id)))
    ours = {series_key(name) for name in named}
    if not ours:
        return
    for items in batched(item_ids, CHUNK, strict=False):
        plays = await db.execute(
            select(PlaybackSession.id, PlaybackSession.series_name)
            .where(PlaybackSession.item_id.in_(items), PlaybackSession.runtime_ticks.is_not(None))
        )
        given = [play.id for play in plays if series_key(play.series_name) in ours]
        for some in batched(given, CHUNK, strict=False):
            await db.execute(update(PlaybackSession).where(PlaybackSession.id.in_(some)).values(runtime_ticks=None))
