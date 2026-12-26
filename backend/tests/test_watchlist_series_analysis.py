"""The Missing tab: what each series lacks, told by the media server and by TMDB."""
import asyncio

import pytest

from services.watchlist_scanner import _state, _tmdb, full_scan, incremental_scan
from services.watchlist_scanner._emby import EmbyUnavailable
from tests._answering_services import (  # noqa: F401 -- fixture
    SILENT,
    each_failure,
    services,
    shelf,
)
from tests._trophy_inventory_helpers import held_episode, shelve

PAST, TO_COME = "2001-01-01", "2999-01-01"


@pytest.fixture(autouse=True)
def _nothing_in_memory(monkeypatch):
    monkeypatch.setattr(_tmdb, "_tmdb_series_cache", {})
    monkeypatch.setattr(_tmdb, "_tmdb_season_cache", {})
    _state.set_cache(None)
    _state.finish_scan()
    yield
    _state.set_cache(None)
    _state.finish_scan()


def _series(number: int, **more) -> dict:
    return {
        "Id": f"s{number}", "Type": "Series", "Name": f"Test Show {number}", "ProviderIds": {"Tmdb": str(number)},
        "PremiereDate": "2001-01-01T00:00:00.0000000Z", "ParentId": "shows", **more,
    }


def _held(season: int | None, number: int | None, *languages: str, **more) -> dict:
    return {
        "ParentIndexNumber": season, "IndexNumber": number, "LocationType": "FileSystem",
        "MediaStreams": [{"Type": "Audio", "Language": language} for language in languages], **more,
    }


def _knows(services, number: int, seasons: dict[int, list[str]], **more) -> None:
    """TMDB knows this series: by season, the date of each episode."""
    services.gives[f"/3/tv/{number}"] = {
        "name": f"Test Show {number}", "poster_path": "/a.jpg", "overview": "Once", "status": "Returning Series",
        "number_of_seasons": len(seasons), "number_of_episodes": sum(map(len, seasons.values())), "first_air_date": PAST,
        "seasons": [{"season_number": season, "name": f"Season {season}"} for season in seasons], **more,
    }
    for season, dates in seasons.items():
        services.gives[f"/3/tv/{number}/season/{season}"] = {"episodes": [
            {"episode_number": n, "name": f"Story {n}", "air_date": date} for n, date in enumerate(dates, start=1)
        ]}


def _holds(services, **held: list[dict]) -> None:
    """The media server has these series, by id, with their episodes."""
    services.gives["/Items"] = shelf([_series(int(series[1:])) for series in held])
    for series, episodes in held.items():
        services.gives[f"/Shows/{series}/Episodes"] = {"Items": episodes}


async def _shown(client) -> list[dict]:
    answer = await client.get("/api/watchlist/scan")
    assert answer.status_code == 200
    return answer.json()["series"]


async def test_each_episode_is_there_missing_or_to_come(services, authed_client, db_session):
    """The specials aside. The media server also lists episodes it has no file of: they are not there."""
    _holds(services, s7=[
        _held(1, 1, "fre", "eng"), _held(1, 2), _held(2, 1, LocationType="Virtual"), _held(0, 1), _held(None, 3), _held(3, None),
    ])
    _knows(services, 7, {0: [PAST, PAST], 1: [PAST, PAST], 2: [PAST, TO_COME, TO_COME]})
    await full_scan(db_session)

    [show] = await _shown(authed_client)
    assert (show["tmdb_id"], show["series_id"], show["name"], show["year"], show["library_id"]) == (7, "s7", "Test Show 7", "2001", "shows")
    assert (show["poster"], show["emby_poster"]) == ("https://image.tmdb.org/t/p/w300/a.jpg", "/api/emby/image/s7")
    assert (show["status"], show["total_seasons"], show["missing_count"], show["upcoming_count"]) == ("Returning Series", 3, 1, 2)
    first, second = show["seasons"]
    assert [(one["season"], one["name"], one["episode_count_tmdb"], one["episode_count_emby"], one["all_present"]) for one in (first, second)] == [
        (1, "Season 1", 2, 2, True), (2, "Season 2", 3, 0, False),
    ]
    assert [(one["episode"], one["status"], one.get("audio_languages")) for one in first["episodes"]] == [
        (1, "present", ["FR", "EN"]), (2, "present", None),
    ]
    assert [(one["name"], one["status"], one["air_date"]) for one in second["episodes"]] == [
        ("Story 1", "missing", PAST), ("Story 2", "upcoming", TO_COME), ("Story 3", "upcoming", TO_COME),
    ]


