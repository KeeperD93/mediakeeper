"""The file a media server path stands for, when both name their folders differently."""
from pathlib import Path

import pytest

from services.opensubtitles.paths import _resolve_local_path


def _library(tmp_path: Path, *files: str) -> None:
    for name in files:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(name)


@pytest.mark.parametrize("order", [("films", "films4k"), ("films4k", "films")])
async def test_the_library_named_by_the_media_server_is_the_one_read(tmp_path, order):
    """The same film, twice: whichever library is looked at first, the 4K one is the 4K one."""
    _library(tmp_path, *(f"{library}/Test Movie (2020)/Test Movie (2020).mkv" for library in order))
    roots = [tmp_path / library for library in order]

    resolved = await _resolve_local_path(
        None, "/data/films4k/Test Movie (2020)/Test Movie (2020).mkv", roots=roots,
    )

    assert Path(resolved).relative_to(tmp_path).parts[0] == "films4k"


async def test_a_same_file_name_elsewhere_does_not_win(tmp_path):
    _library(tmp_path, "films/E01.mkv", "series/Test Show/Season 01/E01.mkv")

    resolved = await _resolve_local_path(
        None, "/tv/Test Show/Season 01/E01.mkv", roots=[tmp_path / "films", tmp_path / "series"],
    )

    assert Path(resolved).relative_to(tmp_path).parts == ("series", "Test Show", "Season 01", "E01.mkv")


async def test_two_files_as_close_as_each_other_are_both_refused(tmp_path):
    _library(tmp_path, "disk1/Test Movie/movie.mkv", "disk2/Test Movie/movie.mkv")
    roots = [tmp_path / "disk1", tmp_path / "disk2"]

    assert await _resolve_local_path(None, "/films/Test Movie/movie.mkv", roots=roots) == ""


async def test_one_file_seen_from_two_roots_is_one_file(tmp_path):
    _library(tmp_path, "media/films/Test Movie/movie.mkv")
    roots = [tmp_path / "media", tmp_path / "media" / "films"]

    resolved = await _resolve_local_path(None, "/data/films/Test Movie/movie.mkv", roots=roots)

    assert Path(resolved) == (tmp_path / "media/films/Test Movie/movie.mkv").resolve()
