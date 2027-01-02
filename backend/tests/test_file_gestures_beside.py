"""Which files go with a video: those that are its own, and none of a neighbour."""
import os

import pytest

from services.file_gestures._beside import files_beside, told_name
from tests._media_helpers import needs_symlinks


def _told(folder, video: str, *others: str) -> tuple[set[str], set[str], set[str]]:
    for name in (video, *others):
        (folder / name).write_text("")
    own, shared, left = files_beside([folder / video])[folder / video]
    return {path.name for path in own}, {path.name for path, _ in shared}, {path.name for path in left}


@pytest.mark.parametrize("name", [
    "Movie.srt", "Movie.fr.srt", "Movie.pt-BR.forced.ass", "Movie.idx", "Movie.sub", "Movie.nfo", "Movie.jpg",
    "Movie-poster.jpg", "Movie-fanart1.webp", "Movie-thumb.PNG", "Movie-trailer.mp4", "Movie-deletedscene2.mkv", "Movie.sample.mkv",
    "Movie-interview.mkv", "Movie-short.mkv", "Movie-scene.mkv", "Movie-deleted.mkv", "Movie-other.mkv",
])
def test_what_is_its_own(tmp_path, name):
    assert _told(tmp_path, "Movie.mkv", name) == ({name}, set(), set())


@pytest.mark.parametrize("name", ["Movie.sup", "Movie.fr.ac3", "Movie.fr.[Team].ass", "Movie-320-10.bif", "Movie (1).srt", "Movie.fr.nfo", "Movie_back.jpg"])
def test_what_starts_with_its_name_and_says_no_more_is_named(tmp_path, name):
    assert _told(tmp_path, "Movie.mkv", name) == (set(), set(), {name})


@pytest.mark.parametrize("name", ["Movies.fr.srt", "Another.srt", "folder.jpg", "movie.nfo.txt", "tvshow.nfo", "Movieland-poster.jpg", "Movieland-trailer.mkv", "Movie.trailer.mkv"])
def test_what_is_of_something_else_is_not_told(tmp_path, name):
    assert _told(tmp_path, "Movie.mkv", name) == (set(), set(), set())


def test_the_files_of_a_neighbour_of_a_longer_name_are_his(tmp_path):
    others = ("Movie-2.mkv", "Movie-2.jpg", "Movie-2.fr.srt", "Movie-2.sup", "Movie.fr.srt")
    assert _told(tmp_path, "Movie.mkv", *others) == ({"Movie.fr.srt"}, set(), set())
    assert _told(tmp_path, "Movie-2.mkv", *others) == ({"Movie-2.jpg", "Movie-2.fr.srt"}, set(), {"Movie-2.sup"})


def test_what_two_versions_claim_is_shared(tmp_path):
    (tmp_path / "Movie.avi").write_text("")
    assert _told(tmp_path, "Movie.mkv", "Movie.fr.srt", "Movie.nfo") == (set(), {"Movie.fr.srt", "Movie.nfo"}, set())


def test_a_folder_of_this_name_is_not_a_file(tmp_path):
    (tmp_path / "Movie.srt").mkdir()
    assert _told(tmp_path, "Movie.mkv") == (set(), set(), set())


@needs_symlinks
def test_a_link_belongs_to_another_folder(tmp_path):
    (tmp_path / "elsewhere.srt").write_text("")
    os.symlink(tmp_path / "elsewhere.srt", tmp_path / "Movie.srt")
    assert _told(tmp_path, "Movie.mkv") == (set(), set(), {"Movie.srt"})


@needs_symlinks
def test_a_link_that_leads_nowhere_stops_nothing(tmp_path):
    for name in ("Movie.mkv", "Movie.fr.srt"):
        (tmp_path / name).write_text("")
    os.symlink(tmp_path / "Movie.en.srt", tmp_path / "Movie.en.srt")
    own, _, left = files_beside([tmp_path / "Movie.mkv"])[tmp_path / "Movie.mkv"]
    assert ([path.name for path in own], left) == (["Movie.fr.srt"], [])


@needs_symlinks
def test_in_a_library_of_links_the_subtitle_of_a_video_is_one_too(tmp_path):
    (tmp_path / "store").mkdir()
    for name in ("Movie.mkv", "Movie.fr.srt"):
        (tmp_path / "store" / name).write_text("")
        os.symlink(tmp_path / "store" / name, tmp_path / name)
    (tmp_path / "Movie.nfo").write_text("")
    own, _, left = files_beside([tmp_path / "Movie.mkv"])[tmp_path / "Movie.mkv"]
    assert ({path.name for path in own}, left) == ({"Movie.fr.srt", "Movie.nfo"}, [])


def test_an_extra_of_no_video_is_a_video_like_any_other(tmp_path):
    assert _told(tmp_path, "the-trailer.mkv", "the-trailer.fr.srt") == ({"the-trailer.fr.srt"}, set(), set())


def test_a_name_that_is_no_text_stays_and_is_told_as_far_as_it_can_be(tmp_path):
    video = tmp_path / "Movie.mkv"
    video.write_text("")
    try:
        (tmp_path / "Movie.\udce9.srt").write_text("")
    except (OSError, UnicodeError):
        pytest.skip("this disk takes no such name")
    own, _, left = files_beside([video])[video]
    assert (own, [told_name(path) for path in left]) == ([], ["Movie.?.srt"])


def test_the_subtitle_of_an_extra_goes_where_the_extra_does(tmp_path):
    others = {"Movie-interview.mkv", "Movie-interview.fr.srt", "Movie.fr.srt"}
    assert _told(tmp_path, "Movie.mkv", *others) == (others, set(), set())
