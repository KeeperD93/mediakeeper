"""The trophy for a title in every library, given for good: a library the media server has not read yet,
stops answering for or finds empty one evening is one of them all the same."""
import pytest
from sqlalchemy import insert

from constants.libraries import SETTLED_READINGS
from models.playback_stats import LibraryCache, PlaybackSession
from services.portal.trophy_rules import RULES, load_player
from services.stats_aggregator.libraries import get_libraries_stats
from services.stats_aggregator.totals import get_global_totals
from tests._library_inventory_helpers import (
    HOUR,
    START,
    MediaServer,
    answering,
    dealt_anew,
    episode,
    film,
    library,
    pages,
    read,
)
from tests._portal_profile_helpers import make_portal_user

EXPLORER = "library_explorer"


@pytest.fixture
async def alice(db_session) -> int:
    """She has watched one film and nothing else."""
    user, _ = await make_portal_user(db_session, username="alice")
    await _watches(db_session, "f1", "films")
    return user.id


async def _watches(db, item_id: str, library_id: str | None, library_name: str = "films") -> None:
    db.add(PlaybackSession(
        session_key=item_id, user_id="emby-alice", user_name="alice", item_id=item_id, item_name="Test title", item_type="Movie",
        library_id=library_id, library_name=library_name, started_at=START - 2 * HOUR, last_seen_at=START, ended_at=START, completed_at=START,
    ))
    await db.commit()


async def _has_been_everywhere(db, user_id: int) -> bool:
    player = await load_player(db, user_id, [EXPLORER])
    await db.commit()
    return bool(RULES[EXPLORER].read(player).value)


def _three_libraries() -> MediaServer:
    return MediaServer(films=[film(1), film(2)], series=[episode(1)], shows=[episode(1, series="s2")])


@pytest.mark.parametrize("server_is_new", [False, True], ids=["first installation", "every library made again"])
async def test_a_library_not_read_yet_is_asked_for(db_session, alice, server_is_new):
    """The pass reads them one by one, and the trophies can be checked at any moment."""
    server, at = _three_libraries(), START
    if server_is_new:
        at = await read(db_session, server)
        server.names = {f"{name} again": name for name in server.titles}
        server.titles = {f"{name} again": items for name, items in server.titles.items()}
    given, ask = [], server.get

    async def watched(url, **more):
        given.append(await _has_been_everywhere(db_session, alice))
        return await ask(url, **more)
    server.get = watched
    await read(db_session, server, at)

    assert given == [False] * 19  # The libraries, then five counts and a page for each.


@pytest.mark.parametrize("never_comes", ["everything", "the titles"])
async def test_a_library_the_media_server_stops_answering_for_is_asked_for(db_session, alice, never_comes):
    server = _three_libraries()
    if never_comes == "the titles":  # Its disks are not up: it counts nothing yet.
        server.titles |= {"series": [], "shows": []}
    server.refuses = lambda params: params["ParentId"] != "films" and (never_comes == "everything" or params["Limit"] > 0)

    await read(db_session, server, times=3)

    assert not await _has_been_everywhere(db_session, alice)


async def test_a_library_a_disk_left_empty_is_asked_for_seven_days(db_session, alice):
    server = MediaServer(films=[film(1)], series=[episode(1)])
    at = await read(db_session, server, times=2)

    server.titles["series"] = []
    at = await read(db_session, server, at, times=SETTLED_READINGS - 1)
    assert not await _has_been_everywhere(db_session, alice)

    await read(db_session, server, at)
    assert await _has_been_everywhere(db_session, alice)


async def test_a_library_that_holds_nothing_is_asked_for_seven_days(db_session, alice):
    """The media server says so of any library until it has read it, or while its disk is not up."""
    server = MediaServer(films=[film(1)], series=[], shows=[episode(1, LocationType="Virtual")])
    at = await read(db_session, server, times=SETTLED_READINGS - 1)
    assert not await _has_been_everywhere(db_session, alice)

    await read(db_session, server, at)
    assert await _has_been_everywhere(db_session, alice)


