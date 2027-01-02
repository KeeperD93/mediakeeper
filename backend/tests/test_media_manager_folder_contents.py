"""A folder is never taken for an empty one: the list says how much it leaves
out, a failure says it failed, and what a deletion takes away can be counted.
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from services import media_manager
from tests._media_helpers import link_folder, single_media_root

pytestmark = pytest.mark.asyncio

# A name the disk holds in another encoding, as Python reads it.
NOT_UTF8 = "caf\udce9.mkv"


@pytest.fixture
def root(monkeypatch, tmp_path) -> Path:
    return single_media_root(monkeypatch, tmp_path)


def _write(root: Path, *names: str) -> None:
    for name in names:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x")


def _names(listing: dict) -> list[str]:
    return [item["name"] for item in listing["items"]]


async def test_the_list_says_how_many_entries_it_leaves_out(root):
    _write(root, "Film.MKV", "Film.srt", "Film.ts", "Film.iso", ".partial.mkv", "Extras/a.mkv")

    listing = await media_manager.list_files("media")

    assert _names(listing) == ["Extras", "Film.MKV", "Film.ts"]
    assert listing["hidden"] == 3


async def test_a_disc_kept_as_a_folder_lists_none_of_its_parts(root, authed_client):
    """Renamed or taken out one by one, they would no longer play."""
    _write(root, "Film/BDMV/STREAM/00800.m2ts", "Old/VIDEO_TS/VTS_01_1.VOB")

    assert await media_manager.list_files("media", "Film/BDMV/STREAM") == {"items": [], "hidden": 1}
    assert (await _contents(authed_client, root / "Film", root / "Old"))["hidden"] == 2


async def test_a_folder_holding_only_what_the_system_writes_is_empty(root):
    _write(root, "@eaDir/Film.mkv@SynoEAStream", "Thumbs.db", ".DS_Store", "desktop.ini")

    assert await media_manager.list_files("media") == {"items": [], "hidden": 0}


async def test_an_entry_the_disk_refuses_to_describe_is_counted(root, monkeypatch):
    _write(root, "Locked.mkv", "Open.mkv")
    real_stat = Path.stat

    def _stat(self, **kwargs):
        if self.name == "Locked.mkv":
            raise PermissionError("refused")
        return real_stat(self, **kwargs)

    monkeypatch.setattr(Path, "stat", _stat)

    listing = await media_manager.list_files("media")

    assert _names(listing) == ["Open.mkv"]
    assert listing["hidden"] == 1


async def test_the_backups_are_counted_never_named(root, monkeypatch):
    _write(root, "backups/one.zip", "Film.mkv")
    monkeypatch.setattr("services.path_config._safe_resolve_backup_dir", lambda: (root / "backups").resolve())

    listing = await media_manager.list_files("media")

    assert _names(listing) == ["Film.mkv"]
    assert listing["hidden"] == 1


async def test_a_name_in_another_encoding_does_not_bring_the_list_down(root, authed_client):
    _write(root, NOT_UTF8, "Film.mkv")

    r = await authed_client.get("/api/media/files/media")

    assert r.status_code == 200
    assert _names(r.json()) == ["Film.mkv"]
    assert r.json()["hidden"] == 1


async def _contents(client, *folders: Path) -> dict:
    r = await client.post("/api/media/folder-contents", json={"paths": [str(f) for f in folders]})
    assert r.status_code == 200
    return r.json()


async def test_the_contents_count_every_level_and_what_no_list_shows(root, authed_client):
    _write(
        root,
        "Show/S01/E01.mkv", "Show/S01/E01.srt", "Show/S01/E02.TS",
        "Show/.trash/E00.mkv", "Show/@eaDir/E01.mkv@SynoEAStream", "Show/Thumbs.db",
        f"Show/{NOT_UTF8}",
        "Film/Film.mkv",
    )
    (root / "Empty" / "Inside").mkdir(parents=True)

    assert await _contents(authed_client, root / "Show") == {
        "files": 5, "hidden": 3, "complete": True, "links": 0,
    }
    assert await _contents(authed_client, root / "Show", root / "Film") == {
        "files": 6, "hidden": 3, "complete": True, "links": 0,
    }
    assert await _contents(authed_client, root / "Empty") == {
        "files": 0, "hidden": 0, "complete": True, "links": 0,
    }


async def test_the_backups_inside_a_folder_count_as_files_no_list_shows(root, authed_client, monkeypatch):
    _write(root, "Old/backups/one.zip", "Old/backups/Film.mkv")
    monkeypatch.setattr(
        "services.path_config._safe_resolve_backup_dir", lambda: (root / "Old" / "backups").resolve(),
    )

    assert await _contents(authed_client, root / "Old") == {"files": 2, "hidden": 2, "complete": True, "links": 0}


async def test_a_part_that_cannot_be_read_is_not_passed_over(root, authed_client, monkeypatch):
    _write(root, "Show/S01/E01.mkv", "Show/S02/E01.mkv")
    real_scandir = os.scandir

    def _scandir(path):
        if str(path).endswith("S02"):
            raise PermissionError("refused")
        return real_scandir(path)

    monkeypatch.setattr(os, "scandir", _scandir)

    assert await _contents(authed_client, root / "Show") == {"files": 1, "hidden": 0, "complete": False, "links": 0}


async def test_a_folder_gone_or_outside_the_media_is_not_said_empty(root, authed_client, tmp_path):
    _write(tmp_path, "private/secret.mkv")

    for folder in (root / "Gone", tmp_path / "private"):
        assert await _contents(authed_client, folder) == {"files": 0, "hidden": 0, "complete": False, "links": 0}


async def test_a_link_goes_without_the_files_it_leads_to(root, authed_client):
    _write(root, "Library/Show/E01.mkv", "Pack/E02.mkv")
    link_folder(root / "Show", root / "Library" / "Show")
    link_folder(root / "Pack" / "Inside", root / "Library" / "Show")

    counted = await _contents(authed_client, root / "Show", root / "Pack")

    assert counted == {"files": 1, "hidden": 0, "links": 1, "complete": True}
    assert (await _delete(authed_client, 1, root / "Show", root / "Pack"))["deleted"] == 2
    assert [p.name for p in root.iterdir()] == ["Library"]
    assert (root / "Library" / "Show" / "E01.mkv").exists()


@pytest.mark.parametrize("body", [{"paths": []}, {"paths": ["x" * 4097]}, {"paths": ["/a"], "path": "/b"}])
async def test_a_malformed_request_is_refused(authed_client, body):
    r = await authed_client.post("/api/media/folder-contents", json=body)

    assert r.status_code == 422


async def _delete(client, expected: int | None, *paths: Path) -> dict:
    body = {"paths": [str(p) for p in paths]}
    if expected is not None:
        body["expected_files"] = expected
    return (await client.post("/api/media/delete-batch", json=body)).json()


async def test_a_file_that_landed_since_the_question_is_not_deleted_with_the_folder(root, authed_client):
    _write(root, "Pack/E01.mkv", "Other/E01.mkv")
    counted = (await _contents(authed_client, root / "Pack", root / "Other"))["files"]
    _write(root, "Pack/new.srt")

    answer = await _delete(authed_client, counted, root / "Other", root / "Pack")

    assert answer["error"] == "contents_changed"
    assert answer["deleted"] == 0
    assert sorted(p.name for p in root.rglob("*") if p.is_file()) == ["E01.mkv", "E01.mkv", "new.srt"]


@pytest.mark.parametrize("expected", [1, None])
async def test_what_was_counted_goes_away_with_the_files_chosen_beside(root, authed_client, expected):
    _write(root, "Pack/E01.mkv", "Film.mkv", "Kept.mkv")

    answer = await _delete(authed_client, expected, root / "Pack", root / "Film.mkv")

    assert answer["deleted"] == 2
    assert [p.name for p in root.iterdir()] == ["Kept.mkv"]
