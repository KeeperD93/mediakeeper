"""The downloads OpenSubtitles gives in a day: once they are used up, nothing more is asked for."""
from unittest.mock import AsyncMock

import pytest

from services import subtitle_batch
from services.opensubtitles import download_subtitle
from services.opensubtitles import search as os_search
from tests._subtitle_fakes import _FakeResponse

SPENT = {"requests": 21, "remaining": -1, "message": "You have downloaded your allowed 20 subtitles for 24h."}


@pytest.fixture
def media(monkeypatch, tmp_path):
    monkeypatch.setenv("MEDIAKEEPER_PATH_ROOTS", str(tmp_path))
    monkeypatch.setenv("BACKUP_PATH", str(tmp_path / "backups"))
    monkeypatch.setattr(os_search.auth, "_get_headers", AsyncMock(return_value={"Api-Key": "k"}))
    return tmp_path


@pytest.fixture
def refusal(monkeypatch):
    """What OpenSubtitles answers instead of a link."""
    client = AsyncMock()
    client.post.return_value = _FakeResponse(406, SPENT)
    monkeypatch.setattr(os_search, "get_external_client", lambda: client)
    return client.post


@pytest.mark.parametrize(("status", "body", "error"), [
    (406, SPENT, "quota_exhausted"),
    (406, {"message": "Invalid file_id"}, "download_request_failed_406"),
    (406, {"remaining": None}, "download_request_failed_406"),
    (500, {"remaining": 3}, "download_request_failed_500"),
    (502, ["a page"], "download_request_failed_502"),
])
async def test_a_refusal_says_whether_the_quota_is_spent(media, refusal, status, body, error):
    refusal.return_value = _FakeResponse(status, body)

    assert await download_subtitle(None, 1, str(media / "movie.fr.srt")) == {"error": error}


async def test_a_batch_stops_once_the_quota_is_spent(media, refusal, monkeypatch):
    best = {"file_id": 1, "language": "fr", "quality_score": 9}
    monkeypatch.setattr(subtitle_batch, "search_subtitles", AsyncMock(return_value={"results": [best]}))
    monkeypatch.setattr(subtitle_batch.asyncio, "sleep", AsyncMock())
    items = []
    for number in range(3):
        (media / f"movie{number}.mkv").write_bytes(b"movie")
        items.append({"emby_item_id": str(number), "media_name": "Test Movie", "file_path": str(media / f"movie{number}.mkv")})

    result = await subtitle_batch.batch_download(None, items, {"languages": ["fre"]})

    assert refusal.await_count == 1
    assert [failure["error"] for failure in result["failed"]] == ["quota_exhausted"]
    assert [left["reason"] for left in result["skipped"]] == ["quota_exhausted"] * 2
