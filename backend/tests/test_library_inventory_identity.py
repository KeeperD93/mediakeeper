"""Which title an id designates, when a title came, and the number that tells it elsewhere: what a
media server installed again, a file replaced or a title index a few hours late must not blur."""
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete

from core.datetimes import to_utc
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from services.stats_aggregator.libraries import _listing
from tests._library_inventory_helpers import (
    HOUR,
    SECOND,
    START,
    MediaServer,
    episode,
    film,
    read,
    titles,
)


async def _index(db, **names: str) -> None:
    """What the title index knows: the numbers go 100, 101, 102 in the order given."""
    await db.execute(delete(EmbyTmdbIndex))
    for number, (item_id, name) in enumerate(names.items(), start=100):
        media_type = "movie" if item_id.startswith("f") else "tv"
        db.add(EmbyTmdbIndex(emby_item_id=item_id, tmdb_id=number, media_type=media_type, title=name))
    await db.commit()


async def test_an_id_given_to_another_film_leaves_the_first_one_asked_for(db_session):
    server = MediaServer(films=[film(1), film(2)])
    at = await read(db_session, server)

    # Installed again: a first film is read, under the id of another.
    server.titles["films"] = [film(2, Id="f1")]
    at = await read(db_session, server, at)
    assert [(title.name, title.item_id, title.missed_readings) for title in await titles(db_session)] == [
        ("Test Movie 1", None, 0), ("Test Movie 2", "f2", 1), ("Test Movie 2", "f1", 0),
    ]

    await read(db_session, server, at)
    assert [title.missed_readings for title in await titles(db_session)] == [1, 2, 0]


async def test_an_id_given_to_a_title_of_another_kind_leaves_the_first_one_asked_for(db_session):
    """Whatever they share: an episode that has no number is told by its title, as a film is."""
    same = {"Name": "Test Movie 1", "RunTimeTicks": 6007 * SECOND}
    story = {"ParentIndexNumber": None, "IndexNumber": None, "SeriesName": None, **same}
    server = MediaServer(both=[film(1, Id="1"), episode(1, Id="2", **story)])
    server.types["both"] = None
    at = await read(db_session, server)

    server.titles["both"] = [episode(1, Id="1", **story), film(1, Id="2")]
    await read(db_session, server, at)

    held = [(title.item_type, title.item_id) for title in await titles(db_session)]
    assert held == [("Movie", None), ("Episode", None), ("Episode", "1"), ("Movie", "2")]


async def test_two_episodes_of_one_title_and_one_length_are_two(db_session):
    """« Episode 5 » is that of every series, and among thousands some last the same."""
    same = {"Name": "Episode 5", "RunTimeTicks": 1400 * SECOND}
    server = MediaServer(series=[episode(5, Id="1", **same), episode(6, Id="2")])
    at = await read(db_session, server)

    server.titles["series"] = [
        episode(5, season=2, Id="1", **same), episode(5, series="s2", Id="2", Name="Story 1 6", RunTimeTicks=9 * SECOND),
    ]
    await read(db_session, server, at)

    asked = {(title.series_key, title.season_number, title.episode_number, title.item_id) for title in await titles(db_session)}
    assert asked == {("testseriess1", 1, 5, None), ("testseriess1", 1, 6, None), ("testseriess1", 2, 5, "1"), ("testseriess2", 1, 5, "2")}


@pytest.mark.parametrize(("change", "now"), [
    # The series renamed: its episodes last what they did.
    ({"SeriesName": "A New Name"}, ("anewname", "Story 1 1", 1357 * SECOND)),
    # A better copy, under a better title, at the same place.
    ({"Name": "The Real Title", "RunTimeTicks": 9 * SECOND}, ("testseriess1", "The Real Title", 9 * SECOND)),
])
async def test_an_episode_renamed_or_replaced_in_place_is_still_the_same(db_session, change, now):
    server = MediaServer(series=[episode(1)])
    at = await read(db_session, server)
    row_id = (await titles(db_session))[0].id

    server.titles["series"] = [episode(1, **change)]
    await read(db_session, server, at)

    [title] = await titles(db_session)
    assert (title.id, title.item_id) == (row_id, "s1-1-1")
    assert (title.series_key, title.name, title.runtime_ticks) == now


