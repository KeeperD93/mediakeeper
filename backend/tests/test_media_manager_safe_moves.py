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
from tests._media_helpers import files_left, write_file
from tests._media_volumes import MOVES, during_the_copy, root, two_volumes  # noqa: F401 -- fixtures

pytestmark = pytest.mark.asyncio


def _no_hard_link(_src, _dst):
    """What a volume without hard links answers."""
    raise PermissionError(errno.EPERM, "Operation not permitted")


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


@pytest.mark.parametrize("move", MOVES)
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


@pytest.fixture
def rights_refused(root, monkeypatch) -> None:
    """``Movies`` is a share whose files belong to another account: written to, never given other rights."""
    share = root / "Movies"

    def refused_there(change):
        def call(path, *args, **options):
            if share in Path(path).parents:
                raise PermissionError(errno.EPERM, "Operation not permitted")
            return change(path, *args, **options)
        return call

    monkeypatch.setattr(os, "chmod", refused_there(os.chmod))
    monkeypatch.setattr(os, "utime", refused_there(os.utime))


async def test_a_share_that_refuses_rights_keeps_no_scratch_folder(root, two_volumes, rights_refused):
    movie = write_file(root / "Downloads" / "Test Movie.mkv", "only copy")

    assert (await media_manager.move_file(str(movie), str(root / "Movies")))["success"] is True

    assert files_left(root) == {"Movies/Test Movie.mkv": "only copy"}
    assert os.listdir(root / "Movies") == ["Test Movie.mkv"]
    assert os.listdir(_scratch._NOTES_DIR) == []


async def test_a_copy_shorter_than_its_source_is_thrown_away(root, two_volumes, monkeypatch):
    new = write_file(root / "Downloads" / "Test Movie.mkv", "new, forty characters long or something")
    write_file(root / "Movies" / "Test Movie.mkv", "old")
    before = files_left(root)
    monkeypatch.setattr(shutil, "copyfile", lambda src, dst, **_: Path(dst).write_text("new"))

    result = await media_manager.move_file_overwrite(str(new), str(root / "Movies"))

    assert result == {"error": "copy_mismatch"}
    assert files_left(root) == before


async def test_an_episode_missing_from_the_copy_is_never_erased(root, two_volumes, monkeypatch):
    """Out of its folder while it is read, put back as it was: the source looks unchanged.

    Whichever season is read first, the other one lends its episode. That one has a
    second name, so that its date of last change, which a rename moves, says nothing.
    """
    show = root / "Downloads" / "Test Show"
    for season in ("S01", "S02"):
        write_file(show / season / "E01.mkv", f"{season} E01")
        os.link(write_file(show / season / "E02.mkv", f"{season} E02"), root / "Downloads" / f"{season} seeded.mkv")
    before = files_left(root)
    copy, elsewhere = shutil.copyfile, root / "Downloads" / "converter.tmp"
    lent: list[Path] = []

    def borrow_then_give_back(src, dst, **options):
        season = Path(src).parent
        if not lent:
            lent.append(show / ("S02" if season.name == "S01" else "S01") / "E02.mkv")
            lent[0].rename(elsewhere)
        elif season == lent[0].parent and elsewhere.exists():
            elsewhere.rename(lent[0])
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


@pytest.mark.parametrize("move", MOVES)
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


async def test_a_file_landing_as_the_name_is_taken_is_not_replaced(root, monkeypatch):
    """After the last look at the name: another program, at the worst moment."""
    movie = write_file(root / "Downloads" / "Test Movie.mkv", "moved")
    target = root / "Movies" / "Test Movie.mkv"

    def after_a_landing(rename):
        def land_then_rename(src, dst):
            if Path(dst) == target:
                target.write_text("just landed")
            rename(src, dst)
        return land_then_rename

    for name in ("replace", "link"):
        monkeypatch.setattr(os, name, after_a_landing(getattr(os, name)))

    assert await media_manager.move_file(str(movie), str(root / "Movies")) == {"error": "destination_exists"}
    assert files_left(root) == {"Downloads/Test Movie.mkv": "moved", "Movies/Test Movie.mkv": "just landed"}


async def test_a_volume_without_hard_links_still_moves(root, monkeypatch):
    movie = write_file(root / "Downloads" / "Test Movie.mkv", "only copy")

    monkeypatch.setattr(os, "link", _no_hard_link)

    assert (await media_manager.move_file(str(movie), str(root / "Movies")))["success"] is True
    assert files_left(root) == {"Movies/Test Movie.mkv": "only copy"}


@pytest.mark.parametrize("move", MOVES)
async def test_a_file_that_cannot_leave_its_folder_keeps_one_name(root, monkeypatch, move):
    movie = write_file(root / "Downloads" / "Test Movie.mkv", "only copy")
    unlink, replace = os.unlink, os.replace

    def refused_there(call):
        def checked(path, *args, **options):
            if Path(path) == movie:
                raise PermissionError(errno.EACCES, "Permission denied")
            call(path, *args, **options)
        return checked

    monkeypatch.setattr(os, "unlink", refused_there(unlink))
    monkeypatch.setattr(os, "replace", refused_there(replace))

    assert (await move(str(movie), str(root / "Movies")))["error"] in {"move_failed", "move_overwrite_failed"}
    assert files_left(root) == {"Downloads/Test Movie.mkv": "only copy"}


@pytest.mark.parametrize("there_at_first", [True, False])
async def test_only_the_file_agreed_upon_is_replaced(root, two_volumes, during_the_copy, there_at_first):
    movie = write_file(root / "Downloads" / "Test Movie.mkv", "moved")
    target = root / "Movies" / "Test Movie.mkv"
    if there_at_first:
        target.write_text("old, may go")
    during_the_copy(lambda: target.write_text("better version, landed meanwhile"))

    result = await media_manager.move_file_overwrite(str(movie), str(root / "Movies"))

    assert result == {"error": "target_changed" if there_at_first else "destination_exists"}
    assert files_left(root) == {
        "Downloads/Test Movie.mkv": "moved", "Movies/Test Movie.mkv": "better version, landed meanwhile",
    }


@pytest.mark.parametrize("hard_links", [True, False])
async def test_a_name_taken_during_the_copy_is_not_replaced(root, two_volumes, during_the_copy, monkeypatch, hard_links):
    if not hard_links:
        monkeypatch.setattr(os, "link", _no_hard_link)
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
