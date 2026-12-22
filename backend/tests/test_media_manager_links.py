"""Deleting, moving or renaming a link acts on the link: what it leads to stays as it is.

Folder links run everywhere (a junction on Windows, which refuses the other
kinds without a privilege); file links and relative links need another system.
"""
from __future__ import annotations

import errno
import os
import stat
from pathlib import Path

import pytest

from services import media_manager
from services.media_manager import _scratch
from tests._media_helpers import files_left, link_folder, needs_symlinks, single_media_root, write_file
from tests._media_volumes import wrap_renames

pytestmark = pytest.mark.asyncio


@pytest.fixture
def root(monkeypatch, tmp_path) -> Path:
    monkeypatch.setattr(_scratch, "_NOTES_DIR", tmp_path / "notes")
    media = single_media_root(monkeypatch, tmp_path)
    (media / "Movies").mkdir()
    return media


@pytest.fixture
def original(root) -> Path:
    """A folder of the downloads, shown in the series by a link."""
    folder = root / "Downloads" / "Test.Show.S01"
    write_file(folder / "E01.mkv", "episode 1, only copy")
    (root / "Series").mkdir()
    link_folder(root / "Series" / "Test Show", folder)
    return folder


async def test_deleting_a_folder_link_leaves_its_content(root, original):
    (listed,) = (await media_manager.list_files("media", "Series"))["items"]

    assert await media_manager.delete_file(listed["path"]) == {"success": True}

    assert files_left(original) == {"E01.mkv": "episode 1, only copy"}
    assert os.listdir(root / "Series") == []


@pytest.mark.parametrize("ending", ["/", "//", "/."])
async def test_a_link_is_never_mistaken_for_its_content(root, original, ending):
    link = root / "Series" / "Test Show"

    await media_manager.delete_file(f"{link}{ending}")

    assert files_left(original) == {"E01.mkv": "episode 1, only copy"}


async def test_deleting_a_folder_leaves_what_its_links_lead_to(root, original):
    assert await media_manager.delete_file(str(root / "Series")) == {"success": True}

    assert files_left(root) == {"Downloads/Test.Show.S01/E01.mkv": "episode 1, only copy"}
    assert not (root / "Series").exists()


async def test_a_link_leading_nowhere_can_be_deleted(root, original):
    link = root / "Series" / "Test Show"
    original.rename(root / "Downloads" / "Renamed")

    assert await media_manager.delete_file(str(link)) == {"success": True}

    assert not os.path.lexists(link)
    assert files_left(root) == {"Downloads/Renamed/E01.mkv": "episode 1, only copy"}


async def test_a_refused_deletion_leaves_the_rights_of_the_original(root, original, monkeypatch):
    rights = stat.S_IMODE(original.stat().st_mode)

    def refused(*_args, **_how):
        raise PermissionError(errno.EACCES, "Permission denied")

    with monkeypatch.context() as patched:
        patched.setattr(os, "unlink", refused)
        result = await media_manager.delete_file(str(root / "Series" / "Test Show"))

    assert result == {"error": "delete_failed"}
    assert stat.S_IMODE(original.stat().st_mode) == rights
    assert files_left(original) == {"E01.mkv": "episode 1, only copy"}


@pytest.fixture
def rights_asked(monkeypatch) -> list[tuple[str, int]]:
    """Every change of rights, with the place it lands: ``chmod`` goes through a link."""
    asked = []
    chmod = os.chmod

    def witness(path, mode, **how):
        asked.append((Path(os.path.realpath(path)).name, mode))
        chmod(path, mode, **how)

    monkeypatch.setattr(os, "chmod", witness)
    return asked


def _refuse_to_delete(monkeypatch, *names: str) -> None:
    unlink = os.unlink

    def refused(path, *args, **how):
        if Path(path).name in names:
            raise PermissionError(errno.EACCES, "Permission denied")
        unlink(path, *args, **how)

    monkeypatch.setattr(os, "unlink", refused)


async def test_a_folder_that_cannot_go_leaves_the_rights_behind_its_links(root, original, monkeypatch, rights_asked):
    _refuse_to_delete(monkeypatch, "Test Show")

    assert await media_manager.delete_file(str(root / "Series")) == {"error": "delete_failed"}

    assert original.name not in [name for name, _mode in rights_asked]
    assert files_left(original) == {"E01.mkv": "episode 1, only copy"}