async def test_an_episode_without_a_number_is_told_by_its_title(db_session):
    server = MediaServer(series=[episode(1, IndexNumber=None, Name="Making of")])
    at = await read(db_session, server)

    server.titles["series"] = [episode(1, IndexNumber=None, Name="Bloopers")]
    await read(db_session, server, at)

    assert [(title.name, title.item_id) for title in await titles(db_session)] == [("Bloopers", "s1-1-1"), ("Making of", None)]


@pytest.mark.parametrize("known", [True, False], ids=["library known", "first reading"])
async def test_the_name_of_a_file_not_read_yet_is_no_title(db_session, known):
    server = MediaServer(films=[film(2)])
    at = await read(db_session, server) if known else START

    server.titles["films"].append(film(1, Name="test.movie.1.1080p", RunTimeTicks=None))
    at = await read(db_session, server, at)
    server.titles["films"][1] = film(1)
    await read(db_session, server, at)

    assert [title.name for title in await titles(db_session)] == ["Test Movie 1", "Test Movie 2"]


async def test_a_title_that_never_has_a_length_is_asked_for_once_its_id_is_given_away(db_session):
    """A link to a video: the media server cannot tell how long it lasts."""
    link = {"RunTimeTicks": 0}
    server = MediaServer(films=[film(1, **link), film(2, **link)])
    await read(db_session, server)
    assert {title.runtime_ticks for title in await titles(db_session)} == {None}

    server.titles["films"] = [film(2, Id="f1", **link)]  # Installed again.
    await read(db_session, server, START + timedelta(days=1))

    assert [(title.name, title.item_id) for title in await titles(db_session)] == [
        ("Test Movie 1", None), ("Test Movie 2", "f2"), ("Test Movie 2", "f1"),
    ]


async def test_a_title_comes_when_it_is_first_seen_and_not_before(db_session):
    server = MediaServer(series=[episode(1)], films=[film(1)])
    await read(db_session, server)

    server.titles["series"].append(episode(2))
    server.titles["films"].append(film(2))
    await read(db_session, server, START + timedelta(days=3))
    await read(db_session, server, START + timedelta(days=4))

    came = {title.name: to_utc(title.arrived_at) for title in await titles(db_session)}
    third = START + timedelta(days=3)
    assert came == {"Story 1 1": START, "Story 1 2": third, "Test Movie 1": START, "Test Movie 2": third}


@pytest.mark.parametrize("said", [None, "2015-01-01T00:00:00.0000000Z", "2031-01-01T00:00:00.0000000Z"])
async def test_no_title_came_when_the_media_server_says(db_session, said):
    """That can be the day of the file. Copied with its dates, half a season there the day of the
    first reading would pass for one that always was."""
    server = MediaServer(series=[episode(1, DateCreated=said)], films=[film(1, DateCreated=said)])
    at = await read(db_session, server)
    server.titles["series"].append(episode(2, DateCreated=said))
    await read(db_session, server, at)

    assert [to_utc(title.arrived_at) for title in await titles(db_session)] == [START, at, START]


async def test_what_a_first_reading_cut_short_left_out_came_with_the_next(db_session, monkeypatch):
    monkeypatch.setattr(_listing, "_PAGE_SIZE", 2)
    server = MediaServer(series=[episode(1), episode(2), episode(3)])
    server.refuses = lambda params: params.get("StartIndex") == 2
    at = await read(db_session, server)
    assert len(await titles(db_session)) == 2

    server.refuses = lambda params: False
    await read(db_session, server, at)

    assert [to_utc(title.arrived_at) for title in await titles(db_session)] == [START, START, at]


