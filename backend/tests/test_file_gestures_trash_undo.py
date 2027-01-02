"""A replacement taken back when something happened meanwhile: the old file comes back as long as it can be found."""
from pathlib import Path

import pytest
from sqlalchemy import update

from constants.file_gestures import (
    DESTINATION_EXISTS,
    DONE,
    OLD_BACK_ALONE,
    OLD_NOT_BACK,
    VOLUME_AWAY,
    Status,
)
from models.file_gesture import FileGesture
from services.file_gestures import _runner, _trash
from services.file_gestures._store import read_lines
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


async def _leave_half_way(db, gesture_id: str) -> None:
    from services.file_gestures import _store
    [(line, _)] = await read_lines(db, gesture_id)
    line.result = None
    await _store.write_lines(db, gesture_id, [line])
    await db.execute(update(FileGesture).where(FileGesture.id == gesture_id).values(status=Status.RUNNING))
    await db.commit()


async def test_an_old_one_truly_gone_is_told_even_with_its_disk_there(authed_client, media, monkeypatch):  # noqa: F811
    as_a_disk(monkeypatch, media)
    old, new = write(media / "films/a.mkv", "old"), write(media / "new/a.mkv", "new")
    told = await _replace(authed_client, old, new)
    for file in (media / ".mediakeeper-trash").glob("*/content/*"):
        file.unlink()
    [line] = await _lines(authed_client, told)
    assert line["lost"] == ["a.mkv"]
    [line] = await _lines(authed_client, (await _undo(authed_client, told)).json())
    assert line["result"] == OLD_NOT_BACK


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
