"""The name a file should bear: a model filled in, then the changes asked of every name."""
import time

import pytest

from constants.media_names import MOVIE_MODEL, SERIES_MODEL
from services.media_names import (
    Case,
    Changes,
    Rule,
    Values,
    fill_model,
    is_safe_expression,
    season_folder_name,
    write_name,
)

EPISODE = Values(title="Test Show", year=2005, season=1, episodes=(7, 7), name="The Key")


@pytest.mark.parametrize(("model", "values", "name"), [
    (SERIES_MODEL, EPISODE, "Test Show - S01E07 - The Key"),
    (SERIES_MODEL, EPISODE._replace(episodes=(1, 2), name="One + Two"), "Test Show - S01E01-E02 - One + Two"),
    (SERIES_MODEL, EPISODE._replace(episodes=(100, 100)), "Test Show - S01E100 - The Key"),
    (SERIES_MODEL, EPISODE._replace(season=0), "Test Show - S00E07 - The Key"),
    ("{title} ({year}) {season}x{episode} {name}", EPISODE, "Test Show (2005) 01x07 The Key"),
    ("{title} - {season}x{episode}", EPISODE._replace(episodes=(1, 2)), "Test Show - 01x01-02"),
    ("S{season}E{episode} - {name} {audio}", EPISODE._replace(audio="VOSTFR"), "S01E07 - The Key VOSTFR"),
    ("{title} [{date}] {name}", EPISODE._replace(date="2005-03-26"), "Test Show [2005-03-26] The Key"),
    (MOVIE_MODEL, Values(title="Test Movie", year=2019), "Test Movie (2019)"),
    ("{title} ({year}) [{quality}]", Values(title="Test Movie", year=2019, quality="4K"), "Test Movie (2019) [4K]"),
    # What is not known takes the signs around it away.
    (MOVIE_MODEL, Values(title="Test Movie"), "Test Movie"),
    ("{title} ({year}) [{quality}] {audio}", Values(title="Test Movie", year=2019), "Test Movie (2019)"),
    (SERIES_MODEL, EPISODE._replace(name=""), "Test Show - S01E07"),
    ("{quality} - {title}", Values(title="Test Movie"), "Test Movie"),
    # A sign of the title is not one of the model, and a word nobody knows stays as typed.
    (MOVIE_MODEL, Values(title="(500) Test Days", year=2009), "(500) Test Days (2009)"),
    (MOVIE_MODEL, Values(title="Test - {year}", year=2009), "Test - {year} (2009)"),
    ("{title} {team}", Values(title="Test Movie"), "Test Movie {team}"),
])
def test_a_model_is_filled_in(model, values, name):
    assert fill_model(model, values) == name


def test_the_numbers_of_a_long_series_can_take_three_figures():
    assert fill_model(SERIES_MODEL, EPISODE, digits=3) == "Test Show - S01E007 - The Key"


@pytest.mark.parametrize(("language", "number", "name"), [
    ("fr-FR", 1, "Saison 01"), ("en-US", 12, "Season 12"), ("de-DE", 3, "Staffel 03"), ("xx-XX", 1, "Season 01"),
    ("fr-FR", 0, "Saison 00"),
])
def test_the_folder_of_a_season_is_named_in_the_language_of_the_titles(language, number, name):
    assert season_folder_name(number, language) == name


