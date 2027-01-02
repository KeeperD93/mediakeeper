"""Duplicates screen: files that are not copies of each other, or not whole."""
from __future__ import annotations

import asyncio
import os
import threading
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from _duplicates_bench import (
    LONG_AGO,
    copy,
    delete,
    leaving,
    link_folder,
    listed,
    media_root,
    media_server_items,
    movie,
    shown,
    titles,
)

from services import duplicate_whole, duplicates
from services.duplicate_versions import read_episodes


@pytest.fixture
def media(monkeypatch, tmp_path) -> Path:
    return media_root(monkeypatch, tmp_path)


def _episode(*paths, first=1, last=None, minutes=0) -> dict:
    return movie(1, *paths, minutes=minutes) | {
        "Name": "Pilot", "SeriesName": "Test Show", "Type": "Episode",
        "ParentIndexNumber": 1, "IndexNumber": first, "IndexNumberEnd": last,
    }


async def _versions(client) -> tuple[list[int], str | None]:
    """The programme each file of the only title is given, and what tells them apart."""
    [title] = await titles(client, "?force=true")
    return [source["version"] for source in title["sources"]], title["differs_by"]


@pytest.mark.parametrize("name, episodes", [
    ("Test Show - S01E01.mkv", "S01E01"),
    ("test.show.s01.e01.1080p.mkv", "S01E01"),
    ("Test Show - S01E01-E02.mkv", "S01E01-E02"),
    ("Test.Show.S01E01E02.mkv", "S01E01-E02"),
    ("Test.Show.S01E01-S01E03.mkv", "S01E01-E03"),
    ("Test.Show.S01E01-02.mkv", "S01E01-E02"),
    ("Test.Show.S01E01-720p.mkv", "S01E01"),
    ("Test.Show.S01E01-10bit.mkv", "S01E01"),
    ("Test Show 1x01-1x02.mkv", "S01E01-E02"),
    ("Test Show - Episode 12.mkv", "E12"),
    ("Test Show E12a.mkv", "E12"),
    ("Test Show - Épisode 05.mkv", "E05"),
    ("Test Movie 1920x1080.mkv", None),
    ("Test.Movie.1080p.DDP5.1x264-GRP.mkv", None),
    ("Test.Movie.2160p.DDP5.1x265-GRP.mkv", None),
    ("Test-E 2008.mkv", None),
    ("Test Movie E5.1.mkv", None),
])
def test_the_episodes_a_name_announces(name, episodes):
    assert read_episodes(name) == episodes or str(read_episodes(name)) == episodes


async def test_a_double_episode_is_no_copy_of_its_first_one(authed_client, media, monkeypatch):
    """Deleting the file of episodes 1 and 2 because episode 1 exists alone loses episode 2."""
    single = copy(media, "S1", name="Test Show - S01E01.mkv")
    again = copy(media, "S1", name="Test Show - S01E01 720p.mkv")
    double = copy(media, "S1", name="Test Show - S01E01-E02.mkv")
    media_server_items(monkeypatch, [_episode(single, double, again)])

    # Listed all the same, with what each name announces.
    assert await _versions(authed_client) == ([0, 1, 0], "episodes")
    [title] = await titles(authed_client)
    assert [source["episodes"] for source in title["sources"]] == ["S01E01", "S01E01-E02", "S01E01"]

    assert await delete(authed_client, double, single, again) == {"error": "different_version"}
    assert await delete(authed_client, single, double) == {"error": "different_version"}
    assert double.exists() and single.exists()

    # By hand, once told so.
    assert await delete(authed_client, double, single, despite_difference=True) == {"success": True}


async def test_a_double_episode_only_the_media_server_knows_of(authed_client, media, monkeypatch):
    single, double = copy(media, "A", name="pilot.mkv"), copy(media, "B", name="pilot.mkv")
    media_server_items(monkeypatch, [_episode(single), _episode(double, last=2)])

    assert await _versions(authed_client) == ([0, 1], "episodes")


async def test_another_length_is_another_version(authed_client, media, monkeypatch):
    paths = [copy(media, folder) for folder in "ABCD"]
    lengths = (0, 100, 104, 130)  # unknown, PAL speed-up, longer cut
    media_server_items(monkeypatch, [movie(i, p, minutes=m) for i, (p, m) in enumerate(zip(paths, lengths, strict=True))])

    # The unknown one could be either: no rule may choose.
    assert await _versions(authed_client) == ([2, 0, 0, 1], "duration")

    response = await authed_client.post("/api/duplicates/delete", json={"for_good": True, "copies": [
        leaving(paths[3], duration_s=7800, kept=[shown(paths[1], duration_s=6000)]),
    ]})
    assert response.json() == {"results": [{"error": "different_version"}]}
    assert paths[3].exists()


