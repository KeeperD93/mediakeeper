"""What is written of a title stays for good: in doubt, nothing is."""
from types import SimpleNamespace

import pytest
from sqlalchemy import delete

from models.playback_stats import PlaybackSession
from models.portal.removed_title import RemovedTitle
from services.stats_aggregator import _media_server, _waits
from tests._play_titles_helpers import (
    EPISODE,
    HOUR,
    TICK,
    a_known_film,
    a_server,
    an_episode,
    an_import,
    by_key,
    repair,
)


@pytest.mark.asyncio
async def test_an_import_that_names_the_series_finds_its_episode_in_it(db_session):
    """The length of the whole series would make an episode look barely started, and a series of
    that name that does not hold the episode is another one."""
    db_session.add_all([
        an_import(key, "SERIES-1", item_type="Episode", series_name="Test Series", season_number=1, episode_number=number, item_name=name)
        for key, number, name in (
            ("first", 1, "The first"), ("twice", 2, "The second"), ("unnumbered", None, "The third"),
            ("absent", 9, "The first"), ("another", 1, "Another one"), ("untitled", 4, "Episode 4"),
        )
    ])
    await db_session.commit()
    server = a_server(
        [{"Id": "SERIES-1", "Type": "Series", "Name": "Test Series", "RunTimeTicks": 50 * HOUR}],
        episodes={"SERIES-1": [
            {"Name": name, "ParentIndexNumber": 1, "IndexNumber": number, "RunTimeTicks": hours * HOUR}
            for name, number, hours in (
                ("The first", 1, 1), ("The second", 2, 1), ("The second", 2, 2), ("The third", 3, 3), ("Episode 4", 4, 4),
            )
        ]},
    )

    result = await repair(db_session, server)

    assert await by_key(db_session, PlaybackSession.series_id) == {
        "js_first": "SERIES-1", "js_twice": "SERIES-1", "js_unnumbered": "SERIES-1",
        "js_absent": None, "js_another": None, "js_untitled": None,
    }
    assert await by_key(db_session, PlaybackSession.runtime_ticks) == {
        "js_first": HOUR, "js_twice": None, "js_unnumbered": 3 * HOUR,
        "js_absent": None, "js_another": None, "js_untitled": None,
    }
    assert result["calls"] == 2 and server.asked == ["/Items", "/Shows/SERIES-1/Episodes"]


@pytest.mark.asyncio
async def test_a_series_of_another_name_under_the_id_of_an_import_is_another_one(db_session):
    """It can hold an episode of that title all the same."""
    db_session.add(an_import("first", "SERIES-1", item_type="Episode", series_name="Test Series", item_name="The first"))
    await db_session.commit()

    await repair(db_session, a_server(
        [{"Id": "SERIES-1", "Type": "Series", "Name": "Another Series"}],
        episodes={"SERIES-1": [{"Name": "The first", "RunTimeTicks": HOUR}]},
    ))

    assert await by_key(db_session, PlaybackSession.series_id) == {"js_first": None}
    assert await by_key(db_session, PlaybackSession.runtime_ticks) == {"js_first": None}


@pytest.mark.asyncio
async def test_an_episode_erased_from_the_disk_keeps_its_length_to_itself(db_session):
    """The server goes on listing it, with whatever length its catalogue announces: the file played had another."""
    gone = {"LocationType": "Virtual", "RunTimeTicks": HOUR}
    db_session.add_all([
        an_import("by-series", "SERIES-1", item_type="Episode", series_name="Test Series", item_name="The first"),
        an_import("by-episode", "EP-1", item_type="Episode", series_name="Test Series", item_name="An episode"),
    ])
    await db_session.commit()
    server = a_server(
        [{"Id": "SERIES-1", "Type": "Series", "Name": "Test Series"}, {"Id": "EP-1", **EPISODE, **gone}],
        episodes={"SERIES-1": [{"Name": "The first", **gone}]},
    )

    await repair(db_session, server)

    assert set((await by_key(db_session, PlaybackSession.series_id)).values()) == {"SERIES-1"}
    assert set((await by_key(db_session, PlaybackSession.runtime_ticks)).values()) == {None}
    for call in server.get.await_args_list:
        assert "LocationType" in call.kwargs["params"]["Fields"].split(",")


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
    monkeypatch.setattr(_media_server, "BATCH_SIZE", 2)
    both = {"old": "SERIES-1", "new": "SERIES-2"}
    db_session.add_all([an_episode(f"{which}-{n}", f"{which}-{n}") for which in both for n in range(2)])
    db_session.add(an_episode("known", "old-9", series_id="SERIES-1"))
    await db_session.commit()
    held = [{"Id": f"{which}-{n}", **EPISODE, "SeriesId": series} for which, series in both.items() for n in range(2)]

    await repair(db_session, a_server(held, **trouble))
    stored = await by_key(db_session, PlaybackSession.series_id)
    assert all(series in (None, both[key[:3]]) for key, series in stored.items() if key != "known")

    _waits._until.clear()
    await repair(db_session, a_server(held))
    assert await by_key(db_session, PlaybackSession.series_id) == {
        "old-0": "SERIES-1", "old-1": "SERIES-1", "new-0": "SERIES-2", "new-1": "SERIES-2", "known": "SERIES-1",
    }


