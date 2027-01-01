"""The file a media server path stands for, when both name their folders differently."""
import os
from pathlib import Path

import pytest

from services.emby.paths import path_names
from services.opensubtitles.paths import _resolve_local_path
from tests._media_helpers import link_folder, needs_symlinks

SIZE = 7


def _library(tmp_path: Path, *files: str, size: int = SIZE) -> None:
    for name in files:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"0" * size)


@pytest.mark.parametrize("order", [("films", "films4k"), ("films4k", "films")])
async def test_the_library_named_by_the_media_server_is_the_one_read(tmp_path, order):
    """The same film, twice: whichever library is looked at first, the 4K one is the 4K one."""
    for library in order:
        _library(tmp_path, f"{library}/Test Movie (2020)/Test Movie (2020).mkv", size=len(library))
    roots = [tmp_path / library for library in order]

    resolved = await _resolve_local_path(
        None, "/data/films4k/Test Movie (2020)/Test Movie (2020).mkv", roots=roots, size=len("films4k"),
    )

    assert Path(resolved).relative_to(tmp_path).parts[0] == "films4k"


async def test_a_same_file_name_elsewhere_does_not_win(tmp_path):
    _library(tmp_path, "films/E01.mkv", "series/Test Show/Season 01/E01.mkv")

    resolved = await _resolve_local_path(
        None, "/tv/Test Show/Season 01/E01.mkv", roots=[tmp_path / "films", tmp_path / "series"], size=SIZE,
    )

    assert Path(resolved).relative_to(tmp_path).parts == ("series", "Test Show", "Season 01", "E01.mkv")


async def test_two_files_as_close_as_each_other_are_both_refused(tmp_path):
    _library(tmp_path, "disk1/Test Movie/movie.mkv", "disk2/Test Movie/movie.mkv")
    roots = [tmp_path / "disk1", tmp_path / "disk2"]

    assert await _resolve_local_path(None, "/films/Test Movie/movie.mkv", roots=roots, size=SIZE) == ""


@pytest.mark.parametrize(("size", "found"), [(3, "disk1"), (5, "disk2"), (4, None), (9, None), (0, None)])
async def test_the_size_tells_apart_the_closest_files_and_no_other(tmp_path, size, found):
    """``downloads`` holds what the library no longer does: a subtitle beside it would be lost."""
    _library(tmp_path, "disk1/Test Movie/movie.mkv", "disk2/Test Movie/movie.mkv", "downloads/movie.mkv")
    for folder, length in (("disk1/Test Movie", 3), ("disk2/Test Movie", 5), ("downloads", 9)):
        (tmp_path / folder / "movie.mkv").write_bytes(b"0" * length)
    roots = [tmp_path / name for name in ("disk1", "disk2", "downloads")]

    resolved = await _resolve_local_path(None, "/films/Test Movie/movie.mkv", roots=roots, size=size)

    assert (Path(resolved).relative_to(tmp_path).parts[0] if resolved else None) == found


async def test_an_empty_file_is_not_that_of_a_size_nobody_says(tmp_path):
    _library(tmp_path, "films/Test Movie/movie.mkv")
    (tmp_path / "films/Test Movie/movie.mkv").write_bytes(b"")

    assert await _resolve_local_path(None, "/data/films/Test Movie/movie.mkv", roots=[tmp_path / "films"], size=0) == ""


async def test_one_file_seen_from_two_roots_is_one_file(tmp_path):
    _library(tmp_path, "media/films/Test Movie/movie.mkv")
    roots = [tmp_path / "media", tmp_path / "media" / "films"]

    resolved = await _resolve_local_path(None, "/data/films/Test Movie/movie.mkv", roots=roots, size=SIZE)

    assert Path(resolved) == (tmp_path / "media/films/Test Movie/movie.mkv").resolve()


async def test_two_shares_that_hold_the_same_folders_are_told_apart(tmp_path):
    """The media server runs on Windows, this one does not: a share is a name of the path too."""
    _library(tmp_path, "films/Test Movie/movie.mkv", size=SIZE + 1)
    _library(tmp_path, "films4k/Test Movie/movie.mkv")
    roots = [tmp_path / "films", tmp_path / "films4k"]

    resolved = await _resolve_local_path(None, r"\\server\films4k\Test Movie\movie.mkv", roots=roots, size=SIZE)

    assert Path(resolved) == (tmp_path / "films4k/Test Movie/movie.mkv").resolve()


