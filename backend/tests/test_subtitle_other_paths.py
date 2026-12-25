"""Subtitles where the media server names the folders otherwise than this container does."""
import json
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from models.subtitle_profile import SubtitleProfile
from services import subtitle_auto, subtitle_batch
from services.opensubtitles import search as os_search
from services.settings import set_setting
from tests._subtitle_fakes import _FakeResponse

FOUND = {"results": [{"file_id": 7, "quality_score": 4.0, "language": "fr"}]}
NAMED = {
    "the same way": None,
    "otherwise": "/data/library/films/Test Movie (2020)/Test Movie.mkv",
    "from Windows": "D:\\library\\films\\Test Movie (2020)\\Test Movie.mkv",
    "from a share": "\\\\server\\films\\Test Movie (2020)\\Test Movie.mkv",
}
NOWHERE = "/data/library/films/Another Movie (2021)/Another Movie.mkv"


@pytest.fixture
def movie(monkeypatch, tmp_path) -> Path:
    media = tmp_path / "media"
    path = media / "films" / "Test Movie (2020)" / "Test Movie.mkv"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"0" * 200_000)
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


async def _by_itself(db, monkeypatch, path: str) -> None:
    db.add(SubtitleProfile(name="Test", is_default=True, auto_download=True, languages=json.dumps(["fre"])))
    await db.commit()
    await set_setting(db, "subtitle_auto.last_check", "2026-01-01T00:00:00+00:00")
    client = AsyncMock()
    client.get.return_value = _FakeResponse(200, {"Items": [
        {"Id": "12345", "Name": "Test Movie", "Type": "Movie", "MediaSources": [{"Path": path, "MediaStreams": []}]},
    ]})
    monkeypatch.setattr("services.emby._get_emby_config", AsyncMock(return_value=("http://emby.test", "k")))
    monkeypatch.setattr("core.http_client.get_internal_client", lambda: client)
    await subtitle_auto.check_and_download_new(db)


async def _in_a_batch(db, path: str) -> dict:
    return await subtitle_batch.batch_download(
        db, [{"file_path": path, "media_name": "Test Movie", "type": "Movie"}], {"languages": ["fre"], "min_score": 1},
    )


@pytest.mark.parametrize("way", ["by itself", "in a batch"])
@pytest.mark.parametrize("named", NAMED)
async def test_the_subtitle_goes_beside_the_file_wherever_the_media_server_sees_it(
    db_session, monkeypatch, movie, opensubtitles, named, way,
):
    path = NAMED[named] or str(movie)
    if way == "by itself":
        await _by_itself(db_session, monkeypatch, path)
    else:
        result = await _in_a_batch(db_session, path)
        assert (len(result["completed"]), result["failed"]) == (1, [])

    assert movie.with_name("Test Movie.fr.srt").read_text().endswith("Hello\n")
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