async def test_two_films_known_by_name_alone(authed_client, media, monkeypatch):
    """Neither identified nor dated by the media server: only their lengths can say it is one film."""
    paths = [copy(media, folder, name="Holidays.mkv") for folder in ("Sea", "Mountain")]

    def unknown(minutes):
        return [movie(i, p, minutes=m) | {"ProviderIds": {}} for i, (p, m) in enumerate(zip(paths, minutes, strict=True))]

    media_server_items(monkeypatch, unknown((0, 0)))
    assert await _versions(authed_client) == ([0, 1], "identity")
    media_server_items(monkeypatch, unknown((90, 91)))
    assert await _versions(authed_client) == ([0, 0], None)


@pytest.mark.parametrize("listed_as", [
    {"Name": "Été"},
    {"Type": "Episode", "SeriesName": "Été", "ProductionYear": 2000, "ParentIndexNumber": 1, "IndexNumber": 1},
], ids=["film", "episode"])
async def test_a_title_known_by_its_name_is_one_however_its_accents_are_written(authed_client, media, monkeypatch, listed_as):
    """A Mac keeps an accent apart from its letter."""
    paths = [copy(media, folder) for folder in "AB"]

    def spelt(minutes):
        return [
            movie(form, path, minutes=minutes) | {"ProviderIds": {}} | {
                field: unicodedata.normalize(form, value) if isinstance(value, str) else value
                for field, value in listed_as.items()
            }
            for form, path in zip(("NFC", "NFD"), paths, strict=True)
        ]

    media_server_items(monkeypatch, spelt(90))
    assert await _versions(authed_client) == ([0, 0], None)
    # A film of a bare name still needs its length.
    media_server_items(monkeypatch, spelt(0))
    assert await _versions(authed_client) == (([0, 1], "identity") if "Name" in listed_as else ([0, 0], None))


async def test_a_file_of_two_titles_is_marked_and_kept(authed_client, media, monkeypatch):
    first, both, last = (copy(media, folder, folder * n) for folder, n in (("A", 1), ("B", 2), ("C", 3)))
    link_folder(media / "Link", both.parent)  # the second title reaches it by another path
    linked = media / "Link" / both.name
    media_server_items(monkeypatch, [movie(1, first, both), movie(2, linked, last, tmdb="678")])

    marks = [{Path(s["path"]).parent.name: s["shared"] for s in title["sources"]} for title in await titles(authed_client)]
    assert marks == [{"A": False, "B": True}, {"Link": True, "C": False}]

    response = await authed_client.post("/api/duplicates/delete", json={"for_good": True, "copies": [
        leaving(first, both), leaving(both, last),
    ]})
    assert response.json() == {"results": [{"success": True}, {"error": "kept_elsewhere"}]}
    assert both.exists()


async def test_the_only_file_of_another_title_is_marked_too(authed_client, media, monkeypatch):
    """That title has no copies and is not listed: nothing else would say that it loses its film."""
    first, both = copy(media, "A"), copy(media, "B")
    media_server_items(monkeypatch, [movie(1, first, both), movie(2, both, tmdb="678")])

    [title] = await titles(authed_client)

    assert [source["shared"] for source in title["sources"]] == [False, True]


async def test_two_exact_copies_of_one_title_are_not_the_file_of_two(authed_client, media, monkeypatch):
    item = movie(1, copy(media, "A"), copy(media, "B"), minutes=90)
    for source in item["MediaSources"]:
        source["Size"] = 7_000
    media_server_items(monkeypatch, [item])

    [title] = await titles(authed_client)

    assert [source["shared"] for source in title["sources"]] == [False, False]


@pytest.mark.parametrize("sizes", [(9_000, 7_000), (0, 0)], ids=["sizes", "lengths alone"])
async def test_the_only_file_of_another_title_is_marked_by_another_way_too(authed_client, media, monkeypatch, sizes):
    """One title lists it on its disk, the other through the pool of disks."""
    first, both = copy(media, "A"), copy(media, "B")
    (media / "Pool").mkdir()
    link_folder(media / "Pool" / "B", media / "B")
    items = [movie(1, first, media / "Pool" / "B" / both.name), movie(2, both, tmdb="678")]
    for item in items:
        for source in item["MediaSources"]:
            is_both = "B" in source["Path"].removeprefix(str(media))
            source.update(Size=sizes[is_both], RunTimeTicks=(90 + is_both) * 60 * 10**7)
    media_server_items(monkeypatch, items)

    [title] = await titles(authed_client)

    assert [source["shared"] for source in title["sources"]] == [False, True]


async def test_the_version_that_stays_has_the_size_shown(authed_client, media):
    """A copy cut short keeps its name, not its size."""
    whole, cut_short = copy(media, "A", "x" * 5000), copy(media, "B", "x")

    assert await delete(authed_client, whole, cut_short, kept_size=5000) == {"error": "copy_changed"}
    assert whole.exists()
    # A size the media server does not know forbids nothing by itself, but the
    # disk still tells a stub from a film.
    assert await delete(authed_client, whole, cut_short) == {"error": "copy_not_verified"}
    assert await delete(authed_client, whole, copy(media, "C", "x" * 50)) == {"success": True}