@pytest.mark.parametrize("named", [
    r"D:\films\Test Movie\movie.mkv", "D:/films/Test Movie/movie.mkv", r"\\server\films\Test Movie\movie.mkv",
    "//server/films/Test Movie/movie.mkv", "/data/films/Test Movie/movie.mkv",
])
def test_a_path_is_cut_into_names_on_any_system(named):
    assert path_names(named)[-3:] == ("films", "Test Movie", "movie.mkv")


def test_a_backslash_is_a_letter_as_any_other_where_folders_are_told_by_a_slash():
    assert path_names(r"/data/films/AC\DC/movie.mkv")[-2:] == (r"AC\DC", "movie.mkv")


async def test_a_path_that_climbs_leads_nowhere(tmp_path):
    _library(tmp_path, "media/films/movie.mkv", "secret/movie.mkv")

    climbs = "/data/films/../../secret/movie.mkv"
    assert await _resolve_local_path(None, climbs, roots=[tmp_path / "media/films"], size=SIZE) == ""


async def test_a_linked_folder_leads_to_the_file(tmp_path):
    _library(tmp_path, "disk/Test Movie/movie.mkv")
    (tmp_path / "media").mkdir()
    link_folder(tmp_path / "media" / "films", tmp_path / "disk")

    roots = [tmp_path / "media", tmp_path / "disk"]
    resolved = await _resolve_local_path(None, "/data/films/Test Movie/movie.mkv", roots=roots, size=SIZE)

    assert Path(resolved) == (tmp_path / "disk/Test Movie/movie.mkv").resolve()


@pytest.mark.parametrize("named", ["the same way", "otherwise"])
@needs_symlinks
async def test_a_linked_file_is_given_as_itself(tmp_path, named):
    """Its subtitles are beside the link, where the media server looks for them."""
    _library(tmp_path, "store/abcdef.mkv")
    link = tmp_path / "films" / "Test Movie" / "movie.mkv"
    link.parent.mkdir(parents=True)
    link.symlink_to(tmp_path / "store" / "abcdef.mkv")

    path = str(link) if named == "the same way" else "/data/films/Test Movie/movie.mkv"
    resolved = await _resolve_local_path(None, path, roots=[tmp_path / "films", tmp_path / "store"], size=SIZE)

    assert Path(resolved) == link.parent.resolve() / "movie.mkv"


async def test_a_file_played_as_a_link_is_given_as_itself(tmp_path, monkeypatch):
    """The same, on a system that refuses links."""
    _library(tmp_path, "store/abcdef.mkv", "films/Test Movie/movie.mkv")
    link, original = tmp_path / "films/Test Movie/movie.mkv", tmp_path / "store/abcdef.mkv"
    resolve = Path.resolve
    monkeypatch.setattr(Path, "resolve", lambda self, strict=False: resolve(original if self == link else self, strict))

    roots = [tmp_path / "films", tmp_path / "store"]
    resolved = await _resolve_local_path(None, "/data/films/Test Movie/movie.mkv", roots=roots, size=SIZE)

    assert Path(resolved) == link


@pytest.mark.parametrize("roots", [("films", "movies"), ("movies", "films")])
async def test_two_hard_links_are_one_file(tmp_path, roots):
    """As the torrent client and the library often share a file: neither is a copy of the other."""
    _library(tmp_path, "films/Test Movie/movie.mkv")
    (tmp_path / "movies" / "Test Movie").mkdir(parents=True)
    os.link(tmp_path / "films/Test Movie/movie.mkv", tmp_path / "movies/Test Movie/movie.mkv")

    resolved = await _resolve_local_path(
        None, "/data/movies/Test Movie/movie.mkv", roots=[tmp_path / root for root in roots], size=SIZE,
    )

    assert Path(resolved).relative_to(tmp_path).parts[0] in roots


async def test_a_copy_that_bears_the_name_of_the_library_is_a_doubt(tmp_path):
    """The library has another name here, and a copy of it on another disk the one the media server gives."""
    _library(tmp_path, "films/Test Movie/movie.mkv", "disk2/movies/Test Movie/movie.mkv")
    roots = [tmp_path / "films", tmp_path / "disk2" / "movies"]
    for root in roots:
        (root / "Test Movie" / "movie.mkv").write_bytes(b"000")

    assert await _resolve_local_path(None, "/data/movies/Test Movie/movie.mkv", roots=roots, size=3) == ""
