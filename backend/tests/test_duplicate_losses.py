"""Duplicates screen: a stub, one half of a film or another programme never stands for what leaves."""
from __future__ import annotations

from pathlib import Path

import pytest
from _duplicates_bench import copy, delete, media_server_items, movie, titles
from _media_helpers import single_media_root

from services.duplicate_versions import read_parts, sort_versions, why_not_copies


@pytest.fixture
def media(monkeypatch, tmp_path) -> Path:
    return single_media_root(monkeypatch, tmp_path)


@pytest.mark.parametrize("known", [True, False], ids=["size known", "size unknown"])
@pytest.mark.parametrize("leaving", ["a file", "a disc folder"])
async def test_a_stub_is_never_the_version_that_stays(authed_client, media, leaving, known):
    """The media server may have scanned an aborted copy, and tell its true size."""
    if leaving == "a file":
        whole = copy(media, "A", "x" * 6000)
    else:
        for number in range(3):
            copy(media, "Disc/BDMV/STREAM", "x" * 2000, name=f"0000{number}.m2ts")
        whole = media / "Disc"
    stub, small = copy(media, "B", "x" * 29), copy(media, "C", "x" * 30)

    assert await delete(authed_client, whole, stub, kept_size=29 * known) == {"error": "copy_not_verified"}
    assert whole.exists()
    assert await delete(authed_client, whole, small, kept_size=30 * known) == {"success": True}


async def test_a_3d_film_may_be_the_version_that_stays(authed_client, media):
    movie_file, in_3d = copy(media, "A"), copy(media, "B", name="Test Movie.mk3d")

    assert await delete(authed_client, movie_file, in_3d) == {"success": True}


@pytest.mark.parametrize("name, parts", [
    ("Test Movie (2000) CD1.avi", (1,)),
    ("Test.Movie.cd.2.avi", (2,)),
    ("Test Movie Disc 2.iso", (2,)),
    ("Test Movie - Partie 1.mkv", (1,)),
    ("Test.Movie.Part.2.1080p.mkv", (2,)),
    ("Test Movie Pt1.mkv", (1,)),
    ("Test Movie Part 2 CD1.avi", (2, 1)),
    ("Test Show - S01E01a.mkv", (1,)),
    ("Test Show 1x01B 720p.mkv", (2,)),
    ("Test Show E01b.mkv", (2,)),
    # A number, a word or a sound of the name itself.
    ("Test Movie 2.mkv", ()),
    ("Rampart 2.mkv", ()),
    ("Test Movie Part.mkv", ()),
    ("Test.Movie.PT.5.1.mkv", ()),
    ("Test.Movie.PT.1080p.mkv", ()),
    ("Test.Show.S01E01.A.New.Day.mkv", ()),
    ("Test Show S01E01v2.mkv", ()),
    ("Test Movie 1920x1080.mkv", ()),
])
def test_the_parts_a_name_announces(name, parts):
    assert read_parts(name) == parts


@pytest.mark.parametrize("first, second", [
    ("Test Show - S01E01a.mkv", "Test Show - S01E01b.mkv"),
    ("Test Movie (2000) CD1.avi", "Test Movie (2000) CD2.avi"),
    ("Test Movie - Partie 1.mkv", "Test Movie - Partie 2.mkv"),
    ("Test Movie Part 1.mkv", "Test Movie Part 2.mkv"),
    ("Test Movie Pt.1.mkv", "Test Movie Pt.2.mkv"),
])
async def test_two_halves_are_no_copies(authed_client, media, monkeypatch, first, second):
    halves = [copy(media, "Films", name=name) for name in (first, second)]
    media_server_items(monkeypatch, [movie(n, path, minutes=52 + n) for n, path in enumerate(halves)])

    [title] = await titles(authed_client)
    assert ([source["version"] for source in title["sources"]], title["differs_by"]) == ([0, 1], "parts")

    assert await delete(authed_client, *halves) == {"error": "different_version"}
    assert await delete(authed_client, *reversed(halves)) == {"error": "different_version"}
    assert all(half.exists() for half in halves)


def _file(name: str, minutes: int = 0) -> dict:
    return {"name": name, "duration_s": minutes * 60}


@pytest.mark.parametrize("minutes, told_by", [((50, 50), None), ((25, 50), "duration"), ((0, 50), "parts"), ((0, 0), "parts")])
def test_a_part_named_by_one_file_alone(minutes, told_by):
    """In the title of an episode, or one half beside the whole: only their lengths can say."""
    named, bare = _file("Test Show S01E09 - Finale Part 2.mkv", minutes[0]), _file("Test.Show.S01E09.mkv", minutes[1])

    assert why_not_copies(named, bare) == why_not_copies(bare, named) == told_by


def test_a_file_that_may_be_either_half_is_a_copy_of_none():
    sources = [_file("Test Movie.avi", 52), _file("Test Movie CD1.avi", 52), _file("Test Movie CD2.avi", 53)]

    numbered, _ = sort_versions(sources)

    assert len({source["version"] for source in numbered}) == 3


async def test_another_programme_does_not_vouch_for_a_copy_that_is_gone(authed_client, media):
    """The user agreed to lose none: the page named a copy of the same programme."""
    movie_file, other = copy(media, "A", name="Test Show S01E01.mkv"), copy(media, "B", name="Test Show S01E02.mkv")
    gone = media / "C" / "Test Show S01E01.mkv"

    assert await delete(authed_client, movie_file, gone, other, despite_difference=True) == {"error": "no_other_copy"}
    assert movie_file.exists()
    # Told that no copy stays, only another programme.
    assert await delete(authed_client, movie_file, other, despite_difference=True) == {"success": True}
