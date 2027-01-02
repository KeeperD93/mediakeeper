"""The disk of a place of the media that is away: nothing is put in the empty folder it leaves."""
import asyncio
import json
from pathlib import Path

import pytest
from sqlalchemy.exc import IntegrityError

from constants.file_gestures import DONE, MOVE_FAILED, PLACE_AWAY
from services import file_gestures, media_manager
from services.file_gestures import _places, _runner, _work
from services.file_gestures._places import PLACES_SETTING
from services.settings import get_setting, set_setting
from tests._gestures_bench import rename, results, run, tree, unplugged, write
from tests._postgres_database import needs_postgres
from tests.test_file_gestures_routes import _ask, _lines, _undo, media  # noqa: F401

pytestmark = pytest.mark.asyncio


@pytest.fixture
def places(monkeypatch, media) -> Path:  # noqa: F811
    """Where files arrive, and the disk they go to."""
    for name in ("downloads", "films"):
        (media / name).mkdir()
    monkeypatch.setattr(
        media_manager.categories, "_categories_cache", [{"key": one, "label": one, "path": str(media / one)} for one in ("downloads", "films")],
    )
    return media


async def _move(client, places: Path, name: str, folder: str = "films") -> str:
    told = await _ask(client, "move", {"path": str(places / "downloads" / name), "folder": str(places / folder)})
    [line] = await _lines(client, told)
    return line["result"]


async def test_nothing_goes_to_a_disk_that_was_unplugged(authed_client, places):
    for name in "abc":
        write(places / "downloads" / f"{name}.mkv")
    assert await _move(authed_client, places, "a.mkv") == DONE
    with unplugged(places / "films"):
        assert await _move(authed_client, places, "b.mkv") == PLACE_AWAY
        # Nor in a folder that would be made there.
        assert await _move(authed_client, places, "b.mkv", "films/Another (1999)") == PLACE_AWAY
        assert list((places / "films").iterdir()) == []
    assert await _move(authed_client, places, "b.mkv") == DONE
    assert tree(places).keys() == {"downloads/c.mkv", "films/a.mkv", "films/b.mkv"}


async def test_two_places_on_one_disk_are_not_made_again_without_it(authed_client, media, monkeypatch):  # noqa: F811
    """None of their folders is left where it was plugged in."""
    disk = media / "data"
    for name in ("films", "series"):
        write(disk / name / "a.mkv")
    places = {"downloads": media / "downloads", "films": disk / "films", "series": disk / "series"}
    monkeypatch.setattr(media_manager.categories, "_categories_cache", [{"key": key, "label": key, "path": str(at)} for key, at in places.items()])
    write(media / "downloads" / "b.mkv")
    await file_gestures.settle_interrupted()
    with unplugged(disk):
        assert await _move(authed_client, media, "b.mkv", "data/films") == PLACE_AWAY
        assert list(disk.iterdir()) == []


@pytest.mark.parametrize("left", [".DS_Store", "desktop.ini", "@eaDir"])
async def test_what_the_system_writes_does_not_fill_a_place(authed_client, places, left):
    write(places / "films" / "a.mkv")
    write(places / "downloads" / "b.mkv")
    await file_gestures.settle_interrupted()
    with unplugged(places / "films"):
        write(places / "films" / left)
        assert await _move(authed_client, places, "b.mkv") == PLACE_AWAY
        (places / "films" / left).unlink()


async def test_a_disk_unplugged_in_the_middle_takes_nothing_more(authed_client, places, monkeypatch):
    for name in "abc":
        write(places / "downloads" / f"{name}.mkv")
    write(places / "films" / "z.mkv")
    real, done = _work._sync_move, []

    def then_unplug(src: Path, target: Path, **more):
        real(src, target, **more)
        done.append(target.name)
        (places / "films").rename(places / "away")
        write(places / "taken", "takes the number of the folder that went")
        (places / "films").mkdir()

    monkeypatch.setattr(_work, "_sync_move", then_unplug)
    told = await _ask(authed_client, "move", *({"path": str(places / "downloads" / f"{name}.mkv"), "folder": str(places / "films")} for name in "abc"))
    assert [line["result"] for line in await _lines(authed_client, told)] == [DONE, PLACE_AWAY, PLACE_AWAY]
    assert (done, list((places / "films").iterdir())) == (["a.mkv"], [])


async def test_a_share_that_numbers_its_folder_again_is_still_there(authed_client, places, monkeypatch):
    """Some do once they forgot it: it is not empty, and the next files go on."""
    for name in "abc":
        write(places / "downloads" / f"{name}.mkv")
    real, numbers = _places.number_of, iter(range(1_000, 2_000))
    monkeypatch.setattr(_places, "number_of", lambda folder: next(numbers) if folder == places / "films" else real(folder))
    write(places / "films" / "z.mkv")
    told = await _ask(authed_client, "move", *({"path": str(places / "downloads" / f"{name}.mkv"), "folder": str(places / "films")} for name in "abc"))
    assert [line["result"] for line in await _lines(authed_client, told)] == [DONE] * 3


