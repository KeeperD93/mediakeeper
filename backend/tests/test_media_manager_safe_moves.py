"""A move or a replacement that fails half way loses nothing and leaves nothing behind.

Runs the real services on real folders. Two volumes are played by what Linux
answers to a rename between them; what matters is what is left on the disk.
"""
from __future__ import annotations

import errno
import os
import shutil
import stat
from pathlib import Path

import pytest

from services import media_manager
from services.media_manager import _scratch
from services.media_manager._copies import is_whole
from tests._media_helpers import files_left, single_media_root, write_file

pytestmark = pytest.mark.asyncio

_MOVES = [media_manager.move_file, media_manager.move_file_overwrite]


@pytest.fixture
def root(monkeypatch, tmp_path) -> Path:
    monkeypatch.setattr(_scratch, "_NOTES_DIR", tmp_path / "notes")
    media = single_media_root(monkeypatch, tmp_path)
    (media / "Movies").mkdir()
    return media


@pytest.fixture
def two_volumes(monkeypatch, root) -> None:
    """``Downloads`` is on a volume of its own. The device number still says otherwise,
    as with two folders of one volume mounted apart."""
    downloads = root / "Downloads"
    rename = os.replace

    def replace(src, dst):
        if (downloads in Path(src).parents) != (downloads in Path(dst).parents):
            raise OSError(errno.EXDEV, "Invalid cross-device link", str(src))
        rename(src, dst)

    monkeypatch.setattr(os, "replace", replace)


@pytest.fixture
def during_the_copy(monkeypatch):
    """Do something once a file is copied, before the move goes on."""
    copy = shutil.copyfile

    def plan(action) -> None:
        def copy_then_act(src, dst, **options):
            copy(src, dst, **options)
            action()

        monkeypatch.setattr(shutil, "copyfile", copy_then_act)

    return plan


async def test_the_old_file_survives_a_replacement_that_cannot_happen(root, monkeypatch):
    new = write_file(root / "Downloads" / "Test Movie.mkv", "new")
    write_file(root / "Movies" / "Test Movie.mkv", "old")

    def refused(_src, _dst):
        raise PermissionError(errno.EACCES, "Permission denied")

    monkeypatch.setattr(os, "replace", refused)
    result = await media_manager.move_file_overwrite(str(new), str(root / "Movies"))

    assert result == {"error": "move_overwrite_failed"}
    assert files_left(root) == {
        "Downloads/Test Movie.mkv": "new", "Movies/Test Movie.mkv": "old",
    }


async def test_a_file_replaces_another_across_two_volumes(root, two_volumes):
    new = write_file(root / "Downloads" / "Test Movie.mkv", "new")
    os.utime(new, (1_600_000_000, 1_600_000_000))
    old = write_file(root / "Movies" / "Test Movie.mkv", "old")

    result = await media_manager.move_file_overwrite(str(new), str(root / "Movies"))

    assert result["overwritten"] is True
    assert files_left(root) == {"Movies/Test Movie.mkv": "new"}
    assert old.stat().st_mtime == 1_600_000_000
    assert os.listdir(root / "Movies") == ["Test Movie.mkv"]
    assert os.listdir(_scratch._NOTES_DIR) == []


async def test_a_folder_crosses_two_volumes_whole(root, two_volumes):
    show = root / "Downloads" / "Test Show"
    write_file(show / "S01" / "E01.mkv", "episode 1")
    write_file(show / "S01" / "@eaDir" / "thumb.jpg", "written again by the system")
    write_file(show / "poster.jpg", "poster")
    (show / "Extras").mkdir()

    result = await media_manager.move_file(str(show), str(root / "Movies"))

    assert result["success"] is True
    assert files_left(root) == {
        "Movies/Test Show/S01/E01.mkv": "episode 1",
        "Movies/Test Show/S01/@eaDir/thumb.jpg": "written again by the system",
        "Movies/Test Show/poster.jpg": "poster",
    }
    assert (root / "Movies" / "Test Show" / "Extras").is_dir()
    assert os.listdir(root / "Downloads") == []
    assert os.listdir(root / "Movies") == ["Test Show"]


