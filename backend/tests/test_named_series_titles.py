"""What the title of an episode says of it, whatever the source and the language it was written in."""
import pytest

from services.portal.named_series._said import anybodys, said_by


@pytest.mark.parametrize("title", [
    None, "", "???", "Episode 5", "Épisode 5", "Folge 5", "5. Bölüm", "第5話", "第五話", "Part One", "Part II", "Deuxième partie", "Zweiter Teil",
    "Chapter Two", "Pilot", "Test Series (2)", "Test Series S01E05", "test series - 1x05", "1984", "The 5th", "Une première",
])
def test_a_title_any_series_can_have_says_nothing(title):
    assert not said_by(title, "Test Series").tells


@pytest.mark.parametrize(("one", "other"), [
    ("The Harbour & the Storm", "Harbour, the storm…"), ("L'Été", "L’ete"), ("The Island (1)", "The Island - 1"), ("The Island, 2nd", "Island Two"),
    ("The Island II", "The Island (2)"), ("Test Series: The Island", "The Island"), ("S01E05 - The Island", "The Island"), ("嵐の夜 第２", "嵐の夜第二"),
])
def test_one_title_written_by_two_sources_is_one(one, other):
    said = said_by(one, "Test Series")
    assert said.tells
    assert said == said_by(other, "Test Series")


@pytest.mark.parametrize(("one", "other"), [
    ("The Island (1)", "The Island"), ("The Island (1)", "The Island (2)"), ("The Island, part one", "The Island, part two"), ("The Harbour", "Le Port"), ("港の朝", "嵐の夜"),
])
def test_two_titles_are_two(one, other):
    assert said_by(one, "Test Series") != said_by(other, "Test Series")


def test_a_title_that_only_changes_its_number_is_anybodys():
    """In a language no list knows as well. One at two places was numbered anew."""
    titles = ["Эпизод 1", "Эпизод 2", "Auditions 1", "Auditions 2", "The Storm", "The Trap", "Homecoming", "Homecoming", "Again", "Again", "Again"]
    assert anybodys((place, said_by(title, "Test Series")) for place, title in enumerate(titles)) == {"эпизод", "auditions", "again"}
