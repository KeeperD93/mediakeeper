"""A replacement taken back when something happened meanwhile: the old file comes back as long as it can be found."""
import shutil
from pathlib import Path

import pytest
from sqlalchemy import update

from constants.file_gestures import (
    DESTINATION_EXISTS,
    DONE,
    NOT_IN_TRASH,
    OLD_BACK_ALONE,
    OLD_NOT_BACK,
    SOURCE_NOT_FOUND,
    VOLUME_AWAY,
    Status,
)
from models.file_gesture import FileGesture
from services.file_gestures import _runner, _store, _trash
from services.file_gestures._store import read_lines
from services.media_manager import categories
from tests._gestures_bench import as_a_disk, in_trash, tree, unplugged, write
from tests.test_file_gestures_routes import (  # noqa: F401
    ROUTE,
    _ask,
    _lines,
    _undo,
    media,
)

pytestmark = pytest.mark.asyncio


async def _replace(client, old: Path, new: Path) -> dict:
    line = {"path": str(new), "folder": str(old.parent), "replaces": {"size": old.stat().st_size, "mtime": old.stat().st_mtime}}
    told = await _ask(client, "move", line)
    assert told["status"] == "done"
    return told


@pytest.mark.parametrize("gone", ["deleted", "moved", "replaced again"])
async def test_the_old_one_comes_back_although_the_new_one_is_no_longer_there(authed_client, media, gone):  # noqa: F811
    old, new = write(media / "films/a.mkv", "old"), write(media / "new/a.mkv", "new")
    told = await _replace(authed_client, old, new)
    if gone == "moved":
        old.rename(media / "elsewhere.mkv")
    else:
        old.unlink()
    if gone == "replaced again":
        write(old, "another one")
    [line] = await _lines(authed_client, (await _undo(authed_client, told)).json())
    if gone == "replaced again":
        # Nothing of another file is touched, and the old one still waits.
        assert (line["result"], tree(media)["films/a.mkv"]) == ("file_replaced", "another one")
        old.unlink()
        [line] = await _lines(authed_client, (await _undo(authed_client, told)).json())
    assert (line["result"], tree(media)["films/a.mkv"], in_trash(media)) == (OLD_BACK_ALONE, "old", [])
    assert (await _undo(authed_client, told)).status_code == 409


@pytest.mark.parametrize("folder", ["", "films"])
@pytest.mark.parametrize("is_away", [True, False])
async def test_an_undo_cut_short_then_asked_without_its_disk_is_not_given_up(authed_client, media, monkeypatch, db_session, folder, is_away):  # noqa: F811
    """The power goes as the new one left and before the old one is back. ``is_away``: the disk comes late; else it is there,
    and takes nothing for a while."""
    as_a_disk(monkeypatch, media)
    old, new = write(media / folder / "a.mkv", "old"), write(media / "new/a.mkv", "new")
    before = tree(media)
    told = await _replace(authed_client, old, new)
    with monkeypatch.context() as broken:
        broken.setattr(_trash, "give_back", lambda *_: "restore_failed")
        back = (await _undo(authed_client, told)).json()
        # As a stop leaves it: under way, and nothing said of its line.
        await _leave_half_way(db_session, back["id"])
        if not is_away:
            await _runner._settle(back["id"])
    if is_away:
        with unplugged(media):
            await _runner._settle(back["id"])
            [line] = await _lines(authed_client, (await _undo(authed_client, told)).json())
            assert line["result"] == VOLUME_AWAY
    else:
        [line] = await _lines(authed_client, back)
        assert line["result"] != DONE
    assert (await _undo(authed_client, told)).json()["status"] == "done"
    assert (tree(media), in_trash(media)) == (before, [])


async def test_an_old_one_comes_back_at_the_start_although_the_new_one_is_out_of_sight(authed_client, media, monkeypatch, db_session):  # noqa: F811
    """The undo was cut as the new one had left, for a disk that is not there when MediaKeeper starts again."""
    as_a_disk(monkeypatch, media)
    old, new = write(media / "films/a.mkv", "old"), write(media / "new/a.mkv", "new")
    told = await _replace(authed_client, old, new)
    with monkeypatch.context() as broken:
        broken.setattr(_trash, "give_back", lambda *_: "restore_failed")
        back = (await _undo(authed_client, told)).json()
    await _leave_half_way(db_session, back["id"])
    new.rename(media / "on a disk that is away.mkv")
    await _runner._settle(back["id"])
    assert (tree(media)["films/a.mkv"], in_trash(media)) == ("old", [])
    # Asked again, the undo finds it home, and has nothing else to do.
    [line] = await _lines(authed_client, (await _undo(authed_client, told)).json())
    assert (line["result"], tree(media)["films/a.mkv"]) == (OLD_BACK_ALONE, "old")
    assert (await _undo(authed_client, told)).status_code == 409


def _empty_the_trash(media: Path) -> None:  # noqa: F811
    for held in (media / ".mediakeeper-trash").glob("*/content"):
        shutil.rmtree(held)


