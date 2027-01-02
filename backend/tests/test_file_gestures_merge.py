"""Two folders of one name put together from the page: file by file, and taken back."""
from pathlib import Path

import pytest

from constants.file_gestures import NOT_EMPTIED
from tests._gestures_bench import tree, write
from tests._media_helpers import link_folder
from tests.test_file_gestures_routes import ROUTE, _ask, _undo, media  # noqa: F401

pytestmark = pytest.mark.asyncio


def _show(media: Path) -> dict:
    """A season that arrives, and the same one that is already there."""
    write(media / "new/Show/Season 1/b.mkv", "new b")
    write(media / "new/Show/Season 1/b.fr.srt")
    write(media / "new/Show/Season 2/c.mkv")
    write(media / "new/Show/poster.jpg", "new poster")
    write(media / "series/Show/Season 1/a.mkv")
    write(media / "series/Show/poster.jpg", "old poster")
    return {"path": str(media / "new/Show"), "folder": str(media / "series")}


async def test_a_folder_joins_the_one_of_its_name_only_once_agreed(authed_client, media):  # noqa: F811
    line = _show(media)
    before = tree(media)
    told = await _ask(authed_client, "move", line)
    [refused] = (await authed_client.get(f"{ROUTE}/{told['id']}/lines")).json()
    assert (refused["result"], refused["can_join"], refused["existing"]) == ("destination_exists", True, None)
    assert tree(media) == before

    told = await _ask(authed_client, "move", line | {"merges": True})
    assert (told["status"], told["total"], told["done"]) == ("partial", 4, 3)
    lines = (await authed_client.get(f"{ROUTE}/{told['id']}/lines")).json()
    # What has its name taken there stays, to be compared as any other file.
    assert [(Path(one["path"]).name, one["existing"] is not None) for one in lines if one["result"] != "done"] == [("poster.jpg", True)]
    assert tree(media).keys() == {
        "new/Show/poster.jpg", "series/Show/poster.jpg", "series/Show/Season 1/a.mkv", "series/Show/Season 1/b.mkv",
        "series/Show/Season 1/b.fr.srt", "series/Show/Season 2/c.mkv",
    }
    # The folders it left empty are gone, the one that still holds a file is not.
    assert not (media / "new/Show/Season 1").exists()

    assert (await _undo(authed_client, told)).json()["status"] == "done"
    assert tree(media) == before
    assert not (media / "series/Show/Season 2").exists()


async def test_a_folder_everything_left_goes_too(authed_client, media):  # noqa: F811
    line = _show(media)
    (media / "series/Show/poster.jpg").unlink()
    assert (await _ask(authed_client, "move", line | {"merges": True}))["status"] == "done"
    assert not (media / "new/Show").exists()
    assert (media / "new").is_dir()


async def test_a_folder_takes_the_name_of_another_and_joins_it(authed_client, media):  # noqa: F811
    write(media / "Show.S01/a.mkv")
    write(media / "Show/b.mkv")
    told = await _ask(authed_client, "rename", {"path": str(media / "Show.S01"), "name": "Show", "merges": True})
    assert told["status"] == "done"
    assert tree(media).keys() == {"Show/a.mkv", "Show/b.mkv"}


async def test_a_link_in_it_goes_as_it_is(authed_client, media, tmp_path):  # noqa: F811
    line = _show(media)
    write(media / "elsewhere/x.mkv")
    link_folder(media / "new/Show/Extras", media / "elsewhere")
    await _ask(authed_client, "move", line | {"merges": True})
    assert (media / "elsewhere/x.mkv").is_file()
    assert (media / "series/Show/Extras/x.mkv").is_file()


async def test_nothing_to_join_is_an_ordinary_move(authed_client, media):  # noqa: F811
    """The other folder went meanwhile, is the same one, or only leads to another place."""
    for name in "ab":
        write(media / f"new/Show/{name}.mkv")
    (media / "series").mkdir()
    told = await _ask(authed_client, "move", {"path": str(media / "new/Show"), "folder": str(media / "series"), "merges": True})
    assert (told["status"], told["total"]) == ("done", 1)
    told = await _ask(authed_client, "rename", {"path": str(media / "series/Show"), "name": "Show", "merges": True})
    assert told["total"] == 1

    (media / "elsewhere").mkdir()
    (media / "links").mkdir()
    link_folder(media / "links/Show", media / "elsewhere")
    told = await _ask(authed_client, "move", {"path": str(media / "series/Show"), "folder": str(media / "links"), "merges": True})
    assert (told["status"], told["total"], told["done"]) == ("partial", 1, 0)
    assert tree(media).keys() >= {"series/Show/a.mkv", "series/Show/b.mkv"}
    assert list((media / "elsewhere").iterdir()) == []