_IN_PLACE = {"ParentIndexNumber": 1, "IndexNumber": 1, "RunTimeTicks": HOUR + TICK}
_RENAMED = {"SeriesName": "Renamed", **_IN_PLACE}


@pytest.mark.asyncio
@pytest.mark.parametrize(("played", "title", "believed"), [
    ("An episode", {"SeriesName": "TEST-SÉRIES", "Name": "AN ÉPISODE"}, True),
    # Two series of one name, or the same one a few episodes further: only the episode tells.
    ("An episode", {**_IN_PLACE, "Name": "Another one"}, False),
    ("An episode", {}, False),
    ("Episode 1", {**_IN_PLACE, "Name": "Episode 1"}, True),
    ("Episode 1", {**_IN_PLACE, "Name": "Titled since"}, True),
    ("Episode 1", {**_IN_PLACE, "Name": "Episode 1", "IndexNumber": 2}, False),
    ("Episode 1", {**_IN_PLACE, "Name": "Episode 1", "RunTimeTicks": HOUR + 5 * TICK}, False),
    # Renamed since: the same title, the same place in it and the same length.
    ("An episode", {**_RENAMED, "Name": "An episode"}, True),
    ("An episode", {**_RENAMED, "Name": "Another one"}, False),
    ("Episode 1", {**_RENAMED, "Name": "Episode 1"}, False),
    ("An episode", {**_RENAMED, "Name": "An episode", "RunTimeTicks": HOUR + 5 * TICK}, False),
    ("An episode", {**_RENAMED, "Name": "An episode", "IndexNumber": 2}, False),
    ("An episode", {**_RENAMED, "Name": "An episode", "RunTimeTicks": None}, False),
    ("An episode", {"Name": "An episode", "Type": "Movie"}, False),
])
async def test_an_id_the_server_gave_to_another_title_is_not_believed(db_session, played, title, believed):
    """Installed again, it counts from one."""
    db_session.add(an_episode("k1", "512", item_name=played, duration_ticks=HOUR))
    await db_session.commit()

    await repair(db_session, a_server([
        {"Id": "512", "Type": "Episode", "SeriesId": "SERIES-1", "SeriesName": "Test Series", **title},
    ]))

    assert await by_key(db_session, PlaybackSession.series_id) == {"k1": "SERIES-1" if believed else None}


@pytest.mark.asyncio
@pytest.mark.parametrize(("title", "listed", "believed"), [
    ("Episode 1", {}, False),
    ("An episode", {"Name": "Another one"}, False),
    ("An episode", {}, True),
    ("An episode", {"IndexNumber": 2}, False),
    ("An episode", {"RunTimeTicks": HOUR + 5 * TICK}, False),
])
async def test_a_series_under_the_id_of_a_collected_play_has_to_prove_its_episode(db_session, title, listed, believed):
    """The collector only ever kept the id of the episode: the ids have moved, and a namesake proves nothing."""
    db_session.add(an_episode("k1", "512", item_name=title, duration_ticks=HOUR))
    await db_session.commit()
    listing = {"512": [{"Name": title, "ParentIndexNumber": 1, "IndexNumber": 1, "RunTimeTicks": HOUR, **listed}]}

    await repair(db_session, a_server([{"Id": "512", "Type": "Series", "Name": "Test Series"}], episodes=listing))

    assert await by_key(db_session, PlaybackSession.series_id) == {"k1": "512" if believed else None}