@pytest.mark.parametrize("made_again", ["empty", "put back"])
async def test_a_show_gone_from_the_trash_is_never_said_to_come_back(authed_client, media, made_again):  # noqa: F811
    """A folder has nothing to be known by: one of its name may hold what another program brought since."""
    write(media / "series/Show/a.mkv", "a")
    told = await _ask(authed_client, "trash", {"path": str(media / "series/Show")})
    _empty_the_trash(media)
    (media / "series/Show").mkdir()
    if made_again == "put back":
        write(media / "series/Show/a.mkv", "a")
    assert [one["lost"] for one in await _lines(authed_client, told)] == [["Show"]]
    [line] = await _lines(authed_client, (await _undo(authed_client, told)).json())
    assert line["result"] == NOT_IN_TRASH


async def test_what_was_not_found_can_be_asked_for_again(authed_client, media):  # noqa: F811
    """One disk of a pool is away: its files and their trash are out of sight, and the pool is still mounted."""
    write(media / "films/a.mkv", "a")
    told = await _ask(authed_client, "trash", {"path": str(media / "films/a.mkv")})
    (media / ".mediakeeper-trash").rename(media / "on the disk that is away")
    [line] = await _lines(authed_client, (await _undo(authed_client, told)).json())
    assert line["result"] == NOT_IN_TRASH
    (media / "on the disk that is away").rename(media / ".mediakeeper-trash")
    assert (await _undo(authed_client, told)).json()["status"] == "done"
    assert tree(media) == {"films/a.mkv": "a"}


async def test_the_trash_of_a_place_that_left_the_settings_is_still_looked_into(authed_client, media, monkeypatch):  # noqa: F811
    def places(*folders):
        monkeypatch.setattr(categories, "_categories_cache", [{"key": f"m{n}", "label": f"M{n}", "path": str(one)} for n, one in enumerate(folders)])

    film = write(media / "films/a.mkv", "a")
    places(media / "films", media / "new")
    told = await _ask(authed_client, "trash", {"path": str(film)})
    places(media)
    assert (await _undo(authed_client, told)).json()["status"] == "done"
    assert tree(media) == {"films/a.mkv": "a"}


async def _leave_half_way(db, gesture_id: str) -> None:
    [(line, _)] = await read_lines(db, gesture_id)
    line.result = None
    await _store.write_lines(db, gesture_id, [line])
    await db.execute(update(FileGesture).where(FileGesture.id == gesture_id).values(status=Status.RUNNING))
    await db.commit()


async def test_an_old_one_truly_gone_is_told_even_with_its_disk_there(authed_client, media, monkeypatch):  # noqa: F811
    as_a_disk(monkeypatch, media)
    old, new = write(media / "films/a.mkv", "old"), write(media / "new/a.mkv", "new")
    told = await _replace(authed_client, old, new)
    _empty_the_trash(media)
    [line] = await _lines(authed_client, told)
    assert line["lost"] == ["a.mkv"]
    back = (await _undo(authed_client, told)).json()
    [line] = await _lines(authed_client, back)
    # The new one did leave: it counts, and the line says the rest.
    assert (line["result"], back["status"], back["done"]) == (OLD_NOT_BACK, "partial", 1)


async def test_neither_of_them_is_anywhere(authed_client, media):  # noqa: F811
    """The new one was deleted, and the old one left the trash: nothing moves, and nothing is said to."""
    old, new = write(media / "films/a.mkv", "old"), write(media / "new/a.mkv", "new")
    told = await _replace(authed_client, old, new)
    old.unlink()
    _empty_the_trash(media)
    back = (await _undo(authed_client, told)).json()
    [line] = await _lines(authed_client, back)
    assert (line["result"], back["done"], tree(media)) == (SOURCE_NOT_FOUND, 0, {})


async def test_the_old_one_that_is_missing_is_named(authed_client, media):  # noqa: F811
    for folder, content in (("films", "old"), ("new", "new")):
        for name in ("a.mkv", "a.fr.srt"):
            write(media / folder / name, content)
    line = {"path": str(media / "new/a.mkv"), "folder": str(media / "films")}
    line["replaces"] = {"size": 3, "mtime": (media / "films/a.mkv").stat().st_mtime}
    [asked] = await _lines(authed_client, await _ask(authed_client, "move", line))
    told = await _ask(authed_client, "move", line | {"replaces_beside": asked["existing_beside"]})
    [gone] = (media / ".mediakeeper-trash").glob("*/content/a.fr.srt")
    gone.unlink()
    [line] = await _lines(authed_client, (await _undo(authed_client, told)).json())
    assert (line["result"], line["blocker"], tree(media)["films/a.mkv"]) == (OLD_NOT_BACK, "a.fr.srt", "old")


async def test_its_place_taken_since_it_waits(authed_client, media):  # noqa: F811
    """The new one went home, and another program put a file there at once."""
    old, new = write(media / "films/a.mkv", "old"), write(media / "new/a.mkv", "new")
    told = await _replace(authed_client, old, new)
    old.rename(new)
    write(old, "another one")
    [line] = await _lines(authed_client, (await _undo(authed_client, told)).json())
    assert (line["result"], line["blocker"]) == (DESTINATION_EXISTS, "a.mkv")
    old.unlink()
    assert (await _undo(authed_client, told)).json()["status"] == "done"
    assert tree(media) == {"films/a.mkv": "old", "new/a.mkv": "new"}
