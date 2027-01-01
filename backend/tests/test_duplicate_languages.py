"""Duplicates screen: a language heard in one copy alone, and another cut of the film, never go unsaid."""
from __future__ import annotations

from pathlib import Path

import pytest
from _duplicates_bench import copy, media_server_items, movie, shown, titles
from _media_helpers import single_media_root

from services.duplicate_versions import languages_of, read_cuts


@pytest.fixture
def media(monkeypatch, tmp_path) -> Path:
    return single_media_root(monkeypatch, tmp_path)


async def _delete(client, target: dict, *kept: dict, **told) -> dict:
    response = await client.post("/api/duplicates/delete", json={"copies": [{**target, "kept": list(kept), **told}]})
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
    assert await _delete(authed_client, shown(both, audio=["fre"]), other, despite_languages=True) == {"success": True}
    assert [path.exists() for path in (french, english, both)] == [False, True, False]


async def test_a_track_without_a_language_may_be_any(authed_client, media):
    first, second = copy(media, "A"), copy(media, "B")

    assert await _delete(authed_client, shown(first), shown(second, audio=["eng"])) == {"error": "language_lost"}
    assert await _delete(authed_client, shown(first), shown(second)) == {"success": True}


async def test_a_page_that_says_nothing_of_the_languages_deletes_nothing(authed_client, media):
    """Opened before an update, it could not warn of any."""
    first, second = copy(media, "A"), copy(media, "B")
    former = {"path": str(first), "kept": [{"path": str(second)}]}

    response = await authed_client.post("/api/duplicates/delete", json={"copies": [former]})

    assert response.status_code == 422
    assert first.exists()


@pytest.mark.parametrize(("name", "cuts"), [
    ("Test Movie (Theatrical Cut).mkv", {"theatrical"}),
    ("Test.Movie.Version.Cinéma.mkv", {"theatrical"}),
    ("Test.Movie.EXTENDED.1080p.mkv", {"extended"}),
    ("Test Movie [Version longue].mkv", {"extended"}),
    ("Test Movie - Director's Cut.mkv", {"director"}),
    ("Test Movie - Director’s Cut.mkv", {"director"}),
    ("Test.Movie.DIRECTORS.CUT.mkv", {"director"}),
    ("Test Movie Extended Director's Cut.mkv", {"extended", "director"}),
    ("Test.Movie.Final.Cut.mkv", {"final"}),
    ("Test.Movie.Unrated.mkv", {"uncut"}),
    ("Test Movie Special Edition.mkv", {"special"}),
    ("Test Movie (2000) 1080p.mkv", set()),
    ("Overextended.mkv", set()),
])
def test_the_cut_a_name_announces(name, cuts):
    assert read_cuts(name) == cuts


@pytest.mark.parametrize("other", ["Test Movie Theatrical.mkv", "Test Movie.mkv"])
async def test_two_cuts_of_one_length_are_no_copies(authed_client, media, monkeypatch, other):
    longer, usual = copy(media, "A", name="Test Movie Extended.mkv"), copy(media, "B", name=other)
    media_server_items(monkeypatch, [movie(1, longer, minutes=125), movie(2, usual, minutes=120)])

    [title] = await titles(authed_client)
    assert ([source["version"] for source in title["sources"]], title["differs_by"]) == ([0, 1], "cut")

    assert await _delete(authed_client, shown(usual), shown(longer)) == {"error": "different_version"}
    assert usual.exists()
