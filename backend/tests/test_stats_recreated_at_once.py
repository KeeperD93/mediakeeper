"""A folder that holds everything was renamed: thousands of series are made again at once, and each is looked at for
itself, not once for every other."""
from types import SimpleNamespace

import pytest

from services.stats_aggregator.recreated._known import Known
from services.stats_aggregator.recreated._lookup import Episodes, Server
from services.stats_aggregator.recreated._pairing import pair_orphans
from services.stats_aggregator.recreated._played import Group, by_item
from services.stats_aggregator.recreated._series import SeriesFound, plan_moves
from tests._recreated_series_helpers import held, plays_of, server_of, story

pytestmark = pytest.mark.asyncio
EPISODES = range(1, 4)


class _Row(SimpleNamespace):
    """What the history says of an episode, and how many times its series was read."""

    reads = 0
    item_type, file_name, bears_its_series = "Episode", None, False

    def __getattribute__(self, name):
        if name == "series_id":
            _Row.reads += 1
            return object.__getattribute__(self, "of")
        return object.__getattribute__(self, name)


async def _reads_of_a_row(series: int) -> float:
    rows = [_Row(
        item_id=f"old{s}-{n}", item_name=story(n), series_name=f"Test {s}", of=f"old{s}", season_number=1, episode_number=n, runtime_ticks=1,
    ) for s in range(series) for n in EPISODES]
    server = server_of(*(held(f"new{s}", EPISODES, name=f"Test {s}", title=story) for s in range(series)))
    history, _Row.reads = by_item(rows), 0
    pairing = await pair_orphans(None, Server(server, "http://emby.test", "k"), Known(), history, history)
    assert len(pairing.pairs) == len(rows)
    return _Row.reads / len(rows)


async def test_a_play_is_read_as_often_for_forty_series_as_for_four():
    assert await _reads_of_a_row(40) == await _reads_of_a_row(4)


class _Back(set):
    reads = 0

    def __iter__(self):
        _Back.reads += 1
        return super().__iter__()


async def _reads_of_what_is_back(db, series: int) -> float:
    found = []
    for s in range(series):
        plays = plays_of(f"many{series}-{s}", EPISODES, name=f"Many {series} {s}", series_id=f"old{s}", title=story)
        db.add_all(plays)
        rows = [_Row(
            item_id=play.item_id, item_name=play.item_name, series_name=play.series_name, of=play.series_id, season_number=1,
            episode_number=play.episode_number, runtime_ticks=1,
        ) for play in plays]
        group = Group(f"many{series}{s}", f"old{s}", by_item(rows))
        found.append(SeriesFound(f"new{s}", f"Many-{series}-{s}", group, Episodes().ids, _Back(group.items), "name", ()))
    await db.commit()
    _Back.reads = 0
    moves = await plan_moves(db, found, Known())
    assert (len(moves.names), len(moves.series_ids)) == (series, series)
    return _Back.reads / series


async def test_what_is_written_for_a_series_does_not_go_through_all_the_others(db_session):
    assert await _reads_of_what_is_back(db_session, 30) == await _reads_of_what_is_back(db_session, 3)