async def test_a_file_replaced_and_a_library_made_again_bring_nothing_new(db_session):
    server = MediaServer(series=[episode(1), episode(2)])
    at = await read(db_session, server)
    server.titles["series"].append(episode(3))
    came = at
    at = await read(db_session, server, at)

    server.titles["series"] = [episode(1, Id="better"), episode(2), episode(3, Id="better too")]
    at = await read(db_session, server, at)
    # One that the media server reads little by little.
    again = [episode(number, series="s9", SeriesName="Test Series S1") for number in (3, 1)]
    server.titles["again"], server.types["again"] = again[:1], "tvshows"
    at = await read(db_session, server, at)
    server.titles["again"] = again
    await read(db_session, server, at)

    arrivals = {title.item_id: to_utc(title.arrived_at) for title in await titles(db_session)}
    assert arrivals == {
        "s1-1-1": START, "better": START, "s1-1-2": START, "s9-1-1": START,
        "s1-1-3": came, "better too": came, "s9-1-3": came,
    }


@pytest.mark.parametrize("change", [{"Name": "Film d'essai"}, {"Id": "dealt anew"}])
async def test_a_film_renamed_or_under_another_id_keeps_its_day(db_session, change):
    """The earliest of two that last the same: nothing tells them apart."""
    server = MediaServer(films=[film(1)])
    at = await read(db_session, server)
    server.titles["films"].append(film(2, RunTimeTicks=film(1)["RunTimeTicks"]))
    at = await read(db_session, server, at)

    server.titles["films"] = [film(1, **change), film(3)]
    await read(db_session, server, at)

    came = {title.item_id: to_utc(title.arrived_at) for title in await titles(db_session)}
    assert (came[change.get("Id", "f1")], came["f3"]) == (START, at)


@pytest.mark.parametrize("name", ["Test Movie 1", "test.movie.1.1080p"])
async def test_a_film_listed_before_it_is_opened_gets_its_day_back(db_session, name):
    """The media server was installed again: it lists the files, then opens them hour after hour."""
    server = MediaServer(films=[film(1)])
    at = await read(db_session, server)
    server.titles["films"] = [film(number, Id=f"again-{number}", RunTimeTicks=None) for number in (1, 2)]
    server.titles["films"][0]["Name"] = name
    came = at
    at = await read(db_session, server, at)

    server.titles["films"] = [film(number, Id=f"again-{number}") for number in (1, 2)]
    await read(db_session, server, at)

    arrivals = {title.item_id: to_utc(title.arrived_at) for title in await titles(db_session)}
    assert (arrivals["again-1"], arrivals["again-2"]) == (START, came)


async def test_a_film_already_opened_does_not_take_the_day_of_another(db_session):
    """They last the same, and the first one leaves the hour the other is given its accents."""
    server = MediaServer(films=[film(1)])
    at = await read(db_session, server)
    server.titles["films"].append(film(2, RunTimeTicks=film(1)["RunTimeTicks"]))
    came = at
    at = await read(db_session, server, at)

    server.titles["films"] = [film(2, Name="Tést Movie 2", RunTimeTicks=film(1)["RunTimeTicks"])]
    await read(db_session, server, at)

    [title] = await titles(db_session, item_id="f2")
    assert (title.name, to_utc(title.arrived_at)) == ("Tést Movie 2", came)


@pytest.mark.parametrize(("change", "is_new"), [
    # Two countries, two series of one name: neither the place nor a length that coincides is proof.
    ({"Name": "Another Story"}, True),
    ({"Name": "Episode 1", "RunTimeTicks": 9 * SECOND}, True),
    # The library made again, with a better copy or before its titles are known.
    ({"RunTimeTicks": 9 * SECOND}, False),
    ({"Name": "Episode 1"}, False),
    # A file replaced in its own series, which is given its title at last.
    ({"SeriesId": "s1", "Name": "Another Story", "RunTimeTicks": 9 * SECOND}, False),
])
async def test_an_episode_whose_place_is_taken_is_new_unless_its_series_is_the_same(db_session, change, is_new):
    server = MediaServer(series=[episode(1)])
    at = await read(db_session, server)

    server.titles["series"].append(episode(1, series="s9", SeriesName="Test Series S1", **change))
    await read(db_session, server, at)

    [title] = await titles(db_session, item_id="s9-1-1")
    assert to_utc(title.arrived_at) == (at if is_new else START)