@pytest.mark.parametrize("what", ["Movies/Test Movie.mkv", "Movies"])
async def test_what_cannot_go_gets_its_rights_back(root, monkeypatch, what):
    """Left readable by its owner alone, a film would leave the library of every other account."""
    movie = write_file(root / "Movies" / "Test Movie.mkv", "only copy")
    movie.chmod(0o444)
    movie.parent.chmod(0o555)
    rights = [stat.S_IMODE(path.stat().st_mode) for path in (movie, movie.parent)]
    _refuse_to_delete(monkeypatch, "Test Movie.mkv")

    answer = await media_manager.delete_file(str(root / what))
    left = [stat.S_IMODE(path.stat().st_mode) for path in (movie, movie.parent)]
    movie.parent.chmod(0o755)  # for the folder of the test to be removed

    assert answer == {"error": "delete_failed"}
    assert left == rights


async def test_moving_a_folder_link_moves_the_link_alone(root, original):
    result = await media_manager.move_file(str(root / "Series" / "Test Show"), str(root / "Movies"))

    moved = root / "Movies" / "Test Show"
    assert result["success"] is True
    assert os.listdir(root / "Series") == []
    assert moved.samefile(original)
    assert files_left(original) == {"E01.mkv": "episode 1, only copy"}
    assert moved.is_symlink() or moved.is_junction()


@pytest.mark.parametrize("apart", [False, True], ids=["one volume", "two volumes"])
@pytest.mark.parametrize("alive", [False, True], ids=["dead", "alive"])
async def test_a_link_never_takes_the_place_of_a_real_file(root, original, monkeypatch, alive, apart):
    """A link leading nowhere would leave nothing at all; one that leads somewhere, a shortcut for a film."""
    write_file(root / "Movies" / "Test Show", "only copy")
    link = root / "Series" / "Test Show"
    if not alive:
        original.rename(root / "Downloads" / "Renamed")
    if apart:
        rename = os.replace

        def between_volumes(src, dst):
            if Path(src) == link:
                raise OSError(errno.EXDEV, "Invalid cross-device link")
            rename(src, dst)

        monkeypatch.setattr(os, "replace", between_volumes)
        # Stands for the link Windows refuses to make: the real one is only made elsewhere.
        if os.name == "nt":
            monkeypatch.setattr(os, "symlink", lambda _aim, at: link_folder(at, root / "Downloads"))
    before = files_left(root)

    result = await media_manager.move_file_overwrite(str(link), str(root / "Movies"))

    assert result == {"error": "link_over_file"}
    assert files_left(root) == before
    assert os.path.lexists(link)
    assert os.listdir(root / "Movies") == ["Test Show"]


async def test_renaming_a_folder_link_renames_the_link_alone(root, original):
    result = await media_manager.apply_rename(str(root / "Series" / "Test Show"), "Test Show (2020)")

    assert result["success"] is True
    assert os.listdir(root / "Series") == ["Test Show (2020)"]
    assert (root / "Series" / "Test Show (2020)").samefile(original)
    assert files_left(original) == {"E01.mkv": "episode 1, only copy"}


@pytest.mark.parametrize("merge", [False, True])
async def test_a_link_is_not_merged_into_the_folder_that_has_the_name(root, original, merge):
    write_file(root / "Series" / "Other Show" / "E02.mkv", "episode 2")

    result = await media_manager.apply_rename(str(root / "Series" / "Test Show"), "Other Show", merge=merge)

    assert result == {"error": "destination_exists"}
    assert files_left(original) == {"E01.mkv": "episode 1, only copy"}
    assert files_left(root / "Series" / "Other Show") == {"E02.mkv": "episode 2"}


async def test_a_merge_moves_a_link_as_a_link(root, original):
    (root / "All").mkdir()

    result = await media_manager.apply_rename(str(root / "Series"), "All", merge=True)

    assert result["merged"] is True
    assert (root / "All" / "Test Show").samefile(original)
    assert files_left(original) == {"E01.mkv": "episode 1, only copy"}


async def test_a_merge_never_empties_what_a_link_leads_to(root, original):
    write_file(root / "All" / "Test Show" / "E02.mkv", "episode 2")

    result = await media_manager.apply_rename(str(root / "Series"), "All", merge=True)

    assert result == {"error": "merge_kept_same_names"}
    assert os.listdir(root / "Series") == ["Test Show"]
    assert files_left(original) == {"E01.mkv": "episode 1, only copy"}
    assert files_left(root / "All") == {"Test Show/E02.mkv": "episode 2"}


