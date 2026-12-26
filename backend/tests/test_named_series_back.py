"""A series found by its name takes what the media server says of its episodes once it is back, how long they last above all."""
import pytest
from sqlalchemy import select

from constants.playback import TICKS_PER_SECOND
from models.playback_stats import PlaybackSession
from services.portal.emby_index import ask_about_all_watched
from services.portal.named_series import unlink_all
from services.stats_aggregator import _waits
from tests._named_series_helpers import (  # noqa: F401 -- fixtures among them
    SEA,
    a_recalculation_awaited,
    as_sessions,
    tmdb_of_series,
    watch,
)
from tests._play_titles_helpers import a_server, repair
from tests._stats_recreated_helpers import _client, _run

pytestmark = pytest.mark.usefixtures("a_recalculation_awaited")
MINUTE = 60 * TICKS_PER_SECOND
EPISODES = SEA[:4]


async def _imported(db, **fields) -> None:
    """The history of Alice, under the ids of the episodes."""
    plays = as_sessions(watch("alice", EPISODES), completed_at=None, duration_ticks=0, **fields)
    for play in plays:
        play.session_key, play.watched_seconds = f"jsplugin_{play.session_key}", 40 * 60
    db.add_all(plays)
    await db.commit()


async def _found_by_name(db, tmdb, *, minutes: int) -> None:
    """Then given the length TMDB says."""
    tmdb.add(7, "Test Series", EPISODES, minutes=minutes)
    await _imported(db)
    await ask_about_all_watched(db)
    assert await _known(db) == [("tmdb:7:testseries", minutes)] * len(EPISODES)


async def _known(db) -> list[tuple[str | None, float | None]]:
    """The series of each play, and how many minutes it lasts."""
    plays = await db.execute(select(PlaybackSession.series_id, PlaybackSession.runtime_ticks).order_by(PlaybackSession.episode_number))
    return [(series_id, length and length / MINUTE) for series_id, length in plays]


def _held(titles=EPISODES, *, minutes: int | None, series_id: str | None = "700", item_id: str = "300-1-{}") -> list[dict]:
    """The episodes as the media server lists them."""
    return [{
        "Id": item_id.format(n), "Type": "Episode", "Name": title, "SeriesName": "Test Series", "ParentIndexNumber": 1, "IndexNumber": n,
        **({"SeriesId": series_id} if series_id else {}), **({"RunTimeTicks": minutes * MINUTE} if minutes else {}),
    } for n, title in enumerate(titles, 1)]


@pytest.mark.parametrize(("by_tmdb", "by_file"), [(60, 42), (42, 84)], ids=["its slot on television", "a double episode"])
async def test_the_file_says_how_long_it_lasts(db_session, tmdb_of_series, by_tmdb, by_file):
    """What came with an id of ours goes with it, and is not taken back afterwards."""
    await _found_by_name(db_session, tmdb_of_series, minutes=by_tmdb)
    await repair(db_session, a_server(_held(SEA[:3], minutes=by_file)))
    assert await _known(db_session) == [*[("700", by_file)] * 3, ("tmdb:7:testseries", by_tmdb)]
    await unlink_all(db_session)
    assert await _known(db_session) == [*[("700", by_file)] * 3, (None, None)]


async def test_a_length_the_media_server_does_not_know_yet_is_asked_for_again(db_session, tmdb_of_series):
    """It has just added the file. That of TMDB would stay for good."""
    await _found_by_name(db_session, tmdb_of_series, minutes=60)
    await repair(db_session, a_server(_held(minutes=None)))
    assert await _known(db_session) == [("700", None)] * len(EPISODES)
    _waits._until.clear()  # An hour later.
    await repair(db_session, a_server(_held(minutes=42)))
    assert await _known(db_session) == [("700", 42)] * len(EPISODES)


async def test_a_length_is_worth_more_than_that_of_tmdb_without_the_series(db_session, tmdb_of_series):
    await _found_by_name(db_session, tmdb_of_series, minutes=60)
    await repair(db_session, a_server(_held(minutes=42, series_id=None)))
    assert await _known(db_session) == [("tmdb:7:testseries", 42)] * len(EPISODES)


MADE_AGAIN = _held(minutes=42, series_id="900", item_id="new-{}")


async def _made_again(db) -> None:
    """Under other ids: the plays are moved to them."""
    server = _client(series=[{"Id": "900", "Name": "Test Series"}], episodes=MADE_AGAIN, names={"900": "Test Series"})
    assert (await _run(db, server, apply=True))["paired"] == len(EPISODES)


async def test_a_series_made_again_is_asked_how_long_it_lasts(db_session, tmdb_of_series):
    await _found_by_name(db_session, tmdb_of_series, minutes=60)
    await _made_again(db_session)
    assert await _known(db_session) == [("900", None)] * len(EPISODES)
    await repair(db_session, a_server(MADE_AGAIN))
    assert await _known(db_session) == [("900", 42)] * len(EPISODES)


async def test_what_the_media_server_said_before_stays(db_session):
    """How long an episode lasts, without its series, then that series made again."""
    await _imported(db_session, runtime_ticks=42 * MINUTE)
    await repair(db_session, a_server(_held(minutes=None)))
    assert await _known(db_session) == [("700", 42)] * len(EPISODES)
    await _made_again(db_session)
    assert await _known(db_session) == [("900", 42)] * len(EPISODES)
