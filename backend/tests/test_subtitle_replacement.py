"""A downloaded subtitle only takes the place of another one once it was asked."""
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from services import opensubtitles, subtitle_batch
from services.subtitle_tools import compare_subtitles

DOWNLOADED = b"1\n00:00:01,000 --> 00:00:02,000\ndownloaded\n"
BY_HAND = "1\n00:00:01,000 --> 00:00:02,000\nresynchronised by hand\n"


@pytest.fixture
def network(monkeypatch):
    """OpenSubtitles: ``calls`` counts the downloads, ``during`` runs before the last bytes."""
    state = SimpleNamespace(calls=0, during=lambda: None)

    async def chunks():
        state.during()
        yield DOWNLOADED

    class Stream:
        async def __aenter__(self):
            return SimpleNamespace(status_code=200, aiter_bytes=chunks)

        async def __aexit__(self, *exc):
            return False

    class Client:
        async def post(self, *args, **kwargs):
            state.calls += 1
            return SimpleNamespace(status_code=200, json=lambda: {"link": "http://os.test/dl", "remaining": 5})

        def stream(self, *args, **kwargs):
            return Stream()

    monkeypatch.setattr(opensubtitles.auth, "_get_headers", AsyncMock(return_value={"Api-Key": "test"}))
    monkeypatch.setattr(opensubtitles.search, "get_external_client", lambda: Client())
    return state


@pytest.fixture
def subtitle(monkeypatch, tmp_path):
    media = tmp_path / "media"
    media.mkdir()
    monkeypatch.setenv("MEDIAKEEPER_PATH_ROOTS", str(media))
    return media / "movie.fr.srt"


def _left(subtitle) -> dict[str, bytes]:
    return {path.name: path.read_bytes() for path in subtitle.parent.iterdir()}


async def test_the_file_in_place_stays_and_no_download_is_used_up(network, subtitle):
    subtitle.write_bytes(BY_HAND.encode())

    assert await opensubtitles.download_subtitle(None, 1, str(subtitle)) == {"error": "subtitle_exists"}

    assert network.calls == 0
    assert _left(subtitle) == {"movie.fr.srt": BY_HAND.encode()}


async def test_the_file_in_place_is_replaced_once_asked(authed_client, network, subtitle):
    subtitle.write_bytes(BY_HAND.encode())
    body = {"file_id": 1, "destination": str(subtitle)}

    refused = await authed_client.post("/api/subtitles/download", json=body)
    accepted = await authed_client.post("/api/subtitles/download", json=body | {"overwrite": True})

    assert refused.json() == {"error": "subtitle_exists"}
    assert accepted.json()["success"] is True
    assert _left(subtitle) == {"movie.fr.srt": DOWNLOADED}


async def test_a_file_arrived_during_the_download_stays(network, subtitle):
    network.during = lambda: subtitle.write_bytes(BY_HAND.encode())

    assert await opensubtitles.download_subtitle(None, 1, str(subtitle)) == {"error": "subtitle_exists"}

    assert _left(subtitle) == {"movie.fr.srt": BY_HAND.encode()}


@pytest.mark.parametrize("overwrite", [True, False])
async def test_a_write_that_fails_changes_nothing(network, subtitle, monkeypatch, overwrite):
    if overwrite:
        subtitle.write_bytes(BY_HAND.encode())
    before = _left(subtitle)

    def disk_full(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr(opensubtitles.search.os, "replace", disk_full)

    result = await opensubtitles.download_subtitle(None, 1, str(subtitle), overwrite=overwrite)

    assert result == {"error": "download_failed"}
    assert _left(subtitle) == before


async def test_a_batch_leaves_the_file_in_place(network, subtitle, monkeypatch):
    """A file nobody was asked about is skipped, not reported as a failure."""
    subtitle.write_bytes(BY_HAND.encode())
    subtitle.with_name("movie.mkv").write_bytes(b"movie")
    best = {"file_id": 1, "language": "fr", "quality_score": 9}
    monkeypatch.setattr(subtitle_batch, "search_subtitles", AsyncMock(return_value={"results": [best]}))
    monkeypatch.setattr(subtitle_batch.asyncio, "sleep", AsyncMock())
    item = {"emby_item_id": "m1", "media_name": "Test Movie", "file_path": str(subtitle.with_name("movie.mkv"))}

    result = await subtitle_batch.batch_download(None, [item], {"languages": ["fre"]})

    assert result == {"completed": [], "failed": [], "skipped": [
        {"item_id": "m1", "media_name": "Test Movie", "reason": "subtitle_exists"},
    ]}
    assert _left(subtitle) == {"movie.fr.srt": BY_HAND.encode(), "movie.mkv": b"movie"}


async def test_the_comparison_still_downloads_its_two_files(network):
    """It downloads over a temporary file it has just created."""
    result = await compare_subtitles(None, 1, 2)

    assert network.calls == 2
    assert result["a"]["line_count"] == result["b"]["line_count"] == 1
