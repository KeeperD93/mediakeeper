"""What is written of a title stays for good: in doubt, nothing is."""
from types import SimpleNamespace

import pytest
from sqlalchemy import delete

from models.playback_stats import PlaybackSession
from services.stats_aggregator import play_titles
from tests._play_titles_helpers import (
    EPISODE,
    HOUR,
    TICK,
    a_server,
    an_episode,
    an_import,
    by_key,
    repair,
)


@pytest.mark.asyncio
async def test_an_import_that_names_the_series_finds_its_episode_by_number(db_session):
    """The length of the whole series would make an episode look barely started."""
    db_session.add_all([
        an_import(key, "SERIES-1", item_type="Episode", series_name="Test Series", season_number=1, episode_number=number)
        for key, number in (("first", 1), ("twice", 2), ("unnumbered", None), ("absent", 9))
    ])
    await db_session.commit()
    server = a_server(
        [{"Id": "SERIES-1", "Type": "Series", "Name": "Test Series", "RunTimeTicks": 50 * HOUR}],
        episodes={"SERIES-1": [
            {"ParentIndexNumber": 1, "IndexNumber": 1, "RunTimeTicks": HOUR},
            {"ParentIndexNumber": 1, "IndexNumber": 2, "RunTimeTicks": HOUR},
            {"ParentIndexNumber": 1, "IndexNumber": 2, "RunTimeTicks": 2 * HOUR},
            {"RunTimeTicks": 3 * HOUR},
        ]},
    )

    result = await repair(db_session, server)

    assert set((await by_key(db_session, PlaybackSession.series_id)).values()) == {"SERIES-1"}
    assert await by_key(db_session, PlaybackSession.runtime_ticks) == {
        "js_first": HOUR, "js_twice": None, "js_unnumbered": None, "js_absent": None,
    }
    assert result["calls"] == 2 and server.asked == ["/Items", "/Shows/SERIES-1/Episodes"]


@pytest.mark.asyncio
async def test_an_episode_gone_from_the_server_is_given_to_no_namesake(db_session):
    """The only series of that name there can be the remake of the one that was watched."""
    db_session.add_all([an_episode("here", "EP-1"), an_episode("gone", "EP-2", season_number=7)])
    await db_session.commit()

    await repair(db_session, a_server([{"Id": "EP-1", **EPISODE}]))

    assert await by_key(db_session, PlaybackSession.series_id) == {"here": "SERIES-1", "gone": None}


@pytest.mark.asyncio
@pytest.mark.parametrize("trouble", [{"status": 503}, {"fail_from": 1}, {"empty": True}, {"fail_from": 2}])
async def test_a_server_in_trouble_makes_nobody_guess(db_session, monkeypatch, trouble):
    """Two series share a name, one play already knows its own: the others wait for their answer."""
    monkeypatch.setattr(play_titles, "_BATCH_SIZE", 2)
    both = {"old": "SERIES-1", "new": "SERIES-2"}
    db_session.add_all([an_episode(f"{which}-{n}", f"{which}-{n}") for which in both for n in range(2)])
    db_session.add(an_episode("known", "old-9", series_id="SERIES-1"))
    await db_session.commit()
    held = [{"Id": f"{which}-{n}", **EPISODE, "SeriesId": series} for which, series in both.items() for n in range(2)]

    await repair(db_session, a_server(held, **trouble))
    stored = await by_key(db_session, PlaybackSession.series_id)
    assert all(series in (None, both[key[:3]]) for key, series in stored.items() if key != "known")

    play_titles._waits.clear()
    await repair(db_session, a_server(held))
    assert await by_key(db_session, PlaybackSession.series_id) == {
        "old-0": "SERIES-1", "old-1": "SERIES-1", "new-0": "SERIES-2", "new-1": "SERIES-2", "known": "SERIES-1",
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(("title", "believed"), [
    ({"SeriesName": "TEST-SÉRIES"}, True),
    ({"SeriesName": "Another Series"}, False),
    ({}, False),
    # Renamed since: the same place in it, and the same length.
    ({"SeriesName": "Renamed", "ParentIndexNumber": 1, "IndexNumber": 1, "RunTimeTicks": HOUR + TICK}, True),
    ({"SeriesName": "Renamed", "ParentIndexNumber": 1, "IndexNumber": 1, "RunTimeTicks": HOUR + 5 * TICK}, False),
    ({"SeriesName": "Renamed", "ParentIndexNumber": 1, "IndexNumber": 2, "RunTimeTicks": HOUR}, False),
    ({"SeriesName": "Renamed", "ParentIndexNumber": 1, "IndexNumber": 1}, False),
    ({"Type": "Movie", "SeriesName": "Test Series"}, False),
])
async def test_an_id_the_server_gave_to_another_title_is_not_believed(db_session, title, believed):
    """Installed again, it counts from one."""
    db_session.add(an_episode("k1", "512", duration_ticks=HOUR))
    await db_session.commit()

    await repair(db_session, a_server([{"Id": "512", "Type": "Episode", "SeriesId": "SERIES-1", **title}]))

    assert await by_key(db_session, PlaybackSession.series_id) == {"k1": "SERIES-1" if believed else None}


@pytest.mark.asyncio
@pytest.mark.parametrize("title", [
    {"Type": "Movie", "Name": "Another Movie"},
    {"Type": "Episode", "Name": "Test Movie", "SeriesName": "Another Series"},
    {"Type": "Series", "Name": "Test Movie"},
])
async def test_no_imported_film_takes_the_length_of_another_title(db_session, title):
    db_session.add(an_import("film", "513", item_name="Test Movie"))
    await db_session.commit()

    await repair(db_session, a_server([{"Id": "513", "RunTimeTicks": HOUR, **title}]))

    assert await by_key(db_session, PlaybackSession.runtime_ticks) == {"js_film": None}


@pytest.mark.asyncio
async def test_a_title_the_server_knows_nothing_of_is_asked_about_less_and_less(db_session, monkeypatch):
    clock = SimpleNamespace(monotonic=lambda: clock.now, now=0)
    monkeypatch.setattr(play_titles, "time", clock)
    db_session.add(an_episode("gone", "EP-1"))
    await db_session.commit()

    asked_at = []
    for hour in range(72):
        clock.now = hour * 3600
        if (await repair(db_session, a_server()))["calls"]:
            asked_at.append(hour)
    assert asked_at == [0, 1, 3, 7, 15, 31, 55]

    # A server that did not answer at all makes nobody wait longer.
    clock.now = 80 * 3600
    assert (await repair(db_session, a_server(status=503)))["asked"] == 0
    found = await repair(db_session, a_server([{"Id": "EP-1", **EPISODE}]))
    assert (found["series"], play_titles._waits) == (1, {})


@pytest.mark.asyncio
async def test_a_play_deleted_meanwhile_costs_the_others_nothing(db_session):
    """The answers are awaited without a connection, and the history moves on."""
    db_session.add_all([an_episode(f"k{n}", f"EP-{n}") for n in range(3)])
    await db_session.commit()
    server = a_server([{"Id": f"EP-{n}", **EPISODE} for n in range(3)])
    answer = server.get.side_effect

    async def get(*args, **kwargs):
        assert not db_session.in_transaction()
        await db_session.execute(delete(PlaybackSession).where(PlaybackSession.session_key == "k1"))
        await db_session.commit()
        return await answer(*args, **kwargs)

    server.get.side_effect = get
    await repair(db_session, server)

    assert await by_key(db_session, PlaybackSession.series_id) == {"k0": "SERIES-1", "k2": "SERIES-1"}
