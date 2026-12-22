"""Subtitle files beside a video: each one belongs to a single film."""
import unicodedata
from pathlib import Path

import pytest

from services.opensubtitles._external import scan_external_subtitles


def _folder(tmp_path: Path, *names: str) -> Path:
    for name in names:
        (tmp_path / name).write_text(name, encoding="utf-8")
    return tmp_path


def _own(folder: Path, video: str) -> list[str]:
    return sorted(s["title"] for s in scan_external_subtitles(str(folder / video)))


def test_the_subtitle_of_the_sequel_is_not_offered_under_the_first_film(tmp_path):
    folder = _folder(
        tmp_path, "Test Movie.mkv", "Test Movie 2.mkv", "Test Movie.fr.srt", "Test Movie 2.fr.srt", "Test Movie 2.srt",
    )

    assert _own(folder, "Test Movie.mkv") == ["Test Movie.fr.srt"]
    assert _own(folder, "Test Movie 2.mkv") == ["Test Movie 2.fr.srt", "Test Movie 2.srt"]


@pytest.mark.parametrize("video, sequel", [
    ("Test Movie.mkv", "Test Movie 2.fr.srt"),
    ("Test.Movie.mkv", "Test.Movie.2.fr.srt"),
    ("Test Movie.mkv", "Test Movie Returns.fr.srt"),
    ("Test Movie.mkv", "Test Movie - Part 2.fr.srt"),
    ("Test.Movie.mkv", "Test.Movie.2019.fr.srt"),
    ("Test.Movie.mkv", "Test.Movie.II.fr.srt"),
    ("Test Movie.mkv", "Test Movie It.srt"),
    ("Test Movie.mkv", "Test Movies.fr.srt"),
    ("Test Show S01E01.mkv", "Test Show S01E010.fr.srt"),
    ("Test Show S01E01.mkv", "Test Show S01E01-E02.fr.srt"),
])
def test_another_title_is_left_out_even_without_its_video(tmp_path, video, sequel):
    assert _own(_folder(tmp_path, video, sequel), video) == []


@pytest.mark.parametrize("marks, language, forced", [
    ("", "?", False),
    (".fr", "fr", False),
    (".FRE", "fre", False),
    (".french", "french", False),
    (".fr.forced", "fr", True),
    (".forced.fr", "fr", True),
    (".en.sdh", "en", False),
    (".eng.cc.default", "eng", False),
    (".pt-BR", "pt", False),
    (".es-419", "es", False),
    (".zh-Hans", "zh", False),
    (".fr.2", "fr", False),
    (".eng.track3", "eng", False),
    ("_fr", "fr", False),
    (" [fr]", "fr", False),
    (" (Forced)", "?", True),
    (".VOSTFR", "vostfr", False),
    (".TRUEFRENCH", "truefrench", False),
    (".Français", "français", False),
    (unicodedata.normalize("NFD", ".Français"), "français", False),
    (".fr.Forcés", "fr", True),
    ("_track3_[fre]", "fre", False),
])
def test_a_true_series_of_marks_belongs_to_the_film(tmp_path, marks, language, forced):
    folder = _folder(tmp_path, "Test Movie.mkv", f"Test Movie{marks}.srt")

    [subtitle] = scan_external_subtitles(str(folder / "Test Movie.mkv"))

    assert (subtitle["language"], subtitle["is_forced"]) == (language, forced)
    assert Path(subtitle["path"]).read_text(encoding="utf-8") == f"Test Movie{marks}.srt"


def test_a_video_that_fits_better_takes_it(tmp_path):
    """Here the marks would do: the name of the other video is the longer one."""
    folder = _folder(tmp_path, "Test.Movie.mkv", "Test.Movie.It.mkv", "Test.Movie.It.srt", "Test.Movie.fr.srt")

    assert _own(folder, "Test.Movie.mkv") == ["Test.Movie.fr.srt"]
    assert _own(folder, "Test.Movie.It.mkv") == ["Test.Movie.It.srt"]


def test_only_a_video_can_take_it(tmp_path):
    folder = _folder(tmp_path, "Test.Movie.mkv", "Test.Movie.fr.nfo", "Test.Movie.fr.srt", "Test.Movie.fr.txt")

    assert _own(folder, "Test.Movie.mkv") == ["Test.Movie.fr.srt"]


def test_a_film_whose_title_says_forced_has_no_forced_subtitle(tmp_path):
    folder = _folder(tmp_path, "Forced Movie.mkv", "Forced Movie.fr.srt")

    [subtitle] = scan_external_subtitles(str(folder / "Forced Movie.mkv"))

    assert subtitle["is_forced"] is False


def test_a_folder_that_cannot_be_read_lists_nothing(tmp_path):
    assert scan_external_subtitles(str(tmp_path / "gone" / "movie.mkv")) == []