async def test_an_episode_that_is_either_of_two_has_been_here_since_the_first(db_session):
    """The story of one, in the series of the other."""
    server = MediaServer(series=[episode(1)])
    at = await read(db_session, server)
    namesake = {"series": "s9", "SeriesName": "Test Series S1"}
    server.titles["series"].append(episode(1, Name="Another Story", **namesake))
    at = await read(db_session, server, at)

    server.titles["series"].append(episode(1, Id="either", **namesake))
    await read(db_session, server, at)

    came = {title.item_id: to_utc(title.arrived_at) for title in await titles(db_session)}
    assert came == {"s1-1-1": START, "s9-1-1": START + HOUR, "either": START}


async def test_an_episode_read_with_a_clock_years_behind_did_not_come_then(db_session):
    """Nor when the machine takes hours to find what time it is."""
    server = MediaServer(series=[episode(1)])
    await read(db_session, server)

    at = datetime(2000, 1, 1, tzinfo=UTC)
    for number in (2, 3):
        server.titles["series"].append(episode(number))
        at = await read(db_session, server, at)

    assert [to_utc(title.arrived_at) for title in await titles(db_session)] == [START] * 3


async def test_the_number_of_a_title_outlives_the_index_that_gave_it(db_session):
    server = MediaServer(films=[film(1)], series=[episode(1)])
    await _index(db_session, f1="Test-Movie 1", s1="Test Series S1")
    at = await read(db_session, server)
    assert [title.tmdb_id for title in await titles(db_session)] == [101, 100]

    # The disk is gone, and the index forgets both within two hours.
    server.titles = {"films": [], "series": []}
    await _index(db_session)
    at = await read(db_session, server, at)
    assert [title.tmdb_id for title in await titles(db_session)] == [101, 100]

    server.titles = {"films": [film(1)], "series": [episode(1)]}
    at = await read(db_session, server, at)
    assert [title.tmdb_id for title in await titles(db_session)] == [101, 100]

    await _index(db_session, s1="Test Series S1", f1="Test Movie 1")  # Identified again, the other way round.
    await read(db_session, server, at)
    assert [title.tmdb_id for title in await titles(db_session)] == [100, 101]


async def test_a_series_renamed_keeps_its_number_until_the_index_follows(db_session):
    """Without it, whoever has seen the series in two libraries would have seen two."""
    server = MediaServer(series=[episode(1)], shows=[episode(1, Id="copy", series="s2", SeriesName="Test Series S1")])
    await _index(db_session, s1="Test Series S1")
    at = await read(db_session, server)

    server.titles["series"] = [episode(1, SeriesName="A New Name")]
    at = await read(db_session, server, at)
    assert [(title.series_key, title.tmdb_id) for title in await titles(db_session, series_id="s1")] == [("anewname", 100)]

    await _index(db_session, s2="Test Series S1", s1="A New Name")  # Identified as another one.
    await read(db_session, server, at)
    assert [(title.series_key, title.tmdb_id) for title in await titles(db_session, series_id="s1")] == [("anewname", 101)]


async def test_the_index_is_not_believed_under_another_name(db_session):
    """An id given to a film nothing identifies: the index goes on naming the one before."""
    await _index(db_session, f1="Test Movie 1", s1="Another Series")
    server = MediaServer(films=[film(2, Id="f1")], series=[episode(1)])

    await read(db_session, server, START + HOUR)

    assert {title.tmdb_id for title in await titles(db_session)} == {None}