@pytest.mark.parametrize("move", _MOVES)
async def test_a_full_disk_leaves_no_half_file(root, two_volumes, monkeypatch, move):
    new = write_file(root / "Downloads" / "Test Movie.mkv", "new, forty characters long or something")
    before = files_left(root)
    if move is media_manager.move_file_overwrite:
        write_file(root / "Movies" / "Test Movie.mkv", "old")
        before = files_left(root)

    def half_a_copy(src, dst, **_options):
        Path(dst).write_text(Path(src).read_text()[:10])
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(shutil, "copyfile", half_a_copy)
    result = await move(str(new), str(root / "Movies"))

    assert result["error"] in {"move_failed", "move_overwrite_failed"}
    assert files_left(root) == before
    assert not [name for name in os.listdir(root / "Movies") if name.startswith(".")]


async def test_a_copy_shorter_than_its_source_is_thrown_away(root, two_volumes, monkeypatch):
    new = write_file(root / "Downloads" / "Test Movie.mkv", "new, forty characters long or something")
    write_file(root / "Movies" / "Test Movie.mkv", "old")
    before = files_left(root)
    monkeypatch.setattr(shutil, "copyfile", lambda src, dst, **_: Path(dst).write_text("new"))

    result = await media_manager.move_file_overwrite(str(new), str(root / "Movies"))

    assert result == {"error": "copy_mismatch"}
    assert files_left(root) == before


async def test_an_episode_missing_from_the_copy_is_never_erased(root, two_volumes, monkeypatch):
    """Out of its folder while it is read, put back as it was: the source looks unchanged."""
    show = root / "Downloads" / "Test Show"
    for season in ("S01", "S02", "S03"):
        write_file(show / season / "E01.mkv", f"{season} E01")
    borrowed = write_file(show / "S02" / "E02.mkv", "S02 E02, only copy")
    before = files_left(root)
    copy, elsewhere = shutil.copyfile, root / "Downloads" / "converter.tmp"

    def borrow_then_give_back(src, dst, **options):
        match Path(src).parent.name:
            case "S01":
                borrowed.rename(elsewhere)
            case "S03":
                elsewhere.rename(borrowed)
        return copy(src, dst, **options)

    monkeypatch.setattr(shutil, "copyfile", borrow_then_give_back)
    result = await media_manager.move_file(str(show), str(root / "Movies"))

    assert result == {"error": "copy_mismatch"}
    assert files_left(root) == before
    assert os.listdir(root / "Movies") == []


async def test_one_file_under_two_names_is_not_a_whole_copy(tmp_path):
    """Two names apart by a capital letter, on a disk that takes them for one."""
    write_file(tmp_path / "copy" / "E01.mkv", "same size")

    assert is_whole(tmp_path / "copy", {"E01.mkv": [9, 0]})
    assert not is_whole(tmp_path / "copy", {"E01.mkv": [9, 0], "e01.mkv": [9, 0]})


async def test_a_folder_whose_copy_stops_half_way_is_untouched(root, two_volumes, monkeypatch):
    show = root / "Downloads" / "Test Show"
    write_file(show / "S01" / "E01.mkv", "episode 1")
    write_file(show / "S02" / "E01.mkv", "episode 2")
    # The copy of a read-only folder must go away as well.
    for season in ("S01", "S02"):
        (show / season).chmod(0o555)
    before = files_left(root)
    copy, copied = shutil.copyfile, []

    def full_at_the_second(src, dst, **options):
        if copied:
            raise OSError(errno.ENOSPC, "No space left on device")
        copied.append(copy(src, dst, **options))

    monkeypatch.setattr(shutil, "copyfile", full_at_the_second)
    result = await media_manager.move_file(str(show), str(root / "Movies"))

    assert result == {"error": "move_failed"}
    assert files_left(root) == before
    assert os.listdir(root / "Movies") == []


async def test_a_source_replaced_during_the_copy_stays(root, two_volumes, during_the_copy):
    """The old version leaves for an archive while a newer one takes its place."""
    movie = write_file(root / "Downloads" / "Test Movie.mkv", "old version")
    during_the_copy(lambda: movie.write_text("new version, only copy"))

    result = await media_manager.move_file(str(movie), str(root / "Movies"))

    assert result == {"error": "source_changed"}
    assert files_left(root) == {
        "Downloads/Test Movie.mkv": "new version, only copy", "Movies/Test Movie.mkv": "old version",
    }


