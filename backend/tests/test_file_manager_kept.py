"""A title that has its folder where the files are: put away there for good, or only on its way to another place."""
from pathlib import Path

import pytest

from services.emby import library
from services.emby.library import LibraryFolder, get_library_folders
from services.file_manager._libraries import kinds_of
from tests.test_file_manager_home import FILM, SHOW, _fill, _homes, media  # noqa: F401

pytestmark = pytest.mark.asyncio
UNSAID = {"new_series": None, "new_films": None}


def _shows(place: str, count: int) -> list[str]:
    return [f"{place}/Kept {n} (20{n + 10})/Season 1/a.S01E01.mkv" for n in range(count)]


def _films(place: str, count: int) -> list[str]:
    return [f"{place}/Movie {n} (19{n + 50})/Movie {n} (19{n + 50}).mkv" for n in range(count)]


@pytest.fixture
def more(media, monkeypatch) -> Path:  # noqa: F811
    """A second place of shows, or of both kinds, beside the large ones."""
    from services import media_manager
    places = ("downloads", "series", "films", "kids")
    (media / "kids").mkdir()
    monkeypatch.setattr(
        media_manager.categories, "_categories_cache", [{"key": one, "label": one, "path": str(media / one)} for one in places],
    )
    _fill(media, *_shows("series", 13), *_films("films", 13))
    return media


@pytest.mark.parametrize(("there", "title", "home"), [
    (["kids/Test Show (2005)/Season 2/a.mkv", *_shows("kids", 2)], SHOW, "kids/Test Show (2005)/Season 2"),
    (["kids/Test Movie (2019)/a.mkv", *_films("kids", 2)], FILM, "kids/Test Movie (2019)"),
    (["kids/Test Movie (2019)/a.mkv", "kids/Loose (2001).mkv"], FILM, "kids/Test Movie (2019)"),
    # Both kinds together.
    (["kids/Test Show (2005)/Season 2/a.mkv", *_shows("kids", 2), *_films("kids", 8)], SHOW, "kids/Test Show (2005)/Season 2"),
    (["kids/Test Movie (2019)/a.mkv", *_shows("kids", 8), *_films("kids", 2)], FILM, "kids/Test Movie (2019)"),
])
async def test_a_title_stays_in_a_small_place_beside_a_large_one(authed_client, more, there, title, home):
    _fill(more, *there)
    assert await _homes(authed_client, more, title, here="kids", **UNSAID) == [(home, True, True)]


@pytest.mark.parametrize("beside", [
    # Releases say more than a title, with dots, with spaces, or with words nobody knows.
    ["A.Whole.Show.COMPLETE-TEAM/Season 1/a.mkv", "Another Movie 2001 1080p WEB-DL/b.mkv"], ["Another.Show.S01E01.mkv"], [],
])
async def test_a_title_leaves_a_place_files_only_go_through(authed_client, more, beside):
    _fill(more, "downloads/Test Show/Season 2/a.mkv", *(f"downloads/{one}" for one in beside))
    assert await _homes(authed_client, more, SHOW, **UNSAID) == [("series/Test Show (2005)/Season 2", False, False)]


async def test_a_title_kept_elsewhere_leaves_downloads_that_look_tidy(authed_client, more):
    _fill(more, "downloads/Test Show/a.S02E01.mkv", "downloads/Another Show/Season 1/b.mkv", "series/Test Show (2005)/Season 1/a.mkv")
    assert await _homes(authed_client, more, SHOW, **UNSAID) == [("series/Test Show (2005)/Season 2", False, True)]


@pytest.mark.parametrize("beside", ["Test Show (2005)-trailer.mp4", "Test Show-trailer.mp4", "trailer.mkv"])
async def test_a_trailer_beside_the_seasons_makes_no_film_of_a_show(authed_client, media, beside):  # noqa: F811
    _fill(media, "series/Test Show/Season 1/a.mkv", f"series/Test Show/{beside}")
    assert await _homes(authed_client, media, SHOW) == [("series/Test Show/Season 2", False, True)]


@pytest.mark.parametrize("episode", ["Test.Show.2005.01.05.mkv", "[Team] Test Show [01][1080p].mkv", "Test Show - 01.mkv"])
async def test_episodes_straight_in_the_folder_of_a_show(authed_client, media, episode):  # noqa: F811
    _fill(media, f"series/Test Show/{episode}", "series/Another/Season 1/a.mkv")
    assert await _homes(authed_client, media, SHOW) == [("series/Test Show/Season 2", False, True)]


