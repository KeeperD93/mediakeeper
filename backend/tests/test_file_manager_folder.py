"""A folder as the file manager opens it: its list, what it leaves out, and the folders beside it."""
import os
from pathlib import Path

import pytest

from tests._media_helpers import (
    link_folder,
    needs_symlinks,
    single_media_root,
    write_file,
)

pytestmark = pytest.mark.asyncio


@pytest.fixture
def media(monkeypatch, tmp_path) -> Path:
    return single_media_root(monkeypatch, tmp_path)


async def _open(client, path: str = "", *opened: str) -> dict:
    answer = await client.get("/api/media/folder/media", params=[("path", path), *(("open", name) for name in opened)])
    assert answer.status_code == 200
    return answer.json()


async def test_a_folder_gives_its_videos_its_folders_and_what_it_leaves_out(authed_client, media):
    for name in ("Show/Season 10/a.mkv", "Show/Season 2/b.mkv", "Show/trailer.mkv", "Show/poster.jpg", "Show/.hidden", "Show/Thumbs.db"):
        write_file(media / name, "12345")

    told = await _open(authed_client, "Show")

    assert [(one["name"], one["type"], one.get("season")) for one in told["items"]] == [
        ("Season 2", "folder", 2), ("Season 10", "folder", 10), ("trailer.mkv", "file", None),
    ]
    assert [(one["name"], one["size"]) for one in told["others"]] == [(".hidden", 5), ("poster.jpg", 5)]
    assert (told["unnamed"], told["unreadable"]) == (0, 0)


async def test_the_folders_beside_it_are_told_in_the_order_of_their_numbers(authed_client, media):
    for n in (10, 2, 1):
        write_file(media / "Show" / f"Season {n}" / "a.mkv", "")
    write_file(media / "Show" / "notes.txt", "")

    told = await _open(authed_client, "Show/Season 2")

    assert told["siblings"] == [{"name": f"Season {n}", "season": n} for n in (1, 2, 10)]
    assert (await _open(authed_client))["siblings"] == []


async def test_several_folders_opened_together_give_all_their_files(authed_client, media):
    for name in ("Season 1/b.mkv", "Season 1/a.mkv", "Season 1/Part 2/c.mkv", "Season 1/a.srt", "Season 2/a.mkv", "Season 3/z.mkv"):
        write_file(media / "Show" / name, "")

    told = await _open(authed_client, "Show", "Season 1", "Season 2")

    assert [(one["folder"], one["name"]) for one in told["items"]] == [
        ("Season 1", "a.mkv"), ("Season 1", "b.mkv"), ("Season 1/Part 2", "c.mkv"), ("Season 2", "a.mkv"),
    ]
    assert [one["name"] for one in told["others"]] == ["a.srt"]


async def test_the_files_ticked_beside_the_folders_open_with_them(authed_client, media):
    for name in ("Season 1/a.mkv", "loose.mkv", "not ticked.mkv"):
        write_file(media / "Show" / name, "")
    told = await _open(authed_client, "Show", "Season 1", "loose.mkv")
    assert ([(one["folder"], one["name"]) for one in told["items"]], told["unreadable"]) == ([("Season 1", "a.mkv"), ("", "loose.mkv")], 0)


async def test_the_extras_of_a_show_are_neither_its_episodes_nor_taken_out(authed_client, media):
    for name in ("Show/Season 1/a.mkv", "Show/backdrops/theme.mp4", "Show/Season 1/Behind the Scenes/b.mkv", "Show/extras/BDMV/c.m2ts"):
        write_file(media / name, "")

    told = await _open(authed_client, "", "Show")

    assert [one["name"] for one in told["items"]] == ["a.mkv"]
    # They are told: nothing is left out without a word.
    assert {one["name"] for one in told["others"]} == {"backdrops", "Behind the Scenes", "extras"}
    # Opened on purpose, one of them shows what it holds.
    assert [one["name"] for one in (await _open(authed_client, "Show", "backdrops"))["items"]] == ["theme.mp4"]


async def test_extras_ticked_among_other_folders_are_not_taken_out_either(authed_client, media):
    for name in ("Season 1/a.mkv", "backdrops/theme.mp4", "extras/Making of.mkv"):
        write_file(media / "Show" / name, "")
    told = await _open(authed_client, "Show", "Season 1", "backdrops", "extras")
    assert ([one["name"] for one in told["items"]], [one["name"] for one in told["others"]]) == (["a.mkv"], ["backdrops", "extras"])


async def test_extras_kept_by_season_are_not_taken_out(authed_client, media):
    for name in ("Show/Season 1/a.mkv", "Show/Extras/Season 1/b.mkv", "Another (2005)/Extras/Season 1/c.mkv", "Another (2005)/d.mkv"):
        write_file(media / name, "")
    told = await _open(authed_client, "", "Show", "Another (2005)")
    assert sorted(one["name"] for one in told["items"]) == ["a.mkv", "d.mkv"]


