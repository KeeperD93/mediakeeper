"""The folders a gesture leaves without any video: offered to be deleted, never when something in them is worth keeping."""
from pathlib import Path

import pytest

from services.media_manager import categories
from tests._gestures_bench import tree, write
from tests._media_helpers import link_folder
from tests.test_file_gestures_routes import ROUTE, _ask, _undo, media  # noqa: F401

pytestmark = pytest.mark.asyncio


async def _emptied(client, told: dict) -> list[dict]:
    answer = await client.get(f"{ROUTE}/{told['id']}/emptied")
    assert answer.status_code == 200
    return answer.json()


async def _take_out(client, media: Path, *names: str, kind: str = "move") -> dict:  # noqa: F811
    (media / "series").mkdir(exist_ok=True)
    return await _ask(client, kind, *({"path": str(media / name), "folder": str(media / "series")} for name in names))


async def test_the_folder_of_a_release_is_told_with_what_it_still_holds(authed_client, media):  # noqa: F811
    for name in ("a.mkv", "a.fr.srt", "release.nfo", "Sample/sample.mkv", "Proof/p.jpg", "@eaDir/thumb.jpg"):
        write(media / "downloads/Release" / name)
    write(media / "downloads/other.mkv")
    told = await _take_out(authed_client, media, "downloads/Release/a.mkv")
    assert await _emptied(authed_client, told) == [
        {"path": str(media / "downloads/Release"), "left": ["p.jpg", "release.nfo", "sample.mkv"]},
    ]
    gone = await _ask(authed_client, "delete", {"path": str(media / "downloads/Release")}, expected_files=3)
    assert (gone["status"], tree(media).keys()) == ("done", {"downloads/other.mkv", "series/a.mkv", "series/a.fr.srt"})
    assert await _emptied(authed_client, told) == []


@pytest.mark.parametrize("kept", ["b.mkv", "CD2/b.avi", "b.mkv.!qB", "b.part", "disc.iso"])
async def test_a_folder_with_something_to_keep_is_not_told(authed_client, media, kept):  # noqa: F811
    write(media / "downloads/Release/a.mkv")
    write(media / "downloads/Release" / kept)
    write(media / "downloads/other.mkv")
    assert await _emptied(authed_client, await _take_out(authed_client, media, "downloads/Release/a.mkv")) == []


async def test_nor_one_with_more_files_than_a_gesture_takes(authed_client, media, monkeypatch):  # noqa: F811
    monkeypatch.setattr("services.file_gestures._emptied.LINES_MAX", 2)
    for name in ("a.mkv", "1.txt", "2.txt", "3.txt"):
        write(media / "downloads/Release" / name)
    write(media / "downloads/other.mkv")
    told = await _take_out(authed_client, media, "downloads/Release/a.mkv")
    assert await _emptied(authed_client, told) == []
    (media / "downloads/Release/3.txt").unlink()
    assert len(await _emptied(authed_client, told)) == 1


async def test_nor_one_with_a_heavy_file_or_a_link(authed_client, media, monkeypatch):  # noqa: F811
    monkeypatch.setattr("services.file_gestures._emptied._LIGHT_BYTES", 10)
    for name in ("Heavy/a.mkv", "Linked/b.mkv", "elsewhere/x.txt"):
        write(media / "downloads" / name, "1")
    write(media / "downloads/Heavy/archive.rar", "x" * 11)
    link_folder(media / "downloads/Linked/more", media / "downloads/elsewhere")
    told = await _take_out(authed_client, media, "downloads/Heavy/a.mkv", "downloads/Linked/b.mkv")
    assert await _emptied(authed_client, told) == []


@pytest.mark.parametrize("disk", ["Disk", "Disk/more"])
async def test_nor_one_that_is_a_disk_or_holds_one(authed_client, media, monkeypatch, disk):  # noqa: F811
    for name in ("Disk/a.mkv", "Disk/more/x.txt", "other.mkv"):
        write(media / "downloads" / name)
    told = await _take_out(authed_client, media, "downloads/Disk/a.mkv")
    assert len(await _emptied(authed_client, told)) == 1
    monkeypatch.setattr("services.file_gestures._emptied.os.path.ismount", lambda path: Path(path) == media / "downloads" / disk)
    assert await _emptied(authed_client, told) == []


async def test_nor_one_with_a_name_that_cannot_be_told(authed_client, media):  # noqa: F811
    write(media / "downloads/Release/a.mkv")
    write(media / "downloads/other.mkv")
    try:
        write(media / "downloads/Release/\udce9.txt", "x")
    except (OSError, UnicodeError):
        pytest.skip("this disk takes no such name")
    assert await _emptied(authed_client, await _take_out(authed_client, media, "downloads/Release/a.mkv")) == []


async def test_the_folders_around_go_with_it_when_they_hold_nothing_else(authed_client, media):  # noqa: F811
    for name in ("Show/Season 1/a.mkv", "Show/Season 2/b.mkv", "Other/Season 1/Other.S01E01.mkv", "complete/Release-TEAM/d.mkv"):
        write(media / "downloads" / name)
    names = ("Show/Season 1/a.mkv", "Other/Season 1/Other.S01E01.mkv", "complete/Release-TEAM/d.mkv")
    told = await _take_out(authed_client, media, *(f"downloads/{name}" for name in names))
    # The folder of a show goes with its only season. The one the downloads arrive in stays, were it empty for now.
    assert [Path(one["path"]).relative_to(media).as_posix() for one in await _emptied(authed_client, told)] == [
        *sorted(["downloads/Other", "downloads/Show/Season 1", "downloads/complete/Release-TEAM"], key=lambda one: media / one),
    ]


