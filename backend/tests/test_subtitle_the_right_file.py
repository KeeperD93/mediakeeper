"""The same film in two libraries, of which one is not mounted here, and folders named otherwise than by the media server.

Its screen showed the tracks of the other one: a track removed there left the wrong file.
"""
import shutil
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest
from _remux_fakes import TRACKS, read_tracks, remux_bench, shown

from api.subtitles import _search

IN_4K = {
    "Path": "/media4k/Films/movie.mkv", "Size": 900_000_000,
    "MediaStreams": [{"Index": 1, "Type": "Audio", "Codec": "dts", "Language": "eng"}],
}


@pytest.fixture
def bench(monkeypatch, tmp_path):
    """The film in HD, the only one found here."""
    return remux_bench(monkeypatch, tmp_path)


async def _tracks(client) -> dict:
    return (await client.get("/api/subtitles/existing/item-1")).json()


@pytest.mark.parametrize("size", [900_000_000, None])
async def test_the_other_copy_is_neither_shown_nor_touched(authed_client, bench, size):
    bench.source.update(IN_4K, Size=size)

    screen = await _tracks(authed_client)

    # What the media server says of the film asked for, and no file to write beside.
    assert [track["language"] for track in screen["audio_streams"]] == ["eng"]
    assert (screen["file_path"], screen["analysis_source"]) == ("", "emby")
    assert await bench.remove(1) == {"error": "local_file_not_found"}
    assert bench.state.commands == []
    bench.assert_only(TRACKS)


@pytest.mark.parametrize(("said", "answer"), [
    (900_000_000, {"error": "file_changed"}),  # another film is mounted here at the path of that one
    (None, None), (0, None),  # nothing to compare with: the path alone tells
])
async def test_at_the_same_path_a_track_leaves_only_a_file_of_that_size(bench, said, answer):
    bench.source.update(Path=str(bench.movie), Size=said)

    result = await bench.remove(1)

    if answer:
        assert result == answer
        bench.assert_only(TRACKS)
    else:
        assert result["success"] is True


async def test_at_the_same_path_a_second_track_leaves_before_the_media_server_reads_the_film_again(bench):
    bench.source["Path"] = str(bench.movie)
    assert (await bench.remove(1))["success"] is True

    again = shown(1, tracks=read_tracks(bench.movie))
    assert (await bench.remove(streams=again, size=bench.movie.stat().st_size))["success"] is True


async def test_a_film_that_lost_a_track_is_found_before_the_media_server_reads_it_again(authed_client, bench):
    assert (await bench.remove(1))["success"] is True
    assert bench.source["Size"] == bench.size != bench.movie.stat().st_size

    screen = await _tracks(authed_client)

    assert screen["file_path"] == str(bench.movie)
    assert [track["language"] for track in screen["audio_streams"]] == ["ger", "fre"]
    # Twice, then: it still says the first size.
    again = shown(1, tracks=read_tracks(bench.movie))
    assert (await bench.remove(streams=again, size=screen["file_size"]))["success"] is True
    assert [track["language"] for track in (await _tracks(authed_client))["audio_streams"]] == ["fre"]


async def test_the_copy_kept_aside_can_come_back(authed_client, bench):
    """Put back by hand, it has the size of before."""
    assert (await bench.remove(1))["success"] is True
    [kept] = bench.rollbacks
    shutil.move(kept, bench.movie)

    assert (await _tracks(authed_client))["file_size"] == bench.size


async def test_a_film_gone_once_its_track_was_removed_is_no_failure(bench, monkeypatch):
    monkeypatch.setattr("services.opensubtitles.remove.os.path.getsize", Mock(side_effect=FileNotFoundError))

    assert (await bench.remove(1))["success"] is True


async def test_a_search_does_not_take_the_other_copy(authed_client, bench, monkeypatch):
    """Subtitles are searched by the content of the file: those of the other copy are out of step."""
    search = AsyncMock(return_value={"results": []})
    monkeypatch.setattr(_search, "search_subtitles", search)
    monkeypatch.setattr(_search, "compute_file_hash", lambda path: f"content of {Path(path).name}")

    refused = await authed_client.post("/api/subtitles/search", json={"query": "Test Movie", "file_path": IN_4K["Path"]})

    assert (refused.status_code, refused.json()["detail"]) == (400, "local_file_not_found")
    search.assert_not_awaited()

    # The path the screen was given for the file found here.
    screen = await _tracks(authed_client)
    done = await authed_client.post("/api/subtitles/search", json={"query": "Test Movie", "file_path": screen["file_path"]})
    assert done.status_code == 200
    assert search.await_args.kwargs["moviehash"] == "content of movie.mkv"