async def test_an_episode_dropped_into_a_folder_during_its_copy_stays(root, two_volumes, during_the_copy):
    show = root / "Downloads" / "Test Show"
    write_file(show / "E01.mkv", "episode 1")
    during_the_copy(lambda: write_file(show / "E02.mkv", "episode 2, only copy"))

    result = await media_manager.move_file(str(show), str(root / "Movies"))

    assert result == {"error": "source_changed"}
    assert files_left(root) == {
        "Downloads/Test Show/E01.mkv": "episode 1",
        "Downloads/Test Show/E02.mkv": "episode 2, only copy",
        "Movies/Test Show/E01.mkv": "episode 1",
    }


@pytest.mark.parametrize("move", _MOVES)
async def test_a_film_that_leaves_during_its_copy_is_kept(root, two_volumes, during_the_copy, move):
    """A torrent client cleaning up: the copy is all that is left."""
    movie = write_file(root / "Downloads" / "Test Movie.mkv", "whole film")
    during_the_copy(movie.unlink)

    assert await move(str(movie), str(root / "Movies")) == {"error": "source_changed"}

    assert files_left(root) == {"Movies/Test Movie.mkv": "whole film"}
    assert os.listdir(root / "Movies") == ["Test Movie.mkv"]


async def test_a_kept_copy_never_takes_the_place_of_the_old_file(root, two_volumes, during_the_copy):
    """Agreed or not: with the source gone, nobody can compare the two any more."""
    movie = write_file(root / "Downloads" / "Test Movie.mkv", "new")
    write_file(root / "Movies" / "Test Movie.mkv", "old")
    write_file(root / "Movies" / "Test Movie (MediaKeeper).mkv", "kept before")
    during_the_copy(movie.unlink)

    result = await media_manager.move_file_overwrite(str(movie), str(root / "Movies"))

    assert result == {"error": "copy_set_aside"}
    assert files_left(root) == {
        "Movies/Test Movie.mkv": "old",
        "Movies/Test Movie (MediaKeeper).mkv": "kept before",
        "Movies/Test Movie (MediaKeeper 2).mkv": "new",
    }


async def test_a_season_that_leaves_during_its_copy_keeps_its_whole_episodes(root, two_volumes, monkeypatch):
    season = root / "Downloads" / "Test.Show.S01"
    for n in (1, 2, 3):
        write_file(season / f"E0{n}.mkv", f"episode {n}")
    write_file(season / "@eaDir" / "thumb.jpg", "written again by the system")
    copy = shutil.copyfile

    def cleaned_up_at_the_second(src, dst, **options):
        if Path(src).name != "E02.mkv":
            return copy(src, dst, **options)
        Path(dst).write_text("epi")
        shutil.rmtree(season)
        raise OSError(errno.EIO, "Input/output error")

    monkeypatch.setattr(shutil, "copyfile", cleaned_up_at_the_second)
    result = await media_manager.move_file(str(season), str(root / "Movies"))

    assert result == {"error": "source_changed"}
    left = files_left(root / "Movies")
    left.pop("Test.Show.S01/@eaDir/thumb.jpg", None)
    assert left == {"Test.Show.S01/E01.mkv": "episode 1"}
    assert os.listdir(root / "Movies") == ["Test.Show.S01"]


async def test_a_copy_that_cannot_be_kept_in_sight_is_not_erased(root, two_volumes, during_the_copy, monkeypatch):
    movie = write_file(root / "Downloads" / "Test Movie.mkv", "whole film")
    during_the_copy(movie.unlink)

    def refused(*_args, **_how):
        raise OSError(errno.EIO, "Input/output error")

    with monkeypatch.context() as broken:
        broken.setattr(_scratch, "_put_in_place", refused)
        assert await media_manager.move_file(str(movie), str(root / "Movies")) == {"error": "move_failed"}
    assert "whole film" in files_left(root).values()

    media_manager.clear_interrupted_copies()

    assert files_left(root) == {"Movies/Test Movie.mkv": "whole film"}