@pytest.mark.parametrize(("name", "changes", "written"), [
    ("Test Show - S01E01", Changes(find="Test", replace="Other"), "Other Show - S01E01"),
    ("Test HDLight", Changes(rules=(Rule("HDLight", "1080p"),)), "Test 1080p"),
    ("Test.FRENCH.Movie", Changes(rules=(Rule(r"\.FRENCH\.", ".", is_expression=True),)), "Test.Movie"),
    ("Test french", Changes(rules=(Rule("FRENCH", "FR", is_expression=True),)), "Test FR"),
    ("Test Movie", Changes(rules=(Rule("Movie", "Film", is_on=False),)), "Test Movie"),
    # An expression saved long ago that cannot be read changes nothing.
    ("Test (Movie", Changes(rules=(Rule("(", "", is_expression=True),)), "Test (Movie"),
    # Nor does one that could hang the server, whoever wrote it.
    ("Test aaa", Changes(rules=(Rule("(a+)+$", "b", is_expression=True),)), "Test aaa"),
    # Nor one that names a group it has not.
    ("Test Movie", Changes(rules=(Rule("Movie", r"\2", is_expression=True),)), "Test Movie"),
    ("Test, The", Changes(rules=(Rule(r"^(.+), (.+)$", r"\2 \1", is_expression=True),)), "The Test"),
    ("Test.Movie_One", Changes(spaces=True), "Test Movie One"),
    ("Test Movie", Changes(case=Case.UPPER), "TEST MOVIE"),
    ("Test MOVIE", Changes(case=Case.LOWER), "test movie"),
    ("the l'école du test-show s01e02", Changes(case=Case.TITLE), "The L'École Du Test-Show S01E02"),
    # The same signs as when a file is renamed by hand.
    ("Test: The Movie?", Changes(), "Test - The Movie"),
    ("One, Two / Three", Changes(), "One, Two Three"),
    ("One/Two", Changes(), "One Two"),
])
def test_the_changes_asked_of_every_name(name, changes, written):
    assert write_name(name, ".mkv", changes) == f"{written}.mkv"


@pytest.mark.parametrize("name", ["", "  ", "...", "???", "/"])
def test_a_name_with_nothing_left_is_none_at_all(name):
    assert write_name(name, ".mkv", Changes()) is None


def test_a_name_too_long_for_the_disk_is_cut_between_two_words():
    written = write_name("Épisode " * 60, ".fr.srt", Changes())
    assert written.endswith("Épisode.fr.srt")
    assert len(written.encode()) <= 255


@pytest.mark.parametrize(("expression", "is_safe"), [
    (r"\.FRENCH\.", True), (r"\s{2,}", True), (r"[-_. ]+$", True), (r"(?i)x26[45]", True), (r"^(.+?) - (.+?) - (.+?)$", True),
    (r"\b(?:2160p|1080p|720p|480p|x264|x265|HEVC|HDR|SDR|AAC|AC3|DTS|MULTi|VFF|VFQ|VOSTFR)\b", True),
    (r"(?:\.| ?- ?)(?:FR|EN)(?:CH)?\b", True),
    # Between brackets, a repeat is a sign like another.
    (r"(?:[+*]-)+", True),
    ("(", False), ("", False), ("a" * 300, False),
    # Made, or by mistake able, to take for ever on a name that does not fit.
    ("(a+)+$", False), ("(a|a)*b", False), ("((a+))+b", False), ("([a-z]+[0-9]*)*x", False), ("(a{1,9}){1,9}b", False),
    (".*.*.*.*.*x", False), ("a?" * 20 + "a" * 20 + "b", False), ("(a?a?)+b", False), ("(a|a)" * 20 + "b", False),
])
def test_an_expression_that_could_hang_the_server_is_refused(expression, is_safe):
    assert is_safe_expression(expression) is is_safe


@pytest.mark.parametrize("expression", [
    ".*.*.*x", "a*a*a?a?a?a?b", "a*" + "a?" * 8 + "b", "a?" * 12 + "b", "(a|a)" * 12 + "b", "(a|a|a|a)" * 4 + "b",
])
def test_the_slowest_expressions_allowed_stay_quick(expression):
    assert is_safe_expression(expression)
    start = time.process_time()
    write_name("a" * 2000, "", Changes(rules=(Rule(expression, "", is_expression=True),)))
    assert time.process_time() - start < 3


def test_replacements_that_lengthen_each_other_stay_in_bounds():
    """Each could make the name a hundred times longer than the one before."""
    written = write_name("a", ".mkv", Changes(rules=(Rule("a", "a" * 100),) * 20))
    assert written == "a" * 251 + ".mkv"
