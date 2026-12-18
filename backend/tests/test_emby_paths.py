"""The file behind an Emby item: its path, and the name a folder rename keeps."""
import pytest

from services.emby.paths import item_file_name, item_path


def test_the_media_source_carries_the_path_of_what_is_played():
    assert item_path({"MediaSources": [{"Path": "/a/b.mkv"}], "Path": "/other.mkv"}) == "/a/b.mkv"


def test_the_item_answers_when_it_has_no_media_source():
    assert item_path({"Path": "/a/b.mkv"}) == "/a/b.mkv"
    assert item_path({"MediaSources": [{}], "Path": "/a/b.mkv"}) == "/a/b.mkv"
    assert item_path({}) == ""


@pytest.mark.parametrize(("path", "expected"), [
    ("/media/Films/Test Movie/Test.Movie.mkv", "Test.Movie.mkv"),
    ("D:\\Medias\\Series\\Test Series\\S01E01.mkv", "S01E01.mkv"),
    ("/media/Films/Test Movie/", "Test Movie"),
    ("Test.Movie.mkv", "Test.Movie.mkv"),
    ("", ""),
])
def test_only_the_file_itself_is_kept(path, expected):
    """A folder rename changes every part of a path but the last."""
    assert item_file_name({"Path": path}) == expected


def test_an_item_without_any_path_names_no_file():
    assert item_file_name({}) == ""
