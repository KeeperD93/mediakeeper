"""What the name of a file or of a folder tells: season, episodes, title and year."""
import time

import pytest

from services.media_manager import DEFAULT_RELEASE_TAGS
from services.media_names import (
    Told,
    audio_in,
    bare_episodes,
    fill_bare_numbers,
    is_season_folder,
    read_name,
    read_title,
    season_of_folder,
)

DECOMPOSED = "E\u0301pisode"


@pytest.mark.parametrize(("name", "told"), [
    ("Test.Show.S01E07.mkv", (1, 7, 7)),
    ("Test.Show.S01E100.1080p.mkv", (1, 100, 100)),
    ("Test.Show.s21e1015.mkv", (21, 1015, 1015)),
    ("Test.Show.S00E02.mkv", (0, 2, 2)),
    ("Test Show 1x02.mkv", (1, 2, 2)),
    ("1x100 Test.mkv", (1, 100, 100)),
    # Two episodes in one file: the second used to vanish from the new name.
    ("Test.Show.S01E01-E02.mkv", (1, 1, 2)),
    ("Test.Show.S01E01E02.mkv", (1, 1, 2)),
    ("Test Show 1x01-02.mkv", (1, 1, 2)),
    ("Test.Show.S01E01-720p.mkv", (1, 1, 1)),
    ("Episode 1.mkv", (None, 1, 1)),
    ("Episode 10.mkv", (None, 10, 10)),
    ("Test Show - épisode 12 - Title.mkv", (None, 12, 12)),
    (f"Test Show {DECOMPOSED} 12.mkv", (None, 12, 12)),
    ("Test.Show.Ep.07.1080p.mkv", (None, 7, 7)),
    ("Test Show Folge 9.mkv", (None, 9, 9)),
    ("Test Show Capítulo 14.mkv", (None, 14, 14)),
    ("Test Show Episodio 3.mkv", (None, 3, 3)),
    ("Season 2 Episode 7.mkv", (2, 7, 7)),
    # The season alone: its bare number is read with those of its neighbours.
    ("Test Show S2 - 05.mkv", (2, None, None)),
    ("Test Show 2nd Season - 05.mkv", (2, None, None)),
    ("Test Show 2a Temporada - 05.mkv", (2, None, None)),
    ("Test Show 3ra Temporada 05.mkv", (3, None, None)),
    ("Test Show Second Season - 05.mkv", (None, None, None)),
    ("Test Show Season 2.mkv", (None, None, None)),
    ("Show.E101.mkv", (None, 101, 101)),
    ("TestShowE05.mkv", (None, 5, 5)),
    ("ShowE05 Part 2.mkv", (None, 5, 5)),
    ("24 ShowE08.mkv", (None, 8, 8)),
    ("[Show][E08][1080p].mkv", (None, 8, 8)),
    ("Test Show (E09).mkv", (None, 9, 9)),
    ("Test Movie 1920x1080.mkv", (None, None, None)),
    ("Test Movie 2019.mkv", (None, None, None)),
    ("Test Show - 03.mkv", (None, None, None)),
    ("[Group] Test Show - 06 [E9F01234].mkv", (None, None, None)),
    ("Site19 - Title.mkv", (None, None, None)),
    ("Test Step 2.mkv", (None, None, None)),
    ("Test Movie-E 2008.mkv", (None, None, None)),
    ("Title.mkv", (None, None, None)),
    ("", (None, None, None)),
])
def test_the_episodes_a_name_announces(name, told):
    assert read_name(name) == Told(*told)


