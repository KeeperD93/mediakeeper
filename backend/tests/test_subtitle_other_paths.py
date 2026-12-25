"""Subtitles where the media server names the folders otherwise than this container does."""
import json
import os
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from api.subtitles._schemas import BatchDownloadItem
from services import media_manager, subtitle_auto, subtitle_batch
from services.opensubtitles import browse_library
from services.opensubtitles import search as os_search
from services.settings import set_setting
from services.subtitle_history import get_history
from tests._library_inventory_helpers import MediaServer, film
from tests._subtitle_arrivals_bench import Automatic
from tests._subtitle_fakes import _FakeResponse

FOUND = {"results": [{"file_id": 7, "quality_score": 4.0, "language": "fr"}]}
NAMED = {
    "the same way": None,
    "otherwise": "/data/library/films/Test Movie (2020)/Test Movie.mkv",
    "from Windows": "D:\\library\\films\\Test Movie (2020)\\Test Movie.mkv",
    "from a share": "\\\\server\\films\\Test Movie (2020)\\Test Movie.mkv",
}
NOWHERE = "/data/library/films/Another Movie (2021)/Another Movie.mkv"
SIZE = 200_000


@pytest.fixture
def movie(monkeypatch, tmp_path) -> Path:
    media = tmp_path / "media"
    path = media / "films" / "Test Movie (2020)" / "Test Movie.mkv"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"0" * SIZE)
    monkeypatch.setenv("MEDIAKEEPER_PATH_ROOTS", str(media))
    monkeypatch.setenv("BACKUP_PATH", str(tmp_path / "backups"))
    return path


@pytest.fixture
def opensubtitles(monkeypatch):
    """What OpenSubtitles is asked: ``search`` its searches, ``requests`` the downloads taken from the quota."""
    class Site:
        search = AsyncMock(return_value=FOUND)
        requests = AsyncMock(return_value=_FakeResponse(200, {"link": "https://os.test/dl", "remaining": 10}))

        def stream(self, *_args, **_kwargs):
            class Answer:
                status_code = 200

                async def __aenter__(self):
                    return self

                async def __aexit__(self, *_exc):
                    return False

                async def aiter_bytes(self):
                    yield b"1\n00:00:01,000 --> 00:00:02,000\nHello\n"
            return Answer()

        async def post(self, url, **kwargs):
            return await self.requests(url, **kwargs)

    site = Site()
    monkeypatch.setattr(os_search, "get_external_client", lambda: site)
    monkeypatch.setattr(os_search.auth, "_get_headers", AsyncMock(return_value={"Api-Key": "k"}))
    monkeypatch.setattr(subtitle_auto, "search_subtitles", site.search)
    monkeypatch.setattr(subtitle_batch, "search_subtitles", site.search)
    monkeypatch.setattr("asyncio.sleep", AsyncMock())
    return site


async def _by_itself(db, monkeypatch, path: str, size: int | None = SIZE) -> None:
    server = MediaServer(films=[film(1)])
    automatic = Automatic(db, monkeypatch, server, played=False)
    await automatic.settled()
    server.titles["films"].append(film(2))
    automatic.paths["Test Movie 2"], automatic.sizes["Test Movie 2"] = path, size
    await automatic.reads()
    await automatic.passes()


async def _in_a_batch(db, path: str, size: int | None = SIZE) -> dict:
    item = {"file_path": path, "file_size": size, "media_name": "Test Movie", "type": "Movie"}
    return await subtitle_batch.batch_download(db, [item], {"languages": ["fre"], "min_score": 1})


