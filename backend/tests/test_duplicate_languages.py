"""Duplicates screen: a language heard in one copy alone, and another cut of the film, never go unsaid."""
from __future__ import annotations

import os
import unicodedata
from pathlib import Path

import pytest
from _duplicates_bench import copy, media_root, media_server_items, movie, shown, titles

from services.duplicate_versions import languages_of, read_cuts, read_episodes


@pytest.fixture
def media(monkeypatch, tmp_path) -> Path:
    return media_root(monkeypatch, tmp_path)


async def _delete(client, target: dict, *kept: dict, **told) -> dict:
    copies = [{**target, "title": "Test Movie", "kept": list(kept), **told}]
    response = await client.post("/api/duplicates/delete", json={"copies": copies, "for_good": True})
    assert response.status_code == 200, response.text
    [result] = response.json()["results"]
    return result


async def test_the_list_says_what_each_copy_speaks(authed_client, monkeypatch):
    tracks = [
        {"Type": "Video"}, {"Type": "Audio", "Language": "fra"}, {"Type": "Audio", "Language": "fre"},
        {"Type": "Audio", "Language": "eng"}, {"Type": "Subtitle", "Language": "ger"}, {"Type": "Subtitle"},
    ]
    item = movie(1, "/media/a.mkv", "/media/b.mkv", "/media/c.mkv", audio=(None,))
    item["MediaSources"][0]["MediaStreams"] = tracks
    del item["MediaSources"][2]["MediaStreams"]
    media_server_items(monkeypatch, [item])

    [title] = await titles(authed_client)

    assert [(source["audio"], source["subtitles"]) for source in title["sources"]] == [
        (["eng", "fre"], ["ger", "und"]), (["und"], []), (["und"], []),
    ]


@pytest.mark.parametrize("title", ["Director's Commentary", "Commentaire audio", "Audiodescription", "Kommentar"])
async def test_a_track_that_talks_over_the_film_is_no_language(authed_client, monkeypatch, title):
    item = movie(1, "/media/a.mkv", "/media/b.mkv", audio=("jpn", "eng"))
    item["MediaSources"][0]["MediaStreams"] = [
        {"Type": "Audio", "Language": "jpn", "Title": "Surround 5.1"}, {"Type": "Audio", "Language": "eng", "Title": title},
    ]
    media_server_items(monkeypatch, [item])

    [found] = await titles(authed_client)

    assert [source["audio"] for source in found["sources"]] == [["jpn"], ["eng", "jpn"]]


async def test_of_a_race_the_commentary_is_the_sound(authed_client, monkeypatch):
    item = movie(1, "/media/a.mkv", "/media/b.mkv", audio=("eng",))
    for source, language in zip(item["MediaSources"], ("eng", "fre"), strict=True):
        source["MediaStreams"] = [{"Type": "Audio", "Language": language, "Title": "Commentary"}]
    media_server_items(monkeypatch, [item])

    [found] = await titles(authed_client)

    assert [source["audio"] for source in found["sources"]] == [["eng"], ["fre"]]


@pytest.mark.parametrize(("tracks", "languages"), [
    (["fre", "fra", "fr", "FR", "French"], ["fre"]),
    (["fr-CA", "fre"], ["fr-ca", "fre"]),  # dubbed apart
    (["und", "", None], ["und"]),
])
def test_one_code_per_language(tracks, languages):
    assert languages_of(tracks) == languages


async def test_the_only_copy_in_a_language_stays_until_the_user_is_told(authed_client, media):
    french, english, both = (copy(media, folder) for folder in "ABC")
    target, other = shown(french, audio=["eng", "fre"]), shown(english, audio=["eng"])

    assert await _delete(authed_client, target, other) == {"error": "language_lost"}
    # One that is no longer on the disk speaks no language.
    gone = shown(media / "D" / "Test Movie.mkv", audio=["fre"])
    assert await _delete(authed_client, target, other, gone) == {"error": "language_lost"}
    # To be told of another programme is not to be told of this.
    assert await _delete(authed_client, target, other, despite_difference=True) == {"error": "language_lost"}
    assert french.exists()

    assert await _delete(authed_client, target, other, shown(both, audio=["fre"])) == {"success": True}
    assert await _delete(authed_client, shown(both, audio=["fre"]), other, despite_languages=["fre"]) == {"success": True}
    assert [path.exists() for path in (french, english, both)] == [False, True, False]


async def test_only_the_languages_the_user_was_told_of_go(authed_client, media):
    """The page names French; the version that also spoke Spanish left the disk since."""
    target, other = shown(copy(media, "A"), audio=["eng", "fre", "spa"]), shown(copy(media, "B"), audio=["eng"])
    gone = shown(media / "C" / "Test Movie.mkv", audio=["spa"])

    assert await _delete(authed_client, target, other, gone, despite_languages=["fre"]) == {"error": "language_lost"}
    assert await _delete(authed_client, target, other, despite_languages=["spa", "fre"]) == {"success": True}


@pytest.mark.parametrize(("chosen", "code"), [
    ("gone", "no_other_copy"), ("still arriving", "copy_recent"), ("cut short", "copy_changed"), ("there", None),
])
async def test_a_version_kept_for_its_language_does_not_stand_for_the_one_chosen(authed_client, media, chosen, code):
    """A rule keeps the best copy, and a lesser one that alone speaks a language: two good ones must not go."""
    other, best, lesser = copy(media, "Other", "x" * 50), copy(media, "Best", "x" * 50), copy(media, "Lesser", "x" * 9)
    kept = [shown(best, audio=["fre"], size_bytes=50), shown(lesser, audio=["eng", "fre"], size_bytes=9)]
    if chosen == "gone":
        best.unlink()
    elif chosen == "still arriving":
        os.utime(best)
    elif chosen == "cut short":
        kept[0]["size_bytes"] = 60

    answer = await _delete(authed_client, shown(other, audio=["fre"]), *kept, every_kept=True)

    assert answer == ({"error": code} if code else {"success": True})
    assert other.exists() == bool(code)