@pytest.mark.parametrize(("status", "seasons", "held", "expected"), [
    ("Returning Series", {1: [PAST], 2: [None, "", None]}, [(1, 1)], {2: "uuu"}),
    ("", {1: [PAST, None, TO_COME, None]}, [], {1: "muuu"}),
    ("Ended", {1: [PAST], 2: [None, TO_COME]}, [(1, 1)], {2: "mu"}),
    ("Canceled", {1: [None]}, [], {1: "m"}),
    # A series that goes on: TMDB does not know the day, but it came out.
    ("Returning Series", {1: [None, None], 2: [None, PAST, None]}, [], {1: "mm", 2: "mmu"}),
    ("Returning Series", {1: [None, None, None]}, [(1, 2)], {1: "mpu"}),
], ids=["a season announced", "the end of a season", "a series that ended", "one that was cancelled", "one of long ago", "a later one is there"])
async def test_an_episode_nobody_dated_is_to_come_or_missing(services, authed_client, db_session, status, seasons, held, expected):
    """Both scans say the same: the one that asks TMDB, and the one that only looks at the libraries again."""
    _holds(services, s1=[_held(*place) for place in held])
    _knows(services, 1, seasons, status=status)
    for scan in (full_scan, incremental_scan):
        await scan(db_session)
        [show] = await _shown(authed_client)
        said = {season["season"]: "".join(one["status"][0] for one in season["episodes"]) for season in show["seasons"]}
        assert {number: letters for number, letters in said.items() if number in expected} == expected
        letters = "".join(said.values())
        assert (show["missing_count"], show["upcoming_count"]) == (letters.count("m"), letters.count("u"))


async def test_an_episode_without_a_number_stops_nothing(services, authed_client, db_session):
    _holds(services, s1=[])
    _knows(services, 1, {1: [PAST, None]})
    services.gives["/3/tv/1/season/1"]["episodes"][1]["episode_number"] = None
    await full_scan(db_session)
    [show] = await _shown(authed_client)
    assert (show["missing_count"], show["upcoming_count"]) == (2, 0)


async def test_the_series_that_lack_the_most_come_first(services, authed_client, db_session):
    """A complete one is not there, nor one the media server gives no number of."""
    _holds(services, s1=[_held(1, 1)], s2=[], s3=[_held(1, 1)], s4=[])
    services.gives["/Items"] = shelf([
        *(_series(number) for number in (1, 2, 3)), _series(4, ProviderIds={}), _series(5, ProviderIds={"Tmdb": "tt5"}),
    ])
    _knows(services, 1, {1: [PAST, PAST]})
    _knows(services, 2, {1: [PAST, PAST, PAST]})
    _knows(services, 3, {1: [PAST]})
    done = []
    scan = await full_scan(db_session, progress_cb=lambda *step: done.append(step))
    assert [(show["tmdb_id"], show["missing_count"]) for show in await _shown(authed_client)] == [(2, 3), (1, 1)]
    assert (scan["total_missing"], scan["total_upcoming"]) == (4, 0)
    # The bar of the page.
    assert [(count, total) for count, total, _ in done] == [(count, 5) for count in range(1, 6)]
    assert {name for *_, name in done} == {f"Test Show {number}" for number in range(1, 6)}


async def test_what_tmdb_does_not_give_of_a_series(services, authed_client, db_session):
    """Its name in the libraries is shown, without a picture. A season it knows nothing of is left out."""
    _holds(services, s1=[])
    _knows(services, 1, {1: [PAST], 2: [PAST]}, name="", poster_path=None, overview=None)
    services.gives["/3/tv/1/season/2"] = 404
    await full_scan(db_session)
    [show] = await _shown(authed_client)
    assert (show["name"], show["poster"], show["overview"], [one["season"] for one in show["seasons"]]) == ("Test Show 1", "", "", [1])


@each_failure
@pytest.mark.parametrize("address", ["/3/tv/1", "/3/tv/1/season/2"])
async def test_a_series_tmdb_does_not_answer_for_costs_the_others_nothing(services, authed_client, db_session, failure, address):
    """Nor is it shown by half, with the seasons that came."""
    _holds(services, s1=[], s2=[])
    _knows(services, 1, {1: [PAST], 2: [PAST]})
    _knows(services, 2, {1: [PAST]})
    services.gives[address] = failure
    await full_scan(db_session)
    assert [show["tmdb_id"] for show in await _shown(authed_client)] == [2]


@each_failure
async def test_a_series_tmdb_no_longer_answers_for_is_shown_as_it_was(services, authed_client, db_session, monkeypatch, failure):
    """Not as complete, as long as the libraries hold it."""
    await shelve(db_session, held_episode(1, series="Test Show 1", tmdb_id=1))
    _holds(services, s1=[])
    _knows(services, 1, {1: [PAST, TO_COME]})
    await full_scan(db_session)
    monkeypatch.setattr(_tmdb, "_tmdb_series_cache", {})
    services.gives["/3/tv/1"] = failure
    await full_scan(db_session)
    assert [(show["tmdb_id"], show["missing_count"], show["upcoming_count"]) for show in await _shown(authed_client)] == [(1, 1, 1)]


async def test_a_media_server_that_stops_ends_the_scan(services, db_session):
    """Nobody goes on asking behind."""
    held = {f"s{number}": [] for number in range(1, 30)}
    _holds(services, **held)
    for number in range(1, 30):
        _knows(services, number, {1: [PAST]})
    services.gives["/Shows/s2/Episodes"] = SILENT
    with pytest.raises(EmbyUnavailable):
        await full_scan(db_session)
    asked = len(services.asked)
    await asyncio.sleep(0.05)
    assert len(services.asked) == asked < 3 * len(held)


async def test_no_series_at_all(services, authed_client, db_session):
    services.gives["/Items"] = shelf([])
    scan = await full_scan(db_session)
    assert (scan["series"], scan["total_missing"], scan["total_upcoming"]) == ([], 0, 0)
    assert await _shown(authed_client) == []