async def test_a_long_name_leaves_room_for_the_mark(root, two_volumes, during_the_copy):
    name = "é" * 120 + ".mkv"  # 244 bytes on Linux
    movie = write_file(root / "Downloads" / name, "new")
    write_file(root / "Movies" / name, "old")
    during_the_copy(movie.unlink)

    result = await media_manager.move_file_overwrite(str(movie), str(root / "Movies"))

    assert result == {"error": "copy_set_aside"}
    assert sorted(files_left(root).values()) == ["new", "old"]
    assert all(len(kept.encode()) <= 255 for kept in os.listdir(root / "Movies"))


async def test_what_lands_after_the_copy_is_not_removed_with_the_source(root, two_volumes, monkeypatch):
    show = root / "Downloads" / "Test Show"
    write_file(show / "E01.mkv", "episode 1")
    rename = os.replace

    def rename_then_land(src, dst):
        rename(src, dst)
        write_file(show / "E02.mkv", "episode 2, only copy")

    monkeypatch.setattr(os, "replace", rename_then_land)
    result = await media_manager.move_file(str(show), str(root / "Movies"))

    assert result == {"error": "source_kept"}
    assert files_left(root) == {
        "Downloads/Test Show/E02.mkv": "episode 2, only copy",
        "Movies/Test Show/E01.mkv": "episode 1",
    }


@pytest.fixture
def flushed(monkeypatch, tmp_path):
    """The folders flushed, by name, as on Linux: Windows does not open them, a file stands for each."""
    names: list[str] = []
    handles: dict[int, str] = {}
    open_, fsync = os.open, os.fsync
    names_refused: dict[str, int] = {}

    def open_folder(path, flags, *args, **options):
        if not Path(path).is_dir():
            return open_(path, flags, *args, **options)
        handle = open_(tmp_path / f"folder {len(names)}", os.O_RDWR | os.O_CREAT)
        handles[handle] = Path(path).name
        return handle

    def flush(handle):
        name = handles.pop(handle, None)
        if name is None:
            names.append("a file")
            return fsync(handle)
        names.append(name)
        if why := names_refused.get(name):
            raise OSError(why, os.strerror(why))

    monkeypatch.setattr(os, "open", open_folder)
    monkeypatch.setattr(os, "fsync", flush)
    return names, names_refused


async def test_everything_copied_reaches_the_disk_before_the_source_goes(root, two_volumes, flushed, monkeypatch):
    show = root / "Downloads" / "Test Show"
    for season in ("S01", "S02"):
        write_file(show / season / "E01.mkv", season)
    names, _refused = flushed
    remove, before_it = os.unlink, []

    def unlink(path, **options):
        if show in Path(path).parents and not before_it:
            before_it.extend(names)
        remove(path, **options)

    monkeypatch.setattr(os, "unlink", unlink)

    assert (await media_manager.move_file(str(show), str(root / "Movies")))["success"] is True
    # The two episodes, the two seasons, the show under its passing name, then the folder it lands in.
    assert sorted(before_it[:-1]) == ["S01", "S02", "a file", "a file", "content"]
    assert before_it[-1] == "Movies"


@pytest.mark.parametrize("why", [errno.EIO, errno.ENOSPC, errno.EROFS])
async def test_a_disk_that_cannot_keep_the_new_name_leaves_the_source(root, two_volumes, flushed, why):
    movie = write_file(root / "Downloads" / "Test Movie.mkv", "only copy")
    flushed[1]["Movies"] = why

    assert await media_manager.move_file(str(movie), str(root / "Movies")) == {"error": "source_kept"}
    assert movie.read_text() == "only copy"


async def test_a_disk_that_cannot_keep_the_copied_folders_moves_nothing(root, two_volumes, flushed):
    write_file(root / "Downloads" / "Test Show" / "S01" / "E01.mkv", "episode 1")
    flushed[1]["S01"] = errno.EIO

    result = await media_manager.move_file(str(root / "Downloads" / "Test Show"), str(root / "Movies"))

    assert result == {"error": "move_failed"}
    assert files_left(root) == {"Downloads/Test Show/S01/E01.mkv": "episode 1"}


