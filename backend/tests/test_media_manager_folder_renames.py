"""Renaming a folder from its tab, on a real disk: what is left there is what counts."""
from __future__ import annotations

from pathlib import Path

import pytest

from services import media_manager
from services.media_manager._claims import claim
from tests._media_helpers import files_left, link_folder, write_file

pytestmark = pytest.mark.asyncio


@pytest.fixture
def media(monkeypatch, tmp_path) -> Path:
    """Two tabs, one of them holding the other."""
    media = tmp_path / "media"
    write_file(media / "Downloads" / "Show" / "E01.mkv", "episode")
    monkeypatch.setattr(media_manager.categories, "_categories_cache", [
        {"key": "dl", "label": "Downloads", "path": str((media / "Downloads").resolve())},
        {"key": "all", "label": "All", "path": str(media.resolve())},
    ])
    return media


@pytest.mark.parametrize("subpath", ["", "/", ".", "Show/.."])
async def test_the_folder_of_a_tab_is_not_renamed(authed_client, media, subpath):
    r = await authed_client.post(
        "/api/media/rename-folder", json={"cat": "dl", "subpath": subpath, "new_name": "New Show"},
    )

    assert r.json()["error"] == "path_not_allowed"
    assert files_left(media) == {"Downloads/Show/E01.mkv": "episode"}


async def test_a_folder_inside_a_tab_is_renamed(authed_client, media):
    r = await authed_client.post(
        "/api/media/rename-folder", json={"cat": "dl", "subpath": "Show", "new_name": "New Show"},
    )

    assert r.json()["success"] is True
    assert files_left(media) == {"Downloads/New Show/E01.mkv": "episode"}


def _two_shows(media: Path) -> dict[str, str]:
    write_file(media / "Downloads" / "Other" / "E02.mkv", "another series")
    return {"Downloads/Show/E01.mkv": "episode", "Downloads/Other/E02.mkv": "another series"}


def _requests(media: Path) -> list[tuple[str, dict]]:
    """The three ways to ask for "Show" to become "Other"."""
    show = {"old_path": str(media / "Downloads" / "Show"), "new_name": "Other"}
    return [
        ("rename", show),
        ("rename-batch", {"items": [show]}),
        ("rename-folder", {"cat": "dl", "subpath": "Show", "new_name": "Other"}),
    ]


async def _ask(client, media: Path, way: int, *, merge: bool | None = None) -> dict:
    route, body = _requests(media)[way]
    if merge is not None:
        (body["items"][0] if "items" in body else body)["merge"] = merge
    answer = (await client.post(f"/api/media/{route}", json=body)).json()
    return answer[0] if isinstance(answer, list) else answer


@pytest.mark.parametrize("way", [0, 1, 2])
@pytest.mark.parametrize("merge", [None, False])
async def test_two_folders_are_not_merged_unless_agreed(authed_client, media, way, merge):
    before = _two_shows(media)

    answer = await _ask(authed_client, media, way, merge=merge)

    assert answer["error"] == "merge_not_agreed"
    assert Path(answer["source_path"]).name == "Show"
    assert Path(answer["existing_path"]).name == Path(answer["filled_path"]).name == "Other"
    assert files_left(media) == before


@pytest.mark.parametrize("way", [0, 1, 2])
async def test_two_folders_are_merged_once_agreed(authed_client, media, way):
    _two_shows(media)

    answer = await _ask(authed_client, media, way, merge=True)

    assert answer["merged"] is True
    assert files_left(media) == {
        "Downloads/Other/E01.mkv": "episode", "Downloads/Other/E02.mkv": "another series",
    }


@pytest.mark.parametrize("way", [0, 1, 2])
async def test_the_folder_a_link_leads_to_is_not_filled_unless_agreed(authed_client, media, way):
    """Another series, shown under this name by a link: the episodes would go there."""
    original = media / "Library" / "Original"
    write_file(original / "E02.mkv", "another series")
    link_folder(media / "Downloads" / "Other", original)
    before = files_left(media)

    answer = await _ask(authed_client, media, way)
    assert answer["error"] == "merge_not_agreed"
    assert Path(answer["existing_path"]).name == "Other"
    assert Path(answer["filled_path"]) == original.resolve()
    assert files_left(media) == before

    assert (await _ask(authed_client, media, way, merge=True))["merged"] is True
    assert files_left(original) == {"E01.mkv": "episode", "E02.mkv": "another series"}
    assert not (media / "Downloads" / "Show").exists()


@pytest.mark.parametrize("way", [0, 1, 2])
async def test_the_folder_of_another_tab_is_not_filled_unless_agreed(authed_client, media, way):
    before = _two_shows(media)
    media_manager.categories._categories_cache.append(
        {"key": "other", "label": "Other", "path": str((media / "Downloads" / "Other").resolve())},
    )

    assert (await _ask(authed_client, media, way))["error"] == "merge_not_agreed"

    assert files_left(media) == before


@pytest.mark.parametrize("way", [0, 1, 2])
async def test_no_agreement_opens_the_folder_of_the_backups(authed_client, media, monkeypatch, way):
    before = _two_shows(media)
    monkeypatch.setenv("BACKUP_PATH", str(media / "Downloads" / "Other"))

    assert (await _ask(authed_client, media, way, merge=True))["error"] == "path_not_allowed"

    assert files_left(media) == before


@pytest.mark.parametrize("way", [0, 1, 2])
@pytest.mark.parametrize(("busy", "refusal"), [("Other", "destination_exists"), ("Other/E02.mkv", "item_busy")])
async def test_no_agreement_opens_a_folder_another_operation_works_on(authed_client, media, way, busy, refusal):
    before = _two_shows(media)

    with claim((media / "Downloads" / busy).resolve()):
        answer = await _ask(authed_client, media, way, merge=True)

    assert answer["error"] == refusal
    assert files_left(media) == before