async def test_folders_that_hold_nothing_join_too(authed_client, media):  # noqa: F811
    write(media / "series/Show/a.mkv")
    (media / "new/Show/Season 1").mkdir(parents=True)
    line = {"path": str(media / "new/Show"), "folder": str(media / "series"), "merges": True}
    told = await _ask(authed_client, "move", line)
    # No file went: there is nothing to put back, and the page does not offer it.
    assert (told["status"], told["undoable"]) == ("done", 0)
    assert list((media / "new").iterdir()) == []

    write(media / "new/Show/Season 2/b.mkv")
    (media / "new/Show/Season 1").mkdir()
    told = await _ask(authed_client, "move", line)
    assert told["status"] == "done"
    assert list((media / "new").iterdir()) == []
    assert (await _undo(authed_client, told)).json()["status"] == "done"
    assert tree(media).keys() == {"series/Show/a.mkv", "new/Show/Season 2/b.mkv"}
    assert (await authed_client.get(f"{ROUTE}/{told['id']}")).json()["undoable"] == 0


@pytest.mark.parametrize("disc", ["BDMV", "VIDEO_TS"])
async def test_two_discs_are_never_mixed(authed_client, media, disc):  # noqa: F811
    """Their parts bear the same names: neither would play again."""
    for name in ("new", "films"):
        write(media / name / "Movie" / disc / "STREAM/00001.m2ts", name)
    write(media / "new/Movie" / disc / "STREAM/00002.m2ts")
    before = tree(media)
    for path, folder in (("new/Movie", "films"), (f"new/Movie/{disc}", "films/Movie")):
        line = {"path": str(media / path), "folder": str(media / folder)}
        told = await _ask(authed_client, "move", line)
        assert [one["can_join"] for one in (await authed_client.get(f"{ROUTE}/{told['id']}/lines")).json()] == [False]
        assert (await _ask(authed_client, "move", line | {"merges": True}))["done"] == 0
    assert tree(media) == before


async def test_a_disc_joins_the_rest_as_a_whole(authed_client, media):  # noqa: F811
    for name in ("new/Movie/BDMV/STREAM/00001.m2ts", "new/Movie/BDMV/index.bdmv", "new/Movie/extra.nfo", "films/Movie/Movie.mkv"):
        write(media / name)
    told = await _ask(authed_client, "move", {"path": str(media / "new/Movie"), "folder": str(media / "films"), "merges": True})
    assert (told["status"], told["total"]) == ("done", 2)
    assert tree(media).keys() == {
        "films/Movie/BDMV/STREAM/00001.m2ts", "films/Movie/BDMV/index.bdmv", "films/Movie/extra.nfo", "films/Movie/Movie.mkv",
    }
    assert not (media / "new/Movie").exists()


async def test_what_cannot_be_named_is_told_through_its_folder(authed_client, media):  # noqa: F811
    """A name that is no text cannot be written down: left without a word, nobody would look for it."""
    write(media / "new/Show/a.mkv")
    write(media / "series/Show/b.mkv")
    try:
        write(media / "new/Show/\udce9.srt", "x")
        write(media / "new/Show/\udce9/c.mkv", "y")
    except (OSError, UnicodeError):
        pytest.skip("this disk takes no such name")
    told = await _ask(authed_client, "move", {"path": str(media / "new/Show"), "folder": str(media / "series"), "merges": True})
    lines = (await authed_client.get(f"{ROUTE}/{told['id']}/lines")).json()
    assert {Path(one["path"]).name: one["result"] for one in lines} == {"Show": NOT_EMPTIED, "a.mkv": "done"}


async def test_two_empty_folders_go_together(authed_client, media):  # noqa: F811
    for name in ("new/Show/Season 1", "new/Show/Season 2", "series/Show/Season 1"):
        (media / name).mkdir(parents=True)
    told = await _ask(authed_client, "move", {"path": str(media / "new/Show"), "folder": str(media / "series"), "merges": True})
    assert (told["status"], list((media / "new").iterdir())) == ("done", [])