@pytest.mark.parametrize("way", ["by itself", "in a batch"])
@pytest.mark.parametrize("named", NAMED)
async def test_the_subtitle_goes_beside_the_file_wherever_the_media_server_sees_it(
    db_session, monkeypatch, movie, opensubtitles, named, way,
):
    path = NAMED[named] or str(movie)
    if way == "by itself":
        await _by_itself(db_session, monkeypatch, path)
        [kept] = (await get_history(db_session))["items"]
        assert (kept["source"], kept["destination"]) == ("auto", str(movie.with_name("Test Movie.fr.srt").resolve()))
    else:
        result = await _in_a_batch(db_session, path)
        assert (len(result["completed"]), result["failed"]) == (1, [])

    assert movie.with_name("Test Movie.fr.srt").read_text().endswith("Hello\n")
    assert len(list(movie.parent.iterdir())) == 2
    # The file itself was read: the search tells its exact version from the others.
    assert opensubtitles.search.await_args.kwargs["moviehash"]


@pytest.mark.parametrize("way", ["by itself", "in a batch"])
async def test_a_file_not_found_here_costs_nothing_and_is_said(
    db_session, monkeypatch, caplog, movie, opensubtitles, way,
):
    if way == "by itself":
        await _by_itself(db_session, monkeypatch, NOWHERE)
        assert "same path" in caplog.text
    else:
        result = await _in_a_batch(db_session, NOWHERE)
        assert [failure["error"] for failure in result["failed"]] == ["local_file_not_found"]

    opensubtitles.search.assert_not_awaited()
    opensubtitles.requests.assert_not_awaited()
    assert [file.name for file in movie.parents[1].rglob("*") if file.is_file()] == [movie.name]


@pytest.mark.parametrize("way", ["by itself", "in a batch"])
@pytest.mark.parametrize("size", [900_000, 0, None])
async def test_a_file_that_may_be_another_gets_no_subtitle(
    db_session, monkeypatch, caplog, movie, opensubtitles, size, way,
):
    """The library in 4K is not mounted here, that in HD bears the same names. Of an unknown size, it is a doubt."""
    if way == "by itself":
        await _by_itself(db_session, monkeypatch, NAMED["otherwise"], size)
        assert "same path" in caplog.text
    else:
        result = await _in_a_batch(db_session, NAMED["otherwise"], size)
        assert [failure["error"] for failure in result["failed"]] == ["local_file_not_found"]

    opensubtitles.search.assert_not_awaited()
    opensubtitles.requests.assert_not_awaited()
    assert [file.name for file in movie.parent.iterdir()] == [movie.name]


@pytest.mark.parametrize("way", ["by itself", "in a batch"])
@pytest.mark.parametrize("size", [900_000, None])
async def test_at_the_same_path_it_is_that_file_whatever_its_size(
    db_session, monkeypatch, movie, opensubtitles, size, way,
):
    """Replaced a moment ago, say, or read by the media server while it was being copied."""
    if way == "by itself":
        await _by_itself(db_session, monkeypatch, str(movie), size)
    else:
        await _in_a_batch(db_session, str(movie), size)

    assert movie.with_name("Test Movie.fr.srt").exists()


async def test_a_media_folder_added_in_the_settings_is_looked_in(db_session, monkeypatch, tmp_path, movie, opensubtitles):
    """In the process of the pages: that of the tasks goes on with those it knew when it started."""
    monkeypatch.setenv("MEDIAKEEPER_PATH_ROOTS", str(tmp_path))
    kept, added = ({"key": name, "label": name, "path": str(tmp_path / name)} for name in ("kept", "media"))
    monkeypatch.setattr(media_manager.categories, "_categories_cache", [kept])
    await set_setting(db_session, "media_categories", json.dumps([kept, added]))

    await _by_itself(db_session, monkeypatch, "/data/library/films/Test Movie (2020)/Test Movie.mkv")

    assert movie.with_name("Test Movie.fr.srt").exists()


async def test_what_the_library_lists_tells_a_batch_which_file_it_is(db_session, monkeypatch, movie, opensubtitles):
    listed = film(2, MediaSources=[{"Path": NAMED["from Windows"], "Size": SIZE}])
    emby = AsyncMock()
    emby.get.return_value = _FakeResponse(200, {"Items": [listed], "TotalRecordCount": 1})
    monkeypatch.setattr("services.emby._get_emby_config", AsyncMock(return_value=("http://emby.test", "k")))
    monkeypatch.setattr("services.opensubtitles.library.get_internal_client", lambda: emby)
    [item] = (await browse_library(db_session, languages=["fre"]))["items"]

    sent = BatchDownloadItem(file_path=item["file_path"], file_size=item["file_size"], media_name=item["name"], type=item["type"])
    result = await subtitle_batch.batch_download(db_session, [sent.model_dump()], {"languages": ["fre"], "min_score": 1})

    assert (len(result["completed"]), result["failed"]) == (1, [])