@pytest.mark.parametrize(("folder", "season"), [
    ("Saison 03 (MULTI)", 3),
    ("Season 10", 10),
    ("Staffel 3", 3),
    ("Temporada 02", 2),
    ("Seizoen 1", 1),
    ("Säsong 03", 3),
    ("Сезон 2", 2),
    ("シーズン2", 2),
    ("S02", 2),
    ("Test.Show.S03.1080p", 3),
    ("Test Show Saison 4 FRENCH", 4),
    ("Test Show S05E01-E10", 5),
    ("2nd Season", 2),
    ("Test Show 3e saison", 3),
    ("2ème saison", 2),
    ("4. Staffel", 4),
    ("Test.Show.3.Season.2", 2),
    ("Friday the 13th Season 2", 2),
    ("Friday.the.13th.Season", None),
    ("La 2e Saison (2001)", None),
    ("Specials", 0),
    ("Spéciaux", 0),
    ("Test Show (2005)", None),
    ("24", None),
    ("The Test Season (2006)", None),
    ("Specials of the Test", None),
    ("", None),
])
def test_the_season_a_folder_is_for(folder, season):
    assert season_of_folder(folder) == season


@pytest.mark.parametrize(("folder", "alone"), [
    ("Saison 03 (MULTI)", True), ("S02", True), ("Specials", True), ("Season 1 - 1080p", True), ("24", False),
    ("Test.Show.S03.1080p", False), ("Test Show", False), ("", False),
])
def test_a_folder_that_names_a_season_and_no_series(folder, alone):
    assert is_season_folder(folder, DEFAULT_RELEASE_TAGS) is alone


@pytest.mark.parametrize(("name", "titles", "year"), [
    ("Test Show S01E02 Title.mkv", ["Test Show"], None),
    ("Test Show Ep 07.mkv", ["Test Show"], None),
    ("Test Show Season 2 1080p", ["Test Show"], None),
    ("Test Show 2nd Season - 05.mkv", ["Test Show"], None),
    ("2e saison", [], None),
    ("Friday the 13th Season 2 - 05.mkv", ["Friday the 13th"], None),
    ("La 2e Saison (2001).mkv", ["La 2e Saison"], 2001),
    ("Test.Show.(2005).S01E02.mkv", ["Test Show"], 2005),
    ("Saison 01 (MULTI)", [], None),
    (f"{DECOMPOSED} 10 Title.mkv", [], None),
    ("05 - Pilot.mkv", ["05 - Pilot"], None),
    # "ep" inside a word, or a season that is part of the title.
    ("Independent Test (1996).mkv", ["Independent Test"], 1996),
    ("Deep Test.mkv", ["Deep Test"], None),
    ("The Test Season (2006).mkv", ["The Test Season"], 2006),
    # The year of the film is the last one, and never what a name starts with.
    ("Dune.1984.1080p.mkv", ["Dune"], 1984),
    ("1917.2019.1080p.mkv", ["1917"], 2019),
    ("2012 (2009).mkv", ["2012"], 2009),
    ("1917.mkv", ["1917"], None),
    ("Test.Woman.1984.2020.mkv", ["Test Woman 1984"], 2020),
    ("Blade.Test.2049.2017.MULTi.mkv", ["Blade Test 2049"], 2017),
    ("Blade.Test.2049.1080p.mkv", ["Blade Test 2049"], None),
    ("Test Movie 1920x1080.mkv", ["Test Movie"], None),
    # A digit of the title stays, one of the sound does not come with it.
    ("Ocean's 8.mkv", ["Ocean's 8"], None),
    ("9.1080p.mkv", ["9"], None),
    ("4K Test.mkv", ["4K Test"], None),
    ("Test Movie 2 1080p DTS 5.1.mkv", ["Test Movie 2"], None),
    # A word to ignore can be the title: both are worth a search, the whole one first.
    ("The.Pack.1080p.mkv", ["The Pack", "The"], None),
    ("The.Pack.2015.1080p.mkv", ["The Pack"], 2015),
    ("Test Movie MULTi FRENCH 1080p x264-GROUP.mkv", ["Test Movie MULTi FRENCH", "Test Movie"], None),
    ("[Group] Test Show - 06 [E9F01234].mkv", ["Test Show - 06"], None),
    # The end of a folder name is no extension.
    ("Mr. Robot", ["Mr Robot"], None),
    ("", [], None),
])
def test_the_title_and_the_year_of_a_name(name, titles, year):
    found = read_title(name, DEFAULT_RELEASE_TAGS, this_year=2027)
    assert (found.titles, found.year) == (titles, year)