async def test_a_track_without_a_language_may_be_any(authed_client, media):
    first, second = copy(media, "A"), copy(media, "B")

    assert await _delete(authed_client, shown(first), shown(second, audio=["eng"])) == {"error": "language_lost"}
    assert await _delete(authed_client, shown(first), shown(second)) == {"success": True}


async def test_a_page_that_says_nothing_of_the_languages_deletes_nothing(authed_client, media):
    """Opened before an update, it could not warn of any."""
    first, second = copy(media, "A"), copy(media, "B")
    former = {"path": str(first), "title": "Test Movie", "kept": [{"path": str(second)}]}

    response = await authed_client.post("/api/duplicates/delete", json={"copies": [former], "for_good": True})

    assert response.status_code == 422
    assert first.exists()


@pytest.mark.parametrize(("name", "cuts"), [
    ("Test Movie (Theatrical Cut).mkv", ["theatrical"]),
    ("Test.Movie.Version.Cinéma.mkv", ["theatrical"]),
    ("Test.Movie.EXTENDED.1080p.mkv", ["extended"]),
    ("Test Movie [Version longue].mkv", ["extended"]),
    ("Test Movie - Director's Cut.mkv", ["director"]),
    ("Test Movie - Director’s Cut.mkv", ["director"]),
    ("Test.Movie.DIRECTORS.CUT.mkv", ["director"]),
    ("Test Movie Extended Director's Cut.mkv", ["director", "extended"]),
    ("Test.Movie.Director.s.Cut.mkv", ["director"]),
    ("Test Movie Director Cut.mkv", ["director"]),
    ("Test Movie - Version intégrale.mkv", ["extended"]),
    ("Test Movie (Édition longue).mkv", ["extended"]),
    ("Test.Movie.Edition.Speciale.mkv", ["special"]),
    ("Test Movie - Producer's Cut.mkv", ["producerscut"]),
    ("Test.Movie.Rogue.Cut.mkv", ["roguecut"]),
    ("Test.Movie.Ultimate.Edition.mkv", ["ultimateedition"]),
    ("Test.Movie.Redux.mkv", ["redux"]),
    ("Test.Movie.3D.HSBS.mkv", ["stereo", "stereo"]),
    ("Test.Movie.H-OU.mkv", ["stereo"]),
    ("Test.Movie.MVC.mkv", ["stereo"]),
    ("Test.Movie.Long.Version.mkv", ["extended"]),
    ("Test.Movie.Cinema.Cut.mkv", ["theatrical"]),
    ("Test 3D (2010) 1080p.mkv", ["stereo"]),
    ("Test 3D (2010) 1080p 3D.mkv", ["stereo", "stereo"]),
    ("Test.Movie.Final.Cut.mkv", ["final"]),
    ("Test.Movie.Unrated.mkv", ["uncut"]),
    ("Test Movie Special Edition.mkv", ["special"]),
    ("Test Movie (2000) 1080p.mkv", []),
    ("Overextended.mkv", []),
])
def test_the_cut_a_name_announces(name, cuts):
    assert read_cuts(name) == cuts


@pytest.mark.parametrize("name", [
    "Test Movie - Version intégrale.mkv", "Test.Movie.Version.Cinéma.mkv", "Test Movie - Version du réalisateur.mkv",
    "Test Movie (Édition spéciale).mkv", "Test Show - Épisode 05.mkv",
])
def test_an_accent_kept_apart_from_its_letter_says_the_same(name):
    """As a Mac, or an archive made on one, writes its names."""
    apart = unicodedata.normalize("NFD", name)

    assert apart != name
    assert (read_cuts(apart), read_episodes(apart)) == (read_cuts(name), read_episodes(name)) != ([], None)


async def test_a_longer_cut_named_on_a_mac_is_no_copy(authed_client, media, monkeypatch):
    usual = copy(media, "A")
    longer = copy(media, "B", name=unicodedata.normalize("NFD", "Test Movie - Version intégrale.mkv"))
    media_server_items(monkeypatch, [movie(1, usual, minutes=120), movie(2, longer, minutes=125)])

    [title] = await titles(authed_client)
    assert title["differs_by"] == "cut"

    assert await _delete(authed_client, shown(longer), shown(usual)) == {"error": "different_version"}
    assert longer.exists()


@pytest.mark.parametrize("other", ["Test Movie Theatrical.mkv", "Test Movie.mkv"])
async def test_two_cuts_of_one_length_are_no_copies(authed_client, media, monkeypatch, other):
    longer, usual = copy(media, "A", name="Test Movie Extended.mkv"), copy(media, "B", name=other)
    media_server_items(monkeypatch, [movie(1, longer, minutes=125), movie(2, usual, minutes=120)])

    [title] = await titles(authed_client)
    assert ([source["version"] for source in title["sources"]], title["differs_by"]) == ([0, 1], "cut")

    assert await _delete(authed_client, shown(usual), shown(longer)) == {"error": "different_version"}
    assert usual.exists()