async def test_a_name_carried_by_a_link_is_announced_before_the_move(root, original):
    answer = await media_manager.check_move_conflicts(["Test Show", "Free.mkv"], str(root / "Series"))

    assert [c["name"] for c in answer["conflicts"]] == ["Test Show"]


async def test_a_rename_never_goes_through_a_link_leading_nowhere(root, original):
    """The file would land where the link used to lead, out of sight."""
    movie = write_file(root / "Series" / "Test Movie", "only copy")
    original.rename(root / "Downloads" / "Renamed")

    result = await media_manager.apply_rename(str(movie), "Test Show")

    assert result == {"error": "destination_exists"}
    assert movie.read_text() == "only copy"
    assert not original.exists()


@needs_symlinks
async def test_a_merge_keeps_a_link_to_the_file_beside_it(root):
    write_file(root / "Old" / "E01.mkv", "episode 1")
    (root / "Old" / "latest.mkv").symlink_to("E01.mkv")
    (root / "New").mkdir()

    assert (await media_manager.apply_rename(str(root / "Old"), "New", merge=True))["merged"] is True

    assert (root / "New" / "latest.mkv").samefile(root / "New" / "E01.mkv")


@needs_symlinks
async def test_deleting_a_file_link_leaves_the_file(root):
    movie = write_file(root / "Downloads" / "Test Movie.mkv", "only copy")
    (root / "Movies" / "Test Movie.mkv").symlink_to(movie)

    assert await media_manager.delete_file(str(root / "Movies" / "Test Movie.mkv")) == {"success": True}

    assert files_left(root) == {"Downloads/Test Movie.mkv": "only copy"}


@needs_symlinks
async def test_replacing_a_link_leaves_the_file_it_led_to(root):
    linked = write_file(root / "Downloads" / "Old" / "Test Movie.mkv", "old, only copy")
    (root / "Movies" / "Test Movie.mkv").symlink_to(linked)
    new = write_file(root / "Downloads" / "Test Movie.mkv", "new")

    result = await media_manager.move_file_overwrite(str(new), str(root / "Movies"))

    assert result["overwritten"] is True
    assert not (root / "Movies" / "Test Movie.mkv").is_symlink()
    assert files_left(root) == {
        "Movies/Test Movie.mkv": "new", "Downloads/Old/Test Movie.mkv": "old, only copy",
    }


@needs_symlinks
async def test_a_link_never_replaces_the_file_it_leads_to(root):
    movie = write_file(root / "Movies" / "Test Movie.mkv", "only copy")
    link = root / "Downloads" / "Test Movie.mkv"
    link.parent.mkdir()
    link.symlink_to(movie)

    result = await media_manager.move_file_overwrite(str(link), str(root / "Movies"))

    assert result == {"error": "already_in_folder"}
    assert not movie.is_symlink()
    assert movie.read_text() == "only copy"


@needs_symlinks
@pytest.mark.parametrize("apart", [False, True], ids=["one volume", "two volumes"])
@pytest.mark.parametrize("relative", [False, True], ids=["absolute", "relative"])
async def test_a_moved_link_still_leads_to_its_file(root, monkeypatch, relative, apart):
    movie = write_file(root / "Downloads" / "Test Movie.mkv", "only copy")
    link = root / "Movies" / "Test Movie.mkv"
    link.symlink_to(Path("..", "Downloads", "Test Movie.mkv") if relative else movie)
    (root / "Series" / "Deeper").mkdir(parents=True)

    def between_volumes(rename):
        def checked(src, dst):
            if apart and Path(src) == link:
                raise OSError(errno.EXDEV, "Invalid cross-device link")
            return rename(src, dst)
        return checked

    wrap_renames(monkeypatch, between_volumes)
    result = await media_manager.move_file(str(link), str(root / "Series" / "Deeper"))

    moved = root / "Series" / "Deeper" / "Test Movie.mkv"
    assert result["success"] is True
    assert moved.is_symlink() and moved.samefile(movie)
    assert os.listdir(root / "Series" / "Deeper") == ["Test Movie.mkv"]
    assert not os.path.lexists(link)
    assert movie.read_text() == "only copy"