@pytest.mark.parametrize(("moved", "beside", "told"), [
    # A show whose two seasons went at once, were they named after it or not, and a film in two discs.
    (("Show/Season 1/a.mkv", "Show/Season 2/b.mkv"), (), ["Show"]),
    (("Show.COMPLETE-TEAM/Show.S01-TEAM/a.mkv", "Show.COMPLETE-TEAM/Show.S02-TEAM/b.mkv"), (), ["Show.COMPLETE-TEAM"]),
    (("Film (2019)/CD1/a.avi", "Film (2019)/CD2/b.avi"), (), ["Film (2019)"]),
    # Something is kept beside them, or the folder is one where films are sorted.
    (("Show/Season 1/a.mkv",), ("Show/notes/read me.txt",), ["Show/Season 1"]),
    (("Westerns/Release-TEAM/a.mkv",), (), ["Westerns/Release-TEAM"]),
    # A season, or a disc, alone in the folder the downloads arrive in, and a film whose letters begin its name.
    (("complete/Season 1/Show.S01E01.mkv",), (), ["complete/Season 1"]),
    (("complete/CD1/Film.2019.avi",), (), ["complete/CD1"]),
    (("complete/Season 1/a.mkv", "complete/Season 2/b.mkv"), (), ["complete/Season 1", "complete/Season 2"]),
    (("usenet/Us.2019.1080p-TEAM/Us.2019.mkv",), (), ["usenet/Us.2019.1080p-TEAM"]),
    (("Kids/Kids.1995.1080p-TEAM/Kids.1995.mkv",), (), ["Kids/Kids.1995.1080p-TEAM"]),
    (("Film (2019)/Film.2019.1080p-TEAM/Film.2019.mkv",), (), ["Film (2019)"]),
    # What a system makes again by itself is nothing that was left.
    (("Show/Season 1/a.mkv", "Show/Season 2/b.mkv"), ("Show/@eaDir/x", "Show/Thumbs.db"), ["Show"]),
    # The trash of a folder that was once a place of the media.
    (("Show/Season 1/Show.S01E01.mkv",), ("Show/Season 1/.mediakeeper-trash/old.nfo",), []),
])
async def test_the_folder_above_goes_when_it_was_for_these_alone(authed_client, media, moved, beside, told):  # noqa: F811
    for name in (*moved, *beside, "other.mkv"):
        write(media / "downloads" / name)
    gesture = await _take_out(authed_client, media, *(f"downloads/{name}" for name in moved))
    assert [Path(one["path"]).relative_to(media / "downloads").as_posix() for one in await _emptied(authed_client, gesture)] == told


async def test_a_place_of_the_media_inside_keeps_the_folder(authed_client, media, monkeypatch):  # noqa: F811
    write(media / "downloads/Pack/a.mkv")
    write(media / "downloads/Pack/Kids/read me.txt")
    monkeypatch.setattr(categories, "_categories_cache", [
        {"key": "media", "label": "Media", "path": str(media)}, {"key": "kids", "label": "Kids", "path": str(media / "downloads/Pack/Kids")},
    ])
    assert await _emptied(authed_client, await _take_out(authed_client, media, "downloads/Pack/a.mkv")) == []


async def test_nothing_is_told_of_what_came_back_nor_of_a_new_name(authed_client, media):  # noqa: F811
    write(media / "downloads/Release/a.mkv")
    write(media / "downloads/other.mkv")
    told = await _take_out(authed_client, media, "downloads/Release/a.mkv")
    assert len(await _emptied(authed_client, told)) == 1
    await _undo(authed_client, told)
    assert await _emptied(authed_client, told) == []
    told = await _ask(authed_client, "rename", {"path": str(media / "downloads/Release/a.mkv"), "name": "b.mkv"})
    assert await _emptied(authed_client, told) == []


@pytest.mark.parametrize("arrives", ["Film.2019.mkv", "notes.txt"])
async def test_what_came_since_is_not_deleted_with_the_folder(authed_client, media, arrives):  # noqa: F811
    """As many files as when it was asked, and not the same: one left, another one came."""
    for name in ("a.mkv", "sample.mkv"):
        write(media / "downloads/Release" / name)
    write(media / "downloads/other.mkv")
    told = await _take_out(authed_client, media, "downloads/Release/a.mkv")
    [emptied] = await _emptied(authed_client, told)
    (media / "downloads/Release/sample.mkv").unlink()
    write(media / "downloads/Release" / arrives)
    gone = await _ask(authed_client, "delete", emptied, expected_files=1)
    assert gone["done"] == 0
    assert (media / "downloads/Release" / arrives).exists()
    [emptied] = [{"path": emptied["path"], "left": [arrives]}]
    gone = await _ask(authed_client, "delete", emptied, expected_files=1)
    # A video is never taken with it, were it told.
    assert gone["done"] == (arrives == "notes.txt")
