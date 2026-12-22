"""What tells one title from another of the same name."""
import pytest

from services.title_evidence import other_year, same_cut, same_file

MINUTE = 600_000_000


@pytest.mark.parametrize(("runtime", "cut", "file"), [
    (120 * MINUTE, True, True),
    (120 * MINUTE + 9_000_000, True, True),
    (118 * MINUTE, True, False),
    (117 * MINUTE, False, False),
    (0, False, False),
    (None, False, False),
])
def test_a_runtime_tells_the_title_then_the_file(runtime, cut, file):
    known = [120 * MINUTE, 200 * MINUTE]
    assert (same_cut(runtime, known), same_file(runtime, known)) == (cut, file)


def test_nothing_is_like_an_unknown_title():
    assert not same_cut(120 * MINUTE, []) and not same_file(120 * MINUTE, [])


@pytest.mark.parametrize(("file_name", "other"), [
    ("Test Movie (1984).mkv", True),
    ("Test.Movie.1984.1080p.mkv", True),
    ("Test Movie (2021).mkv", False),
    ("Test Movie (2022) [1080p].mkv", False),  # released a year later elsewhere
    ("Test Movie 1984 (2021).mkv", False),
    ("Test Movie 1920x1080.mkv", False),
    ("Test Movie.mkv", False),
    ("", False),
    (None, False),
])
def test_the_year_in_a_file_name_speaks_against_another_title(file_name, other):
    assert other_year(file_name, {2021}) is other
    assert not other_year(file_name, set())