@pytest.mark.parametrize("way", ["by itself", "in a batch"])
@pytest.mark.parametrize(("refused", "number", "why"), [
    ("touch", 30, "Read-only file system"), ("write_bytes", 28, "No space left on device"),
])
async def test_nothing_is_taken_from_the_quota_where_nothing_can_be_written(
    db_session, monkeypatch, caplog, movie, opensubtitles, refused, number, why, way,
):
    """Whatever the rights shown: those of a share do not tell, nor those of a folder mounted read-only."""
    do = getattr(Path, refused)

    def refuse(path: Path, *args, **kwargs):
        if path.parent == movie.parent.resolve():
            raise OSError(number, why, str(path))
        return do(path, *args, **kwargs)

    monkeypatch.setattr(Path, refused, refuse)
    if way == "by itself":
        await _by_itself(db_session, monkeypatch, str(movie))
        assert "nothing can be written: check" in caplog.text
    else:
        result = await _in_a_batch(db_session, str(movie))
        assert [failure["error"] for failure in result["failed"]] == ["folder_not_writable"]

    opensubtitles.requests.assert_not_awaited()
    assert [file.name for file in movie.parent.iterdir()] == [movie.name]


async def test_a_search_by_hand_says_the_file_is_not_found(authed_client, monkeypatch, movie):
    search = AsyncMock()
    monkeypatch.setattr("api.subtitles._search.search_subtitles", search)

    response = await authed_client.post("/api/subtitles/search", json={"query": "Another Movie", "file_path": NOWHERE})

    assert (response.status_code, response.json()["detail"]) == (400, "local_file_not_found")
    search.assert_not_awaited()


async def test_what_goes_wrong_in_a_batch_names_no_folder(db_session, movie, opensubtitles):
    opensubtitles.search.side_effect = OSError(f"cannot read {movie}")

    result = await _in_a_batch(db_session, str(movie))

    assert [failure["error"] for failure in result["failed"]] == ["download_failed"]


def test_where_nothing_can_be_deleted_a_single_file_stays(monkeypatch, movie):
    """The trial of each day would leave its own, for a week and for each title."""
    unlink = Path.unlink

    def refuse(path: Path, missing_ok: bool = False) -> None:
        if path.suffix == ".tmp":
            raise PermissionError(13, "Permission denied", str(path))
        unlink(path, missing_ok)

    monkeypatch.setattr(Path, "unlink", refuse)
    for _ in range(3):
        assert not os_search._can_write(movie.with_name("Test Movie.fr.srt"))
        for left in movie.parent.glob(".mk-*"):
            os.utime(left, (0, 0))

    assert len(list(movie.parent.glob(".mk-*"))) == 1


def test_the_trial_takes_as_much_room_as_a_subtitle(monkeypatch, movie):
    write = Path.write_bytes

    def refuse(path: Path, content: bytes) -> int:
        if len(content) > 100_000:
            raise OSError(28, "No space left on device", str(path))
        return write(path, content)

    monkeypatch.setattr(Path, "write_bytes", refuse)

    assert not os_search._can_write(movie.with_name("Test Movie.fr.srt"))


async def test_a_search_that_fails_in_a_batch_is_a_failure(db_session, movie, opensubtitles):
    """Not a film without a subtitle: the screen would say nothing of it."""
    opensubtitles.search.return_value = {"error": "api_error_503", "results": []}

    result = await _in_a_batch(db_session, str(movie))

    assert ([failure["error"] for failure in result["failed"]], result["skipped"]) == (["api_error_503"], [])