@pytest.mark.parametrize("answer", ["nothing", "that it is empty"])
async def test_a_library_known_before_its_titles_were_listed_is_asked_for(db_session, alice, answer):
    """The day of the update, whatever its disk is up to."""
    await db_session.execute(insert(LibraryCache.__table__).values(
        lib_id="series", name="series", collection_type="tvshows", count_episodes=8, complete_readings=None, updated_at=START - HOUR,
    ))
    await db_session.commit()
    server = MediaServer(films=[film(1)], series=[])
    server.refuses = lambda params: answer == "nothing" and params["ParentId"] == "series"

    await read(db_session, server, times=3)

    assert not await _has_been_everywhere(db_session, alice)


@pytest.mark.parametrize("clock_was_ahead", [False, True])
async def test_a_library_long_empty_is_asked_for_once_its_figures_come_without_its_titles(db_session, alice, clock_was_ahead):
    server = MediaServer(films=[film(1)], series=[])
    at = await read(db_session, server, times=SETTLED_READINGS)
    assert await _has_been_everywhere(db_session, alice)

    server.titles["series"] = [episode(1)]
    server.refuses = lambda params: params["ParentId"] == "series" and pages(params)
    await read(db_session, server, START if clock_was_ahead else at)

    assert not await _has_been_everywhere(db_session, alice)


@pytest.mark.parametrize("id_kept", [True, False])
async def test_a_film_seen_before_the_media_server_was_installed_again_is_no_episode(db_session, id_kept):
    """The library of series has the id that of films had. She has seen no episode, there or here."""
    user, _ = await make_portal_user(db_session, username="alice")
    server = MediaServer(films=[film(1)], series=[episode(1)])
    at = await read(db_session, server)
    await _watches(db_session, "f1", "films" if id_kept else None, "films")

    server.titles = {"films": dealt_anew(episode(1)), "series": dealt_anew(film(1))}
    server.types, server.names = {"films": "tvshows", "series": "movies"}, {"films": "Shows", "series": "Cinema"}
    await read(db_session, server, at, times=2)
    await _watches(db_session, "new-f1", "series", "Cinema")

    assert not await _has_been_everywhere(db_session, user.id)


async def test_a_library_that_is_no_more_is_not_asked_for(db_session, alice):
    server = MediaServer(films=[film(1)], old=[episode(1)])
    at = await read(db_session, server)
    assert not await _has_been_everywhere(db_session, alice)

    del server.titles["old"]
    await read(db_session, server, at)
    assert await _has_been_everywhere(db_session, alice)


async def test_a_library_taken_off_the_page_is_only_hidden_until_it_is_read_again(db_session, authed_client, alice):
    server = MediaServer(films=[film(1)], series=[episode(1)])
    at = await read(db_session, server)

    async def shown() -> tuple[set[str], int]:
        with answering(server):
            names = {one["name"] for one in await get_libraries_stats(db_session)}
        return names, (await get_global_totals(db_session))["total_storage_bytes"]
    assert await shown() == ({"films", "series"}, 20)

    res = await authed_client.delete("/api/stats/libraries/series")
    assert res.json() == {"deleted": True, "lib_id": "series"}
    assert await shown() == ({"films"}, 10)
    assert not await _has_been_everywhere(db_session, alice)

    await read(db_session, server, at)
    assert await shown() == ({"films", "series"}, 20)
    # It is no newcomer: its titles go on being read.
    assert (await library(db_session, "series")).complete_readings == 2
    assert (await authed_client.delete("/api/stats/libraries/unknown")).json()["deleted"] is False


async def test_a_library_of_another_kind_never_stands_for_the_one_of_its_name(db_session, alice):
    """Home videos in a library called « series » too: nothing of the series was seen."""
    server = MediaServer(films=[film(1)], series=[episode(1)], clips=[film(5)])
    server.types, server.names = {"clips": "homevideos"}, {"clips": "series"}
    await read(db_session, server)
    await _watches(db_session, "f5", "clips", "series")
    assert not await _has_been_everywhere(db_session, alice)

    # A play from before its library was kept, or of a library that is no more, only has the name.
    await _watches(db_session, "old", None, "series")
    assert await _has_been_everywhere(db_session, alice)
