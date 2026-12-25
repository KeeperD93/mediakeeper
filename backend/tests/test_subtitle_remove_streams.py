"""Removing embedded tracks: only the chosen ones leave, or the file stays as it was.

FFmpeg and ffprobe are mocked — no real binaries are spawned. Each test reads
what is left on the disk.
"""
import asyncio
import json
import os
import shutil
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from _remux_fakes import TRACKS, read_tracks, remux_bench, shown

from services import opensubtitles
from services.opensubtitles import _remux as remux_mod
from services.opensubtitles import remove as remove_mod


@pytest.fixture
def bench(monkeypatch, tmp_path):
    return remux_bench(monkeypatch, tmp_path)


@contextmanager
def _found_together(monkeypatch):
    """Each removal looks for its file on a thread of its own: both have it before either goes on."""
    find, both = remove_mod._resolve_remove_target, asyncio.Barrier(2)

    async def and_wait(db, item_id):
        target = await find(db, item_id)
        await both.wait()
        return target

    with monkeypatch.context() as patched:
        patched.setattr(remove_mod, "_resolve_remove_target", and_wait)
        yield


def _without(*indices: int) -> list[str]:
    return [track for index, track in enumerate(TRACKS) if index not in indices]


async def test_every_chosen_track_leaves_in_one_remux(bench):
    result = await bench.remove(1, 2, 5)

    # One command: a second one would count the tracks of the file already cut.
    assert bench.state.binaries == ["ffprobe", "ffmpeg", "ffprobe"]
    assert read_tracks(bench.movie) == _without(1, 2, 5) == ["video", "audio fre", "subtitle eng"]
    # The original stays beside the file, and the answer names it without its folder.
    [rollback] = bench.rollbacks
    assert read_tracks(rollback) == TRACKS
    assert result == {
        "success": True,
        "removed_count": 3,
        "backup": {"file_name": rollback.name, "kept_days": 30},
    }
    assert str(bench.movie.parent) not in json.dumps(result)
    assert len(bench.state.refresh_calls) == 1
    assert sorted(c.name for c in bench.movie.parent.iterdir()) == sorted(["movie.mkv", rollback.name])


async def test_a_second_removal_from_the_first_list_is_refused(bench):
    """Every track after the removed one took another number: German is now the first audio."""
    assert (await bench.remove(1))["success"] is True

    assert await bench.remove(2) == {"error": "file_changed"}
    assert read_tracks(bench.movie) == _without(1)

    # From a list read again, the same track leaves.
    now = read_tracks(bench.movie)
    listed = shown(now.index("audio ger"), tracks=now)
    assert (await bench.remove(streams=listed, size=bench.movie.stat().st_size))["success"] is True
    assert read_tracks(bench.movie) == _without(1, 2)


@pytest.mark.parametrize("track", [
    {"index": 1, "type": "audio", "language": "fre", "title": ""},
    {"index": 1, "type": "subtitle", "language": "eng", "title": ""},
    {"index": 1, "type": "audio", "language": "eng", "title": "Commentary"},
    {"index": 5, "type": "subtitle", "language": "fre", "title": ""},
    {"index": 9, "type": "audio", "language": "eng", "title": ""},
    {"index": 1, "type": "audio", "language": "slk", "title": ""},
])
async def test_a_number_that_is_not_the_track_shown_is_refused(bench, track):
    assert await bench.remove(streams=[*shown(3), track]) == {"error": "stream_changed"}

    assert bench.state.binaries == ["ffprobe"]
    bench.assert_only(TRACKS)


@pytest.mark.parametrize("held, language", [
    ("fre", "fr"), ("fre", "fra"), ("fre", "FRE"), ("fre", "fr-CA"), ("slo", "sk"), ("slk", "slo"), ("per", "fas"),
])
async def test_a_language_may_be_spelled_otherwise(bench, held, language):
    """The media server and ffprobe do not always write a language the same way."""
    bench.movie.write_text(f"video\naudio eng\nsubtitle {held} Full")
    bench.read_again()
    track = {"index": 2, "type": "subtitle", "language": language, "title": " Full "}

    result = await bench.remove(streams=[track], size=bench.movie.stat().st_size)

    assert result["success"] is True
    assert read_tracks(bench.movie) == ["video", "audio eng"]


@pytest.mark.parametrize("held, shown_title, leaves", [
    ("CC", "", True), ("cc", "", True), ("Commentary", "", False), ("", "CC", False), ("CC", "Full", False),
])
async def test_only_the_title_cc_may_go_unlisted(bench, held, shown_title, leaves):
    """The media server lists that one track without its title."""
    bench.movie.write_text(f"video\naudio eng\nsubtitle eng {held}".rstrip())
    bench.read_again()
    track = {"index": 2, "type": "subtitle", "language": "eng", "title": shown_title}

    result = await bench.remove(streams=[track], size=bench.movie.stat().st_size)

    assert result.get("error") == (None if leaves else "stream_changed")