async def test_a_version_being_written_does_not_count_yet(authed_client, media):
    movie_file, arriving = copy(media, "A"), copy(media, "B")
    os.utime(arriving, None)

    assert await delete(authed_client, movie_file, arriving) == {"error": "copy_recent"}
    assert movie_file.exists()

    earlier = time.time() - duplicate_whole.RECENT_WRITE_S - 5
    os.utime(arriving, (earlier, earlier))
    assert await delete(authed_client, movie_file, arriving) == {"success": True}


@pytest.mark.parametrize("name", ["poster.jpg", "Test Movie.nfo", ".Test Movie.rollback-0123456789ab.mkv", "Test Movie.strm"])
async def test_only_a_video_can_be_the_version_that_stays(authed_client, media, name):
    """The hidden copy a track removal keeps is deleted after a month."""
    movie_file, other = copy(media, "A"), copy(media, "B", name=name)

    assert await delete(authed_client, movie_file, other) == {"error": "no_other_copy"}
    assert movie_file.exists()


async def test_one_file_through_two_mounts_dated_differently(authed_client, media, monkeypatch):
    """Two mounts of one share: the same number and size, a date rounded to the second."""
    first, second = copy(media, "A", "x" * 9), copy(media, "B", "x" * 9)
    real_stat = Path.stat

    def stat(self, **kwargs):
        info = real_stat(self, **kwargs)
        if self.name != first.name:
            return info
        values = list(info)
        values[1] = 42  # st_ino
        return os.stat_result(values, {"st_mtime_ns": LONG_AGO * 10**9 + (self.parent.name == "B") * 456_789_000})

    with monkeypatch.context() as patch:
        patch.setattr(Path, "stat", stat)
        assert await delete(authed_client, first, second) == {"error": "no_other_copy"}
    assert first.exists()


async def test_two_volumes_may_give_the_same_number(authed_client, media, monkeypatch):
    """Two files are not one for sharing a number: each volume counts its own."""
    first, second = copy(media, "A", "x" * 9), copy(media, "B", "x" * 90)
    real_stat = Path.stat

    def stat(self, **kwargs):
        info = real_stat(self, **kwargs)
        return os.stat_result([info[0], 42, *info[2:]], {"st_mtime_ns": info.st_mtime_ns})

    media_server_items(monkeypatch, [movie(1, first, second)])
    with monkeypatch.context() as patch:
        patch.setattr(Path, "stat", stat)
        assert await listed(authed_client) == [[str(first), str(second)]]
        assert await delete(authed_client, first, second) == {"success": True}


async def test_an_ignored_title_stays_ignored_when_a_copy_is_out_of_sight(authed_client, media, monkeypatch):
    paths = [copy(media, folder) for folder in "ABC"]
    media_server_items(monkeypatch, [movie(1, *paths)])
    [title] = await titles(authed_client)
    await authed_client.post("/api/duplicates/ignored/add", json={"keys": [f"{title['id']}_{title['copies']}"]})

    paths[2].unlink()
    [title] = await titles(authed_client, "?force=true")
    assert (len(title["sources"]), title["copies"]) == (2, 3)
    assert (await authed_client.get("/api/duplicates/count")).json()["count"] == 0

    # A copy the media server had not named before brings the title back.
    media_server_items(monkeypatch, [movie(1, *paths, copy(media, "D"))])
    await titles(authed_client, "?force=true")
    assert (await authed_client.get("/api/duplicates/count")).json()["count"] == 1


async def test_a_silent_volume_does_not_freeze_the_server(authed_client, media, monkeypatch):
    """Every poll of the menu reads the disk: a dead volume must not take all the threads."""
    first, second = copy(media, "A"), copy(media, "B")
    media_server_items(monkeypatch, [movie(1, first, second)])
    volume_back = threading.Event()
    real_stat = Path.stat

    def stat(self, **kwargs):
        if self.name == first.name:
            volume_back.wait(20)
        return real_stat(self, **kwargs)

    monkeypatch.setattr(duplicates, "DISK_TIMEOUT_S", 0.2)
    # As many threads as a small server gives to everything else.
    asyncio.get_running_loop().set_default_executor(ThreadPoolExecutor(max_workers=4))
    try:
        with monkeypatch.context() as patch:
            patch.setattr(Path, "stat", stat)
            async with asyncio.timeout(10):
                polls = await asyncio.gather(*(listed(authed_client, "?force=true") for _ in range(8)))
                refused = await delete(authed_client, first, second)
                await asyncio.to_thread(lambda: None)
    finally:
        volume_back.set()

    # The titles are still named, and nothing goes without a look at the disk.
    assert polls == [[[str(first), str(second)]]] * 8
    assert refused == {"error": "copy_not_verified"}
    assert first.exists()