def test_a_word_to_ignore_that_is_no_expression_is_read_as_it_is():
    found = read_title("Test Movie TEAM(X 1080p.mkv", ["TEAM(X", "1080p"], this_year=2027)
    assert found.titles[-1] == "Test Movie"


IN_SEASON = range(1, 25).__contains__


@pytest.mark.parametrize(("names", "episodes"), [
    (["05 - The Trap Part 1.mkv", "06 - The Trap Part 2.mkv"], [5, 6]),
    (["07 - Room 9.mkv", "08 - 12 Angry Men.mkv"], [7, 8]),
    (["02. Part 1.mkv", "03. Part 2.mkv"], [2, 3]),
    (["05.mkv", "06.mkv"], [5, 6]),
    (["[Group] Test Show - 03 [1080p].mkv", "[Group] Test Show - 10 [1080p].mkv"], [3, 10]),
    (["Test Show - 03 - Title.mkv", "Test Show - 04 - Other 7.mkv"], [3, 4]),
    (["9-1-1 - 05.mkv", "9-1-1 - 06.mkv"], [5, 6]),
    (["24 - 01.mkv", "24 - 02.mkv"], [1, 2]),
    (["1899 - 01.mkv"], [1]),
    (["Test Show 04.mkv", "Test Show 05.mkv"], [4, 5]),
    (["13 Test Reasons 01 1080p.mkv", "13 Test Reasons 02 1080p.mkv"], None),
    (["1.02 Beta.mkv", "1.03 Gamma.mkv"], None),
    (["24.04.Title.mkv", "24.05.Title.mkv"], None),
    (["Test Show - 25.mkv", "Test Show - 26.mkv"], None),  # numbered since the first season
    (["Test Show - 03.mkv", "Title.mkv"], None),
    (["Alpha - 03.mkv", "Beta - 04.mkv"], None),
    (["Test Show 2019.mkv"], None),
    (["Test Show 1080p DTS 5.1.mkv"], None),
    ([], None),
])
def test_the_episodes_a_selection_tells_with_bare_numbers(names, episodes):
    bare = bare_episodes(names, IN_SEASON)
    assert (bare and bare.numbers) == episodes


def test_bare_numbers_complete_the_files_that_say_nothing_season_by_season():
    names = ["Show.S01E04.mkv", "05 - A.mkv", "06 - B.mkv", "03 - C.mkv"]
    told = [Told(1, 4, 4), Told(1, None, None), Told(1, None, None), Told(2, None, None)]

    filled, alone = fill_bare_numbers(told, names, lambda season, number: number <= 10)

    assert filled == [Told(1, 4, 4), Told(1, 5, 5), Told(1, 6, 6), Told(2, 3, 3)]
    # No other file of its season confirms that one.
    assert alone == {3}


@pytest.mark.parametrize("part", ["s", "1x", "(", "[", "2019 ", "- ", "e1"])
def test_a_name_made_to_slow_the_reading_down_does_not(part):
    # As long as a path can be. The time is that of the reading alone, whatever else the machine does.
    name = part * (4096 // len(part))
    start = time.process_time()
    read_name(name)
    season_of_folder(name)
    read_title(name, DEFAULT_RELEASE_TAGS, this_year=2027)
    bare_episodes([name], IN_SEASON)
    assert time.process_time() - start < 1


@pytest.mark.parametrize(("name", "audio"), [
    ("Show.S01E01.German.DTS.1080p", "GERMAN"), ("Show.S01E01.German.EAC3.1080p", "GERMAN"), ("Show.S01E01.German.DDP5.1.WEB", "GERMAN"),
    ("Show.S01E01.iTALiAN.AAC.720p", "ITALIAN"), ("Show.S01E01.French.Proper.HDTV", "FRENCH"), ("Show.S01E01.German.HDR10.2160p", "GERMAN"),
    ("Show.S06E15.The.French.Mistake.1080p", ""), ("Show.S01E01.The.German.Website.1080p", ""), ("Show.S06E15.The.French.Mistake.FRENCH.1080p", "FRENCH"),
])
def test_the_language_of_a_release_is_told_from_a_word_of_its_title(name, audio):
    assert audio_in(name) == audio