async def test_short_films_kept_in_a_place_are_films(authed_client, media):
    for name in ("Shorts/Test Movie (2019).mkv", "Show/a.mkv", "Show/Shorts/b.mkv"):
        write_file(media / name, "")
    told = await _open(authed_client, "", "Shorts", "Show")
    assert sorted(one["name"] for one in told["items"]) == ["Test Movie (2019).mkv", "a.mkv"]


async def test_a_show_named_as_extras_are_is_a_show(authed_client, media):
    for name in ("Extras/Season 1/a.mkv", "Show/Season 1/b.mkv"):
        write_file(media / name, "")
    told = await _open(authed_client, "", "Extras", "Show")
    assert [one["name"] for one in told["items"]] == ["a.mkv", "b.mkv"]


async def test_a_folder_gone_since_is_counted_as_not_read(authed_client, media):
    write_file(media / "Season 1" / "a.mkv", "")
    told = await _open(authed_client, "", "Season 1", "Season 9")
    assert (len(told["items"]), told["unreadable"]) == (1, 1)


@pytest.mark.parametrize("opened", ["../../private", "..", "/"])
async def test_nothing_out_of_the_media_is_read(authed_client, media, tmp_path, opened):
    write_file(tmp_path / "private" / "secret.mkv", "")
    told = await _open(authed_client, "", opened)
    assert "secret.mkv" not in str(told)
    assert await _open(authed_client, "../private") == {"error": "path_not_allowed"}


async def test_a_folder_that_leads_elsewhere_keeps_the_folders_of_the_way_taken(authed_client, media):
    write_file(media / "All" / "Show" / "a.mkv", "")
    (media / "Mine").mkdir()
    link_folder(media / "Mine" / "Show", media / "All" / "Show")
    (media / "Mine" / "Other").mkdir()

    told = await _open(authed_client, "Mine/Show")

    assert [one["name"] for one in told["items"]] == ["a.mkv"]
    assert [one["name"] for one in told["siblings"]] == ["Other", "Show"]
    # Opened with others, it is the folder that was asked for; inside one of them, it belongs elsewhere.
    assert len((await _open(authed_client, "", "Mine"))["items"]) == 0


async def test_the_backups_are_never_named(authed_client, media, monkeypatch):
    write_file(media / "backups" / "b.mkv", "")
    monkeypatch.setattr(
        "services.file_manager._view.is_path_within_backup_dir", lambda path: "backups" in Path(path).parts,
    )
    monkeypatch.setattr(
        "services.media_manager.files.is_path_within_backup_dir", lambda path: "backups" in Path(path).parts,
    )
    told = await _open(authed_client)
    assert (told["items"], told["others"], told["unnamed"]) == ([], [], 1)
    write_file(media / "Show" / "a.mkv", "")
    assert [one["name"] for one in (await _open(authed_client, "Show"))["siblings"]] == ["Show"]


@needs_symlinks
async def test_a_name_no_answer_can_hold_is_only_counted(authed_client, media):
    os.close(os.open(os.path.join(os.fsencode(media), b"caf\xe9.mkv"), os.O_CREAT | os.O_WRONLY))
    told = await _open(authed_client)
    assert (told["items"], told["others"], told["unnamed"]) == ([], [], 1)


@pytest.mark.parametrize(("key", "path", "code"), [
    ("unknown", "", "unknown_folder"), ("media", "gone", "directory_not_found"), ("media", "a.mkv", "not_a_directory"),
])
async def test_why_a_folder_cannot_be_opened(authed_client, media, key, path, code):
    write_file(media / "a.mkv", "")
    answer = await authed_client.get(f"/api/media/folder/{key}", params={"path": path})
    assert answer.json() == {"error": code}


async def test_only_an_administrator_opens_a_folder(client):
    assert (await client.get("/api/media/folder/media")).status_code == 401


async def test_a_disc_kept_as_a_folder_is_not_taken_apart(authed_client, media):
    for name in ("Movie/BDMV/STREAM/00800.m2ts", "Old/VIDEO_TS/VTS_01_1.VOB", "Movie/extra.ts"):
        write_file(media / name, "")

    together = await _open(authed_client, "", "Movie", "Old")
    assert [one["name"] for one in together["items"]] == ["extra.ts"]
    # Opened on purpose, its files are told as what the list leaves out.
    inside = await _open(authed_client, "Movie/BDMV/STREAM")
    assert (inside["items"], [one["name"] for one in inside["others"]]) == ([], ["00800.m2ts"])


@pytest.mark.parametrize(("name", "is_listed"), [
    ("a.ts", True), ("a.webm", True), ("a.MPG", True), ("a.m2ts", True), ("a.iso", False), ("a.img", False), ("a.srt", False),
])
async def test_every_kind_of_video_is_listed_but_the_image_of_a_disc(authed_client, media, name, is_listed):
    write_file(media / name, "")
    told = await _open(authed_client)
    assert bool(told["items"]) is is_listed
    previous = (await authed_client.get("/api/media/files/media")).json()
    assert bool(previous["items"]) is is_listed
