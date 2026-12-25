"""The Library tab of the subtitles: which titles lack a language, as the media server tells it."""
import pytest
from sqlalchemy import update

from models.settings import Setting
from services.subtitle_profiles import create_profile, set_default_profile
from tests._answering_services import (  # noqa: F401 -- fixture
    SILENT,
    each_failure,
    services,
    shelf,
)

FOLDERS, ITEMS = "/Library/VirtualFolders", "/Items"


def _film(number: int, *languages: str, **more) -> dict:
    return {
        "Id": f"f{number}", "Type": "Movie", "Name": f"Test Movie {number:03}", "ProductionYear": 2026, "ParentId": "films",
        "ProviderIds": {"Tmdb": str(number), "Imdb": f"tt{number}"},
        "MediaSources": [{
            "Path": f"/media/Test Movie {number:03}.mkv", "Size": 1000,
            "MediaStreams": [
                {"Type": "Audio", "Codec": "aac", "Language": "jpn"},
                *({"Type": "Subtitle", "Codec": "subrip", "Language": language} for language in languages),
            ],
        }], **more,
    }


def _episode(number: int, *languages: str, series: str = "s1") -> dict:
    return _film(number, *languages) | {
        "Id": f"{series}-{number}", "Type": "Episode", "SeriesId": series, "SeriesName": f"Test Show {series}", "ParentId": "shows",
        "ParentIndexNumber": 1, "IndexNumber": number,
    }


async def _page(client, **asked) -> dict:
    answer = await client.get("/api/subtitles/library", params=asked)
    assert answer.status_code == 200
    return answer.json()


def _numbers(page: dict) -> list[str]:
    return [item["item_id"] for item in page["items"]]


async def test_the_libraries_to_choose_from(services, authed_client):
    services.gives[FOLDERS] = [{"ItemId": "films", "Name": "Films"}, {"ItemId": "x"}, {"ItemId": "shows", "Name": "Shows"}]
    answer = await authed_client.get("/api/subtitles/libraries")
    assert answer.json() == [{"id": "films", "name": "Films"}, {"id": "shows", "name": "Shows"}]


@each_failure
@pytest.mark.parametrize("status", ["", "missing"])
async def test_no_title_is_made_up_when_the_media_server_fails(services, authed_client, failure, status):
    services.gives |= {FOLDERS: failure, ITEMS: failure}
    assert (await authed_client.get("/api/subtitles/libraries")).json() == []
    assert (await _page(authed_client, status=status))["items"] == []


async def test_without_a_media_server_nobody_is_asked(services, authed_client, db_session):
    await db_session.execute(update(Setting).where(Setting.key == "emby.enabled").values(value="false"))
    await db_session.commit()
    assert (await authed_client.get("/api/subtitles/libraries")).json() == []
    assert (await _page(authed_client)) == {"items": [], "total": 0}
    assert services.asked == []


async def test_each_title_says_which_languages_it_has(services, authed_client):
    """Whatever the code the file names a language by. One the profile does not ask for is counted only."""
    services.gives[ITEMS] = shelf([_film(1, "fra", "en", "spa"), _film(2, "fr", ""), _film(3, MediaSources=[])])
    page = await _page(authed_client, languages="fre,eng")

    assert [(item["subtitle_status"], item["existing_count"]) for item in page["items"]] == [
        ({"fre": True, "eng": True}, 3), ({"fre": True, "eng": False}, 1), ({"fre": False, "eng": False}, 0),
    ]
    assert page["total"] == 3
    first, last = page["items"][0], page["items"][2]
    assert (first["name"], first["file_path"], first["file_size"], first["tmdb_id"], first["imdb_id"]) == (
        "Test Movie 001", "/media/Test Movie 001.mkv", 1000, "1", "tt1",
    )
    assert (last["file_path"], last["file_size"]) == ("", 0)


async def test_a_page_says_how_many_titles_there_are(services, authed_client):
    services.gives[ITEMS] = shelf([_film(number) for number in range(5)])
    page = await _page(authed_client, start=2, limit=2)
    assert (_numbers(page), page["total"]) == (["f2", "f3"], 5)


@pytest.mark.parametrize(("profile", "asked_for"), [(["spa", "fr"], {"spa", "fre"}), (None, {"fre", "eng"})])
async def test_the_languages_are_those_of_the_default_profile(services, authed_client, db_session, profile, asked_for):
    if profile:
        created = await create_profile(db_session, {"name": "Test profile", "languages": profile})
        await set_default_profile(db_session, created["id"])
    services.gives[ITEMS] = shelf([_film(1)])
    [item] = (await _page(authed_client))["items"]
    assert item["subtitle_status"].keys() == asked_for


async def test_an_episode_bears_the_poster_and_the_imdb_number_of_its_series(services, authed_client):
    """OpenSubtitles knows a series by its own number, asked for once a series. One that does not come leaves
    the episode without."""
    services.gives |= {
        ITEMS: shelf([_episode(1), _episode(2), _episode(3, series="s2"), _episode(4, series="s3"), _episode(5, series="s3")]),
        "/Items/s1": {"ProviderIds": {"Imdb": "tt100"}}, "/Items/s2": 503, "/Items/s3": SILENT,
    }
    page = await _page(authed_client, type="Episode")

    assert [(item["poster_id"], item["series_imdb_id"], item["imdb_id"]) for item in page["items"]] == [
        ("s1", "tt100", "tt1"), ("s1", "tt100", "tt2"), ("s2", "", "tt3"), ("s3", "", "tt4"), ("s3", "", "tt5"),
    ]
    assert [services.times_asked(f"/Items/{series}") for series in ("s1", "s2", "s3")] == [1, 1, 1]


@pytest.mark.parametrize("status", ["", "missing"])
async def test_a_search_in_one_library(services, authed_client, status):
    services.gives[ITEMS] = shelf([_film(1), _film(12), _film(13, ParentId="other"), _episode(14)])
    page = await _page(authed_client, search="movie 01", library="films", type="Movie", status=status)
    assert (_numbers(page), page["total"]) == (["f12"], 1)


async def test_the_titles_that_lack_a_language_come_page_after_page(services, authed_client):
    """One in three does, and the media server gives 200 at a time: none is skipped, none comes twice."""
    films = [_film(number, "fre", *(["eng"] if number % 3 else [])) for number in range(450)]
    services.gives[ITEMS] = shelf(films)
    lacking = [film["Id"] for number, film in enumerate(films) if number % 3 == 0]

    pages = [await _page(authed_client, languages="fre,eng", status="missing", start=start, limit=60) for start in (0, 60, 120)]
    assert [_numbers(page) for page in pages] == [lacking[:60], lacking[60:120], lacking[120:]]
    assert pages[-1]["total"] == len(lacking)

    complete = await _page(authed_client, languages="fre,eng", status="complete", start=200, limit=200)
    assert _numbers(complete) == [film["Id"] for film in films if film["Id"] not in lacking][200:]
    assert complete["total"] == 300


@pytest.mark.parametrize("then", [503, {"Items": []}], ids=["refuses", "has no more"])
async def test_what_came_before_the_media_server_stopped_is_shown(services, authed_client, then):
    services.gives[ITEMS] = shelf([_film(number) for number in range(450)], after=200, then=then)
    page = await _page(authed_client, status="missing", start=150, limit=200)
    assert _numbers(page) == [f"f{number}" for number in range(150, 200)]
