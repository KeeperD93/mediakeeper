"""A series brought by an import, then made again: each of its plays goes to its own episode, or stays.

Such a play can bear the id of its series in place of its episode, and no length but the one TMDB gave.
"""
import pytest
from sqlalchemy import select

from constants.playback import TICKS_PER_SECOND
from models.playback_stats import PlaybackSession
from services.portal.named_series import NamedSeries, link_plays
from tests._stats_recreated_helpers import _client, _episode, _run

pytestmark = pytest.mark.asyncio
LENGTH = 23 * 60 * TICKS_PER_SECOND


def _imported(key: str, item_id: str, number: int) -> PlaybackSession:
    return _episode(key, item_id, 1, number, runtime=0)


def _server(*numbers: int):
    """« Test Series », that came back with these episodes only."""
    return _client(
        series=({"Id": "series-new", "Name": "Test Series"},), names={"series-new": "Test Series"},
        episodes=[{"Id": f"new-{n}", "ParentIndexNumber": 1, "IndexNumber": n} for n in numbers],
    )


async def _relink(db, plays, server) -> dict:
    db.add_all(plays)
    await db.commit()
    return await _run(db, server, apply=True)


async def _history(db, *columns) -> dict:
    rows = await db.execute(select(PlaybackSession.session_key, *columns).order_by(PlaybackSession.id))
    return {key: tuple(values) for key, *values in rows}


@pytest.mark.parametrize("held", [(3,), (1, 2, 3, 4, 5)], ids=["one is back", "all are back"])
async def test_the_episodes_imported_under_the_id_of_their_series_are_no_single_one(db_session, held):
    """Five episodes bear one id: the only one that is back took the plays of the four others."""
    plays = [_imported(f"js_{n}", "series-old", n) for n in range(1, 6)]
    out = await _relink(db_session, plays, _server(*held))

    assert (out["paired"], [title["reason"] for title in out["skipped_titles"]]) == (0, ["title_uncertain"])
    assert set((await _history(db_session, PlaybackSession.item_id)).values()) == {("series-old",)}


async def test_one_episode_imported_under_the_id_of_its_series_is_that_one(db_session):
    plays = [_imported(f"js_{again}", "series-old", 3) for again in range(2)]
    out = await _relink(db_session, plays, _server(1, 3))

    assert out["paired"] == 1
    assert set((await _history(db_session, PlaybackSession.item_id)).values()) == {("new-3",)}


async def test_the_file_played_tells_an_episode_the_server_numbered_again(db_session):
    """It kept its id under two numbers, then was made again."""
    file = "Test.Series.Special.mkv"
    plays = [_episode("before", "old", 0, 62, title="Test Special", file_name=file), _episode("after", "old", 0, 4, title="Test Special")]
    server = _client(
        series=({"Id": "series-new", "Name": "Test Series"},), names={"series-new": "Test Series"},
        episodes=[{"Id": "new", "ParentIndexNumber": 0, "IndexNumber": 9, "Name": "Test Special", "Path": f"/media/{file}"}],
    )
    out = await _relink(db_session, plays, server)

    assert out["paired"] == 1
    assert set((await _history(db_session, PlaybackSession.item_id)).values()) == {("new",)}


async def _found_by_its_name(db, numbers) -> None:
    """Imported, then linked by MediaKeeper to its number at TMDB, that says how long its episodes last."""
    plays = [_imported(f"jsplugin_{n}", f"old-{n}", n) for n in numbers]
    db.add_all(plays)
    await db.flush()
    ids = [play.id for play in plays]
    await link_plays(db, NamedSeries(12345, "Test Series", 2001, "en", [18], None), ids, dict.fromkeys(ids, LENGTH))
    await db.commit()


async def test_an_episode_that_did_not_come_back_keeps_the_length_it_was_given(db_session):
    """It follows its series to the new id, and nothing would ever say again how long it lasts."""
    await _found_by_its_name(db_session, range(1, 11))
    await _relink(db_session, [], _server(*range(1, 7)))

    assert await _history(db_session, PlaybackSession.item_id, PlaybackSession.series_id, PlaybackSession.runtime_ticks) == {
        # The media server is asked how long its own files last.
        **{f"jsplugin_{n}": (f"new-{n}", "series-new", None) for n in range(1, 7)},
        **{f"jsplugin_{n}": (f"old-{n}", "series-new", LENGTH) for n in range(7, 11)},
    }


async def test_a_length_we_gave_goes_whenever_its_episode_comes_back(db_session):
    """The folder is read in two times: by the second one, its series bears no id of ours any more."""
    await _found_by_its_name(db_session, range(1, 6))
    await _relink(db_session, [], _server(1, 2, 3))
    await _relink(db_session, [], _server(1, 2, 3, 4, 5))

    assert set((await _history(db_session, PlaybackSession.item_id, PlaybackSession.runtime_ticks)).values()) == {
        (f"new-{n}", None) for n in range(1, 6)
    }