@pytest.mark.parametrize("language", ["?", "und", ""])
async def test_a_track_without_a_language_can_leave(monkeypatch, tmp_path, language):
    bench = remux_bench(monkeypatch, tmp_path)
    bench.movie.write_text("video\naudio\naudio eng")
    bench.read_again()

    result = await bench.remove(
        streams=[{"index": 1, "type": "audio", "language": language, "title": ""}],
        size=bench.movie.stat().st_size,
    )

    assert result["success"] is True
    assert read_tracks(bench.movie) == ["video", "audio eng"]


async def test_a_version_arrived_meanwhile_is_not_overwritten(bench):
    bench.state.during_ffmpeg = lambda: bench.movie.write_text("video\naudio jpn")

    assert await bench.remove(1) == {"error": "file_changed"}

    bench.assert_only(["video", "audio jpn"])


async def test_a_version_of_the_same_size_and_date_is_not_overwritten(bench, tmp_path):
    """Put there with its own date kept: only the file itself tells it is another one."""
    dates = bench.movie.stat().st_atime_ns, bench.movie.stat().st_mtime_ns
    other = tmp_path / "other.mkv"
    other.write_bytes(bench.movie.read_bytes().replace(b"fre", b"jpn"))
    os.utime(other, ns=dates)
    content = read_tracks(other)
    bench.state.during_ffmpeg = lambda: other.replace(bench.movie)

    assert await bench.remove(1) == {"error": "file_changed"}

    assert bench.movie.stat().st_size == bench.size
    bench.assert_only(content)


async def test_a_version_arrived_while_the_tracks_were_read(authed_client, bench):
    """The screen shows the tracks of the old file: its size must not be that of the new one."""
    bench.state.also_probed = lambda answer, remuxed: bench.movie.write_text("video\naudio jpn\naudio kor")

    listed = (await authed_client.get("/api/subtitles/existing/item-1")).json()
    bench.state.also_probed = lambda answer, remuxed: None
    bench.read_again()

    assert [t["language"] for t in listed["audio_streams"]] == ["eng", "ger", "fre"]
    assert await bench.remove(1, size=listed["file_size"]) == {"error": "file_changed"}
    bench.assert_only(["video", "audio jpn", "audio kor"])


async def test_a_file_moved_away_meanwhile_does_not_come_back(bench, tmp_path):
    elsewhere = tmp_path / "moved.mkv"
    bench.state.during_ffmpeg = lambda: bench.movie.rename(elsewhere)

    assert await bench.remove(1) == {"error": "file_changed"}

    assert list(bench.movie.parent.iterdir()) == []
    assert read_tracks(elsewhere) == TRACKS


async def test_a_track_lost_on_the_way_cancels_the_removal(bench, monkeypatch):
    """ffmpeg reports a success but its file misses one more track than asked."""
    copy_without = remux_mod.copy_without

    async def lossy_copy(source, dropped, output, flags):
        await copy_without(source, [*dropped, 3], output, flags)

    monkeypatch.setattr(remux_mod, "copy_without", lossy_copy)

    assert await bench.remove(1) == {"error": "remux_incomplete"}

    bench.assert_only(TRACKS)


async def test_two_removals_at_once_on_one_file(bench, monkeypatch):
    with _found_together(monkeypatch):
        async with asyncio.timeout(5):  # a removal that never ends must fail here, not freeze the run
            results = await asyncio.gather(bench.remove(1), bench.remove(2))

    [taken] = [n for n, result in enumerate(results, start=1) if result.get("success")]
    assert results[2 - taken] == {"error": "file_busy"}
    assert read_tracks(bench.movie) == _without(taken)
    # The refusal did not leave the file marked as busy.
    assert await bench.remove(3 - taken) == {"error": "file_changed"}


@pytest.mark.parametrize("tool", ["ffmpeg", "ffprobe"])
async def test_a_failed_tool_leaves_the_file_as_it_was(bench, caplog, tool):
    stderr = b"Conversion failed: codec error\n" * 20 + b"signature: deadbeef-1234567890abcdef\n"
    setattr(bench.state, f"{tool}_rc", 1)
    setattr(bench.state, f"{tool}_stderr", stderr)

    with caplog.at_level("ERROR", logger="mediakeeper.opensubtitles"):
        assert await bench.remove(1) == {"error": f"{tool}_failed"}

    # The answer stays short, the log keeps the whole message of the tool.
    assert "signature: deadbeef-1234567890abcdef" in caplog.text
    bench.assert_only(TRACKS)


@pytest.mark.parametrize("tool", ["ffmpeg", "ffprobe"])
async def test_a_tool_that_hangs_is_killed_and_leaves_the_file_as_it_was(bench, tool):
    bench.state.times_out = tool

    assert await bench.remove(1) == {"error": f"{tool}_timeout"}

    assert bench.state.procs[tool].kill_called is True
    assert bench.state.procs[tool].wait_called is True
    bench.assert_only(TRACKS)