async def test_a_file_comes_back_to_a_folder_that_was_made_again(authed_client, places):
    """The last of a place left it, a program made the folder again, and its disk is there all the same."""
    write(places / "downloads" / "a.mkv")
    await file_gestures.settle_interrupted()
    told = await _ask(authed_client, "move", {"path": str(places / "downloads" / "a.mkv"), "folder": str(places / "films")})
    (places / "downloads").rmdir()
    write(places / "taken", "takes the number of the folder that went")
    (places / "downloads").mkdir()
    assert (await _undo(authed_client, told)).json()["status"] == "done"
    assert "downloads/a.mkv" in tree(places)


async def test_a_place_is_known_from_the_start_of_the_application(authed_client, places):
    write(places / "films" / "a.mkv")
    write(places / "downloads" / "b.mkv")
    await file_gestures.settle_interrupted()
    with unplugged(places / "films"):
        assert await _move(authed_client, places, "b.mkv") == PLACE_AWAY


async def test_an_empty_place_takes_files_all_the_same(authed_client, places):
    """New, emptied, or emptied then made again: a folder made in it says that it is the one."""
    for name in "abc":
        write(places / "downloads" / f"{name}.mkv")
    assert await _move(authed_client, places, "a.mkv") == DONE
    (places / "films" / "a.mkv").unlink()
    assert await _move(authed_client, places, "b.mkv") == DONE
    with unplugged(places / "films"):
        (places / "films" / "New").mkdir()
        assert await _move(authed_client, places, "c.mkv") == DONE
        for one in ("New", "c.mkv"):
            path = places / "films" / one
            path.rmdir() if path.is_dir() else path.unlink()


async def test_what_leaves_a_place_does_not_ask_for_its_number(authed_client, places):
    """The last file of a place, then its return: the folder is the one it was."""
    write(places / "downloads" / "a.mkv")
    told = await _ask(authed_client, "move", {"path": str(places / "downloads" / "a.mkv"), "folder": str(places / "films")})
    assert (await _undo(authed_client, told)).json()["status"] == "done"
    assert tree(places) == {"downloads/a.mkv": "a.mkv"}


@needs_postgres
async def test_gestures_at_once_all_end_though_each_notes_the_places(authed_client, places):
    """The first ones ever: none of the numbers is there, and each would write the first line of the setting."""
    for name in "abcdef":
        write(places / "downloads" / f"{name}.mkv")
    told = await asyncio.gather(*(
        _ask(authed_client, "move", {"path": str(places / "downloads" / f"{name}.mkv"), "folder": str(places / "films")}) for name in "abcdef"
    ))
    await asyncio.gather(*(work.task for work in _runner._works.values() if work.task))
    assert len(told) == 6
    assert set(tree(places)) == {f"films/{name}.mkv" for name in "abcdef"}


async def test_a_note_that_is_refused_stops_nothing(authed_client, places, monkeypatch):
    async def refuse(*_args, **_more):
        raise IntegrityError("INSERT", {}, Exception("somebody was faster"))
    monkeypatch.setattr("services.file_gestures._places.set_setting", refuse)
    write(places / "downloads" / "a.mkv")
    assert await _move(authed_client, places, "a.mkv") == DONE


@pytest.mark.parametrize("kept", ["not json", "[1]", json.dumps({"x": None})])
async def test_numbers_that_cannot_be_read_are_noted_again(authed_client, places, db_session, kept):
    await set_setting(db_session, PLACES_SETTING, kept)
    write(places / "downloads" / "a.mkv")
    write(places / "films" / "b.mkv")
    assert await _move(authed_client, places, "a.mkv") == DONE
    db_session.expire_all()
    assert json.loads(await get_setting(db_session, PLACES_SETTING)).keys() == {str(places / "films")}


async def test_a_place_that_does_not_answer_keeps_nobody_waiting(places, monkeypatch):
    def refuse(*_):
        raise OSError("the share is gone")
    write(places / "films" / "a.mkv")
    monkeypatch.setattr("services.file_gestures._places.os.scandir", refuse)
    await _runner._know_places()


async def test_what_could_not_come_back_with_its_video_is_named(media, monkeypatch):  # noqa: F811
    """The disk refuses everything in the middle of a line: the subtitle is at its new place, and the video is not."""
    write(media / "a.mkv")
    write(media / "a.fr.srt")
    real = _work._sync_move

    def breaks(src: Path, target: Path, **more):
        if src.name != "a.fr.srt":
            raise OSError(5, "input/output error")
        return real(src, target, **more)

    monkeypatch.setattr(_work, "_sync_move", breaks)
    lines = await run(rename(media, ("a.mkv", "b.mkv")))
    assert results(lines) == {"a.mkv": MOVE_FAILED}
    assert ([line.blocker for line in lines.values()], tree(media).keys()) == (["b.fr.srt"], {"a.mkv", "b.fr.srt"})
