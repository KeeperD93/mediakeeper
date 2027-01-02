"""What is said when something does not go to the trash, or come back from it, as it should."""
import pytest

from constants.duplicate_errors import FOLDER_CLOSED
from constants.file_gestures import DESTINATION_EXISTS, DONE, MOVE_FAILED, SAME
from services.duplicate_trash import _gestures
from services.file_gestures import _runner, _trash, _work
from services.file_gestures._line import Line
from services.media_manager import _transfer
from services.media_manager._io import MoveStopped
from tests._gestures_bench import in_trash, tree, write
from tests._media_helpers import needs_symlinks
from tests.test_file_gestures_routes import _ask, _lines, _undo, media  # noqa: F401

pytestmark = pytest.mark.asyncio


@pytest.mark.parametrize("holds", [None, "b.mkv"])
async def test_an_empty_folder_made_again_since_does_not_hold_a_show_back(authed_client, media, holds):  # noqa: F811
    write(media / "series/Show/a.mkv", "a")
    told = await _ask(authed_client, "trash", {"path": str(media / "series/Show")})
    (media / "series/Show").mkdir()
    if holds:
        write(media / "series/Show" / holds, "b")
    [line] = await _lines(authed_client, (await _undo(authed_client, told)).json())
    assert (line["result"], line["blocker"]) == ((DESTINATION_EXISTS, "Show") if holds else (DONE, None))
    assert tree(media) == ({"series/Show/b.mkv": "b"} if holds else {"series/Show/a.mkv": "a"})


async def test_the_folder_that_lets_nothing_go_is_told_from_a_disk_without_a_trash(authed_client, media, monkeypatch):  # noqa: F811
    """Deleted for good, it would be refused just the same: that is not what to try next."""
    film = write(media / "films/a.mkv", "a")

    def closed(src, target, *, replace):
        raise PermissionError(13, "Permission denied", str(src), None, str(target))

    monkeypatch.setattr(_gestures, "_put_in_place", closed)
    [line] = await _lines(authed_client, await _ask(authed_client, "trash", {"path": str(film)}))
    assert line["result"] == FOLDER_CLOSED
    assert (tree(media), in_trash(media)) == ({"films/a.mkv": "a"}, [])


async def test_what_was_replaced_is_told_when_the_new_file_is_in_both_places(authed_client, media, monkeypatch):  # noqa: F811
    """Its subtitles did not move then: the old one is at home, and not in the trash."""
    old, new = write(media / "films/a.mkv", "old"), write(media / "new/a.mkv", "new")
    write(media / "films/a.fr.srt", "old"), write(media / "new/a.fr.srt", "new")
    move = _work._sync_move

    def kept(src, target, **more):
        move(src, target, **more)
        raise MoveStopped("source_kept")

    monkeypatch.setattr(_work, "_sync_move", kept)
    line = {"path": str(new), "folder": str(media / "films"), "replaces": {"size": 3, "mtime": old.stat().st_mtime}}
    beside = {"name": "a.fr.srt", "size": 3, "mtime": (media / "films/a.fr.srt").stat().st_mtime}
    [told] = await _lines(authed_client, await _ask(authed_client, "move", line | {"replaces_beside": [beside]}))
    assert (told["result"], told["replaced"], told["lost"]) == ("source_kept", ["a.mkv"], [])
    assert in_trash(media) == [("a.mkv", "old")]


async def test_an_old_subtitle_left_in_the_trash_comes_back_with_an_undo(authed_client, media, monkeypatch):  # noqa: F811
    """The film took its place, and its subtitle could not: nor could the old one come back at once."""
    for folder, content in (("films", "old"), ("new", "new")):
        for name in ("a.mkv", "a.fr.srt"):
            write(media / folder / name, content)
    before = tree(media)
    line = {"path": str(media / "new/a.mkv"), "folder": str(media / "films")}
    line["replaces"] = {"size": 3, "mtime": (media / "films/a.mkv").stat().st_mtime}
    [asked] = await _lines(authed_client, await _ask(authed_client, "move", line))
    put = _transfer._put_in_place

    def refuse(src, target, *, replace):
        if src == media / "new/a.fr.srt":
            raise PermissionError(target)
        put(src, target, replace=replace)

    with monkeypatch.context() as broken:
        broken.setattr(_transfer, "_put_in_place", refuse)
        give_back = _trash.give_back
        broken.setattr(_trash, "give_back", lambda *_: "restore_failed")
        told = await _ask(authed_client, "move", line | {"replaces_beside": asked["existing_beside"]})
        broken.setattr(_trash, "give_back", give_back)
    [done] = await _lines(authed_client, told)
    assert (done["result"], done["left"], sorted(done["replaced"])) == (DONE, ["a.fr.srt"], ["a.fr.srt", "a.mkv"])
    assert (await _undo(authed_client, told)).json()["status"] == "done"
    assert (tree(media), in_trash(media)) == (before, [])


async def test_a_line_is_taken_back_once_all_its_files_are():
    """The film came back, and its subtitle did not: asked again, the undo still has something to do."""
    lines = [
        Line(0, of_rank=3, returns=True, result=DONE), Line(1, of_rank=3, returns=True, result=MOVE_FAILED),
        Line(2, of_rank=4, returns=True, result=DONE), Line(3, of_rank=4, returns=True, result=SAME), Line(4, result=DONE),
    ]
    assert _runner._taken_back(lines) == [4]


@needs_symlinks
@pytest.mark.parametrize(("leads", "refusal"), [("elsewhere.mkv", "link_over_file"), ("films/a.mkv", "same_file")])
async def test_a_link_takes_the_place_of_no_file(authed_client, media, leads, refusal):  # noqa: F811
    old = write(media / "films/a.mkv", "old")
    write(media / "elsewhere.mkv", "another one")
    (media / "new").mkdir()
    (media / "new/a.mkv").symlink_to(media / leads)
    line = {"path": str(media / "new/a.mkv"), "folder": str(media / "films"), "replaces": {"size": 3, "mtime": old.stat().st_mtime}}
    [told] = await _lines(authed_client, await _ask(authed_client, "move", line))
    assert (told["result"], old.read_text(), in_trash(media)) == (refusal, "old", [])