async def test_an_output_that_cannot_be_read_is_not_kept(bench):
    def break_ffprobe():
        bench.state.ffprobe_rc = 1

    bench.state.during_ffmpeg = break_ffprobe

    assert await bench.remove(1) == {"error": "ffprobe_failed"}

    assert bench.state.binaries == ["ffprobe", "ffmpeg", "ffprobe"]
    bench.assert_only(TRACKS)


async def test_without_a_copy_aside_ffmpeg_never_runs(bench, monkeypatch):
    def disk_full(src, dst, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(shutil, "copy2", disk_full)

    assert await bench.remove(1) == {"error": "backup_failed"}

    assert "ffmpeg" not in bench.state.binaries
    bench.assert_only(TRACKS)


async def test_a_replacement_refused_by_the_system_leaves_the_file_as_it_was(bench, monkeypatch):
    def refused(src, dst):
        raise PermissionError("read-only folder")

    monkeypatch.setattr(remux_mod.os, "replace", refused)

    assert await bench.remove(1) == {"error": "replace_failed"}

    bench.assert_only(TRACKS)


async def test_a_disk_too_small_is_refused_before_any_copy(bench, monkeypatch):
    monkeypatch.setattr(remux_mod.shutil, "disk_usage", lambda _path: SimpleNamespace(free=128))

    assert await bench.remove(1) == {"error": "insufficient_disk_space"}
    assert bench.state.commands == []
    bench.assert_only(TRACKS)

    monkeypatch.setattr(remux_mod.shutil, "disk_usage", lambda _path: SimpleNamespace(free=1 << 30))
    assert (await bench.remove(1))["success"] is True


async def test_the_screens_give_back_what_they_were_shown(authed_client, bench):
    """From the list of tracks to the removal, through the API."""
    listed = (await authed_client.get("/api/subtitles/existing/item-1")).json()
    chosen = [t for t in listed["audio_streams"] if t["language"] in ("eng", "ger")]

    response = await authed_client.post("/api/subtitles/batch-remove-streams", json={"operations": [{
        "item_id": "item-1",
        "file_size": listed["file_size"],
        "streams": [{key: t[key] for key in ("index", "type", "language", "title")} for t in chosen],
    }]})

    [result] = response.json()["results"]
    assert result["success"] is True
    assert read_tracks(bench.movie) == _without(1, 2)


async def test_several_files_give_one_result_each(authed_client, bench, monkeypatch):
    """Two entries of the library on one file, whichever comes first: the other cannot use its numbers."""
    operations = [
        {"item_id": item_id, "file_size": bench.size, "streams": shown(index)}
        for item_id, index in (("item-1", 1), ("item-2", 2))
    ]

    with _found_together(monkeypatch):
        response = await authed_client.post(
            "/api/subtitles/batch-remove-streams", json={"operations": operations},
        )

    results = response.json()["results"]
    assert [result["item_id"] for result in results] == ["item-1", "item-2"]
    [taken] = [n for n, result in enumerate(results, start=1) if result.get("success")]
    assert results[taken - 1]["backup"]["file_name"] == bench.rollbacks[0].name
    assert results[2 - taken]["error"] == "file_busy"
    assert read_tracks(bench.movie) == _without(taken)


async def test_a_removal_says_what_it_was_shown(authed_client, bench):
    """A page older than this check names a number only: nothing is removed."""
    track = shown(1)[0]
    for streams in ([], [{"index": 1}], [track | {"type": "video"}], [track | {"index": -1}]):
        operation = {"item_id": "item-1", "file_size": bench.size, "streams": streams}
        response = await authed_client.post(
            "/api/subtitles/batch-remove-streams", json={"operations": [operation]},
        )
        assert response.status_code == 422
    bench.assert_only(TRACKS)


async def test_the_track_search_gives_what_the_removal_checks(monkeypatch, bench):
    """The size and the title written in the file, not the media server's own label."""
    from _subtitle_fakes import _FakeResponse

    class Client:
        async def get(self, url, params=None, headers=None, timeout=None):
            return _FakeResponse(200, {"TotalRecordCount": 1, "Items": [{
                "Id": "item-1", "Name": "Test Movie", "Type": "Movie",
                "MediaSources": [{"Path": "/media/Films/movie.mkv", "Size": bench.size, "MediaStreams": [
                    {"Index": 1, "Type": "Audio", "Language": "eng", "DisplayTitle": "English (AAC stereo)"},
                    {"Index": 5, "Type": "Subtitle", "Language": "fre", "Title": "Full"},
                ]}],
            }]})

    monkeypatch.setattr("services.opensubtitles.scan.get_internal_client", lambda: Client())

    [found] = (await opensubtitles.search_streams_in_library(AsyncMock(), "e"))["items"]

    assert [(t["title"], t["track_title"]) for t in found["matching_streams"]] == [
        ("English (AAC stereo)", ""), ("Full", "Full"),
    ]
    streams = [
        {"index": t["index"], "type": t["type"], "language": t["language"], "title": t["track_title"]}
        for t in found["matching_streams"]
    ]
    assert (await bench.remove(streams=streams, size=found["file_size"]))["success"] is True
    assert read_tracks(bench.movie) == _without(1, 5)