@pytest.mark.parametrize(("here", "home"), [
    # Alone in a place the media server reads, it is at home; in one it does not, it is not.
    ("kids", ("kids/Test Show (2005)/Season 2", True, True)),
    ("downloads", ("series/Test Show (2005)/Season 2", False, False)),
])
async def test_the_media_server_tells_where_titles_are_kept(authed_client, more, monkeypatch, here, home):
    async def folders(_):
        return [LibraryFolder(f"/srv/Media/{name}", kind) for name, kind in (("Series", True), ("Films", False), ("Kids", None))]

    monkeypatch.setattr("api.media._homes.get_library_folders", folders)
    # By their folders alone, this one would be taken for the other.
    beside = _shows("downloads", 5) if here == "downloads" else []
    _fill(more, f"{here}/Test Show (2005)/Season 2/a.mkv", *beside)
    assert await _homes(authed_client, more, SHOW, here=here, **UNSAID) == [home]


async def test_a_new_title_goes_where_the_media_server_reads_those_of_its_kind(authed_client, media, monkeypatch):  # noqa: F811
    async def folders(_):
        return [LibraryFolder("D:\\\\Video\\\\Series", True), LibraryFolder("D:\\\\Video\\\\Films", False)]

    monkeypatch.setattr("api.media._homes.get_library_folders", folders)
    _fill(media, *_shows("downloads", 5), "series/readme.txt")
    assert await _homes(authed_client, media, SHOW, FILM, **UNSAID) == [
        ("series/Test Show (2005)/Saison 02", False, False), ("films/Test Movie (2019)", False, False),
    ]


PLACES = {"downloads": Path("/media/Downloads"), "series": Path("/media/Séries"), "films": Path("/media/Films")}


@pytest.mark.parametrize(("libraries", "kinds"), [
    ([("/media/Séries", True), ("/media/Films", False)], {"series": {True}, "films": {False}, "downloads": set()}),
    # Under another root, with other capitals, or on Windows.
    ([("/srv/video/séries", True), ("\\\\nas\\video\\FILMS", None)], {"series": {True}, "films": {True, False}, "downloads": set()}),
    # A library kept in a folder of a place.
    ([("/mnt/films/4K", False)], {"series": set(), "films": {False}, "downloads": set()}),
    # One of them is like no place: it may be any of those left.
    ([("/media/Séries", True), ("/media/Anime", True)], None),
    ([], None),
])
async def test_the_places_the_media_server_reads(libraries, kinds):
    told = kinds_of(PLACES, [LibraryFolder(path, is_series) for path, is_series in libraries])
    assert (told and {key: set(one) for key, one in told.items()}) == kinds


async def test_one_place_that_holds_all_the_libraries():
    libraries = [LibraryFolder("/srv/media/Films", False), LibraryFolder("/srv/media/Shows", True)]
    assert kinds_of({"all": Path("/media")}, libraries) == {"all": {True, False}}


class _Server:
    """A media server that gives its libraries, or does not answer."""

    def __init__(self, answer):
        self.answer, self.asked = answer, 0

    async def get(self, url, **_):
        self.asked += 1
        if isinstance(self.answer, Exception):
            raise self.answer
        return self

    def raise_for_status(self):
        return None

    def json(self):
        return self.answer


@pytest.mark.parametrize(("answer", "folders"), [
    (
        [
            {"CollectionType": "tvshows", "Locations": ["/a", "/b"]}, {"CollectionType": "movies", "Locations": ["/c"]},
            {"Locations": ["/d"]}, {"CollectionType": "music", "Locations": ["/e"]}, {"CollectionType": "movies"},
        ],
        [("/a", True), ("/b", True), ("/c", False), ("/d", None)],
    ),
    (OSError("away"), []), ({"unexpected": 1}, []),
])
async def test_the_folders_of_the_libraries_are_asked_for_once(db_session, monkeypatch, answer, folders):
    server = _Server(answer)

    async def config(_):
        return "http://media.test", "key"

    monkeypatch.setattr(library, "_get_emby_config", config)
    monkeypatch.setattr(library, "get_internal_client", lambda: server)
    library._FOLDERS.clear()
    try:
        assert [await get_library_folders(db_session) for _ in range(2)] == [folders, folders]
        assert server.asked == 1
    finally:
        library._FOLDERS.clear()
