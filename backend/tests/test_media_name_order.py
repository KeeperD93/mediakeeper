"""Folders and files follow the order of their numbers, in the lists of the media manager and where a folder is chosen."""
from pathlib import Path

import pytest

from services.media_manager import list_files
from services.media_manager.files import by_name
from tests._media_helpers import single_media_root


@pytest.fixture
def media(monkeypatch, tmp_path) -> Path:
    media = single_media_root(monkeypatch, tmp_path)
    for name in ("Season 10", "Season 2", "season 1", "Extras"):
        (media / name).mkdir()
    return media


async def test_season_2_comes_before_season_10(media):
    listed = await list_files("media", "")

    assert [item["name"] for item in listed["items"]] == ["Extras", "season 1", "Season 2", "Season 10"]


async def test_the_folders_to_choose_from_follow_the_same_order(authed_client, media, monkeypatch):
    monkeypatch.setattr("api.media._browse._get_browse_roots", lambda: [{"path": str(media)}])

    answer = await authed_client.get("/api/media/browse-dirs", params={"path": str(media)})

    assert [folder["name"] for folder in answer.json()["dirs"]] == ["Extras", "season 1", "Season 2", "Season 10"]


@pytest.mark.parametrize("names", [
    ["1", "2.mkv", "10.mkv", "a1b2", "a1b10"], ["007.mkv", "8.mkv"], ["Test E9", "Test E10", "Test E10b"], ["²", "½"],
])
def test_names_that_start_or_end_with_a_number(names):
    assert [path.name for path in sorted(map(Path, reversed(names)), key=by_name)] == names