async def test_a_system_that_cannot_flush_a_folder_still_moves(root, two_volumes, flushed):
    movie = write_file(root / "Downloads" / "Test Movie.mkv", "only copy")
    flushed[1]["Movies"] = errno.EINVAL

    assert (await media_manager.move_file(str(movie), str(root / "Movies")))["success"] is True
    assert files_left(root) == {"Movies/Test Movie.mkv": "only copy"}


@pytest.mark.parametrize("move", _MOVES)
async def test_a_source_that_cannot_be_removed_is_said(root, two_volumes, monkeypatch, move):
    movie = write_file(root / "Downloads" / "Test Movie.mkv", "only copy")
    unlink = os.unlink

    def refused(path, **options):
        if path == movie:
            raise PermissionError(errno.EACCES, "Permission denied")
        unlink(path, **options)

    monkeypatch.setattr(os, "unlink", refused)

    assert await move(str(movie), str(root / "Movies")) == {"error": "source_kept"}
    assert files_left(root) == {
        "Downloads/Test Movie.mkv": "only copy", "Movies/Test Movie.mkv": "only copy",
    }


async def test_a_name_taken_during_the_copy_is_not_replaced(root, two_volumes, during_the_copy):
    movie = write_file(root / "Downloads" / "Test Movie.mkv", "moved")
    during_the_copy(lambda: write_file(root / "Movies" / "Test Movie.mkv", "landed meanwhile"))

    result = await media_manager.move_file(str(movie), str(root / "Movies"))

    assert result == {"error": "destination_exists"}
    assert files_left(root) == {
        "Downloads/Test Movie.mkv": "moved", "Movies/Test Movie.mkv": "landed meanwhile",
    }


@pytest.mark.parametrize("link", [
    os.link,
    pytest.param(os.symlink, marks=pytest.mark.skipif(
        os.name == "nt", reason="a file link needs a privilege on Windows",
    )),
])
async def test_a_link_to_the_moved_file_is_not_replaced_by_it(root, link):
    movie = write_file(root / "Movies" / "To sort" / "Test Movie.mkv", "only copy")
    link(movie, root / "Movies" / "Test Movie.mkv")

    result = await media_manager.move_file_overwrite(str(movie), str(root / "Movies"))

    assert result == {"error": "already_in_folder"}
    assert files_left(root) == {
        "Movies/To sort/Test Movie.mkv": "only copy", "Movies/Test Movie.mkv": "only copy",
    }


async def test_a_folder_never_takes_the_place_of_a_file(root):
    write_file(root / "Downloads" / "Test Movie.mkv" / "Test Movie.mkv", "new")
    write_file(root / "Movies" / "Test Movie.mkv", "old")
    before = files_left(root)

    result = await media_manager.move_file_overwrite(
        str(root / "Downloads" / "Test Movie.mkv"), str(root / "Movies"),
    )

    assert result == {"error": "destination_exists"}
    assert files_left(root) == before


async def test_a_folder_is_never_copied_into_itself(root, monkeypatch):
    """Seen through another mount, its own subfolder looks like another volume."""
    show = root / "Movies" / "Test Show"
    write_file(show / "S01" / "E01.mkv", "episode 1")

    def other_volume(src, _dst):
        raise OSError(errno.EXDEV, "Invalid cross-device link", str(src))

    monkeypatch.setattr(os, "replace", other_volume)
    result = await media_manager.move_file(str(show), str(show / "S01"))

    assert result == {"error": "move_failed"}
    assert files_left(root) == {"Movies/Test Show/S01/E01.mkv": "episode 1"}
    assert os.listdir(show / "S01") == ["E01.mkv"]


async def test_the_copy_under_way_is_kept_from_library_scans(root, two_volumes, during_the_copy):
    write_file(root / "Downloads" / "Test Show" / "E01.mkv", "episode 1")
    seen = {}

    def look():
        (scratch,) = (root / "Movies").iterdir()
        seen.update(name=scratch.name, mode=stat.S_IMODE(scratch.stat().st_mode), inside=os.listdir(scratch))

    during_the_copy(look)
    await media_manager.move_file(str(root / "Downloads" / "Test Show"), str(root / "Movies"))

    assert seen["name"].startswith(".") and seen["name"].endswith(".part")
    assert ".ignore" in seen["inside"]
    if os.name != "nt":
        assert seen["mode"] == 0o700