@pytest.mark.asyncio
async def test_a_server_installed_again_gives_no_play_to_the_series_next_door(db_session):
    """Two series of one name, side by side: one file more before them, and every id moves by one."""
    db_session.add_all([
        an_episode(f"first-{n}", str(500 + n), item_name=f"First story {n}", episode_number=n, duration_ticks=HOUR + n * TICK)
        for n in range(1, 6)
    ])
    await db_session.commit()
    both = [("490", f"First story {n}", n) for n in range(2, 5)] + [("505", f"Second story {n}", n) for n in range(1, 4)]
    held = [
        {
            "Id": str(500 + n), "Type": "Episode", "Name": name, "SeriesId": series_id, "SeriesName": "Test Series",
            "ParentIndexNumber": 1, "IndexNumber": number, "RunTimeTicks": HOUR + number * TICK,
        } for n, (series_id, name, number) in enumerate(both, start=1)
    ]
    # The fourth id is now the second series itself, and the fifth one of its episodes.
    held[3] = {"Id": "504", "Type": "Series", "Name": "Test Series"}

    await repair(db_session, a_server(held, episodes={"504": held[4:]}))

    assert set((await by_key(db_session, PlaybackSession.series_id)).values()) == {None}


@pytest.mark.asyncio
async def test_a_play_does_not_answer_for_another_under_its_id(db_session):
    """Both say the same but for the length: the id was another episode's before the server was installed again."""
    db_session.add_all([
        an_episode("before", "512", item_name="Episode 1", duration_ticks=2 * HOUR),
        an_episode("since", "512", item_name="Episode 1", duration_ticks=HOUR),
    ])
    await db_session.commit()

    await repair(db_session, a_server([{"Id": "512", **EPISODE, **_IN_PLACE, "Name": "Episode 1"}]))

    assert await by_key(db_session, PlaybackSession.series_id) == {"before": None, "since": "SERIES-1"}


@pytest.mark.asyncio
@pytest.mark.parametrize("title", [
    {"Type": "Movie", "Name": "Another Movie"},
    {"Type": "Episode", "Name": "Test Movie", "SeriesName": "Another Series"},
    {"Type": "Series", "Name": "Test Movie"},
])
async def test_no_imported_film_takes_the_length_of_another_title(db_session, title):
    db_session.add_all([an_import("film", "513", item_name="Test Movie"), a_known_film("513", "Test Movie")])
    await db_session.commit()

    await repair(db_session, a_server([{"Id": "513", "RunTimeTicks": HOUR, **title}]))

    assert await by_key(db_session, PlaybackSession.runtime_ticks) == {"js_film": None}


@pytest.mark.asyncio
@pytest.mark.parametrize(("known", "length"), [
    ([], None),
    ([("513", 1, "Another Movie")], None),
    ([("513", 1, "Test Movie")], HOUR),
    ([("513", 1, "Test Movie"), ("514", 2, "TEST-MOVIE")], None),
    # Two copies of one film.
    ([("513", 1, "Test Movie"), ("514", 1, "Test Movie")], HOUR),
])
async def test_the_name_of_an_imported_film_has_to_be_its_own(db_session, known, length):
    """The import kept nothing else, and its id can be the one of another film of that name now."""
    db_session.add(an_import("film", "513", item_name="Test Movie"))
    db_session.add_all([a_known_film(item_id, name, tmdb_id) for item_id, tmdb_id, name in known])
    await db_session.commit()

    await repair(db_session, a_server([{"Id": "513", "Type": "Movie", "Name": "Test Movie", "RunTimeTicks": HOUR}]))

    assert await by_key(db_session, PlaybackSession.runtime_ticks) == {"js_film": length}


@pytest.mark.asyncio
@pytest.mark.parametrize(("media_type", "length"), [("movie", None), ("tv", HOUR)])
async def test_a_film_gone_from_the_library_still_bore_its_name(db_session, media_type, length):
    db_session.add_all([
        an_import("film", "513", item_name="Test Movie"), a_known_film("513", "Test Movie"),
        RemovedTitle(emby_item_id="400", tmdb_id=2, media_type=media_type, title="Test Movie"),
    ])
    await db_session.commit()

    await repair(db_session, a_server([{"Id": "513", "Type": "Movie", "Name": "Test Movie", "RunTimeTicks": HOUR}]))

    assert await by_key(db_session, PlaybackSession.runtime_ticks) == {"js_film": length}


@pytest.mark.asyncio
async def test_a_title_the_server_knows_nothing_of_is_asked_about_less_and_less(db_session, monkeypatch):
    clock = SimpleNamespace(monotonic=lambda: clock.now, now=0)
    monkeypatch.setattr(_waits, "time", clock)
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
    assert (found["series"], _waits._until) == (1, {})


@pytest.mark.asyncio
async def test_a_play_without_an_id_is_not_asked_about(db_session):
    """Asked for no title in particular, the server gives them all."""
    db_session.add(an_episode("k", ""))
    await db_session.commit()

    assert (await repair(db_session, a_server()))["calls"] == 0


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
