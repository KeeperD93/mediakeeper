"""Safe FFmpeg remux flow: remove_stream / remove_streams_batch.

Source file must never be deleted, overwritten or moved if backup, FFmpeg or
ffprobe fails. FFmpeg and ffprobe are mocked — no real binaries are spawned.
"""
import shutil
from types import SimpleNamespace

import pytest

from services import opensubtitles
from services.opensubtitles import _remux as remux_mod

from _remux_fakes import (
    ORIGINAL_BYTES,
    REMUXED_BYTES,
    AUDIO_ENG,
    VIDEO,
    assert_movie_untouched,
    assert_no_path_leak,
    remux_bench,
    rollback_artifacts,
    tmp_leftovers,
)


@pytest.mark.asyncio
async def test_remove_stream_success_safe_flow(monkeypatch, tmp_path):
    bench = remux_bench(monkeypatch, tmp_path)

    result = await opensubtitles.remove_stream(object(), "item-1", 1)

    assert result == {
        "success": True,
        "removed_stream": 1,
        "stream_type": "audio",
        "language": "eng",
        "rollback_kept": True,
    }
    assert_no_path_leak(result, bench.movie_dir)
    assert bench.state.binaries == ["ffmpeg", "ffprobe"]
    ffmpeg_cmd = bench.state.commands[0]
    assert "-map" in ffmpeg_cmd and "-0:1" in ffmpeg_cmd
    assert ffmpeg_cmd[2] == str(bench.movie_file.resolve())
    # Source replaced atomically with the tmp content, original bytes kept aside.
    assert bench.movie_file.read_bytes() == REMUXED_BYTES
    assert tmp_leftovers(bench.movie_dir) == []
    assert [r.read_bytes() for r in rollback_artifacts(bench.movie_dir)] == [ORIGINAL_BYTES]
    assert len(bench.state.refresh_calls) == 1


@pytest.mark.asyncio
async def test_remove_streams_batch_success_safe_flow(monkeypatch, tmp_path):
    bench = remux_bench(monkeypatch, tmp_path, [
        VIDEO,
        AUDIO_ENG,
        {"Index": 2, "Type": "Audio", "Language": "fre", "IsExternal": False},
        {"Index": 3, "Type": "Subtitle", "Language": "eng", "IsExternal": False},
    ])

    result = await opensubtitles.remove_streams_batch(object(), "item-2", [1, 3])

    assert result == {
        "success": True,
        "removed_count": 2,
        "removed_streams": [1, 3],
        "rollback_kept": True,
    }
    assert_no_path_leak(result, bench.movie_dir)
    assert bench.state.binaries == ["ffmpeg", "ffprobe"]
    # Both indices mapped out of the output
    assert "-0:1" in bench.state.commands[0]
    assert "-0:3" in bench.state.commands[0]
    assert bench.movie_file.read_bytes() == REMUXED_BYTES
    assert tmp_leftovers(bench.movie_dir) == []
    assert [r.read_bytes() for r in rollback_artifacts(bench.movie_dir)] == [ORIGINAL_BYTES]
    assert len(bench.state.refresh_calls) == 1


@pytest.mark.asyncio
async def test_remove_stream_ffmpeg_failure_keeps_source(monkeypatch, tmp_path):
    bench = remux_bench(monkeypatch, tmp_path)
    bench.state.ffmpeg_rc = 1
    bench.state.ffmpeg_writes_output = False
    bench.state.ffmpeg_stderr = b"Conversion failed: codec error\nat line 42"

    result = await opensubtitles.remove_stream(object(), "item-1", 1)

    assert result == {"error": "ffmpeg_failed"}
    assert bench.state.binaries == ["ffmpeg"]
    assert_movie_untouched(bench)


@pytest.mark.asyncio
async def test_remove_stream_ffprobe_failure_keeps_source(monkeypatch, tmp_path):
    bench = remux_bench(monkeypatch, tmp_path)
    bench.state.ffprobe_rc = 1
    bench.state.ffprobe_stderr = b"Invalid data found when processing input"

    result = await opensubtitles.remove_stream(object(), "item-1", 1)

    assert result == {"error": "ffprobe_failed"}
    assert bench.state.binaries == ["ffmpeg", "ffprobe"]
    assert_movie_untouched(bench)


@pytest.mark.asyncio
async def test_remove_stream_backup_failure_aborts_before_ffmpeg(monkeypatch, tmp_path):
    bench = remux_bench(monkeypatch, tmp_path)

    def _raise_copy(src, dst, *args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(shutil, "copy2", _raise_copy)

    result = await opensubtitles.remove_stream(object(), "item-1", 1)

    assert result == {"error": "backup_failed"}
    assert bench.state.commands == []
    assert_movie_untouched(bench)


@pytest.mark.asyncio
async def test_remove_stream_ffmpeg_timeout_keeps_source(monkeypatch, tmp_path):
    bench = remux_bench(monkeypatch, tmp_path)
    bench.state.times_out = "ffmpeg"

    result = await opensubtitles.remove_stream(object(), "item-1", 1)

    assert result == {"error": "ffmpeg_timeout"}
    assert bench.state.binaries == ["ffmpeg"]
    # The timed-out FFmpeg process must have been killed and reaped.
    assert bench.state.procs["ffmpeg"].kill_called is True
    assert bench.state.procs["ffmpeg"].wait_called is True
    assert_movie_untouched(bench)


@pytest.mark.asyncio
async def test_remove_stream_ffprobe_timeout_keeps_source(monkeypatch, tmp_path):
    bench = remux_bench(monkeypatch, tmp_path)
    bench.state.times_out = "ffprobe"

    result = await opensubtitles.remove_stream(object(), "item-1", 1)

    assert result == {"error": "ffprobe_timeout"}
    assert bench.state.binaries == ["ffmpeg", "ffprobe"]
    # ffprobe killed + waited; ffmpeg completed normally so no kill on it.
    assert bench.state.procs["ffprobe"].kill_called is True
    assert bench.state.procs["ffprobe"].wait_called is True
    assert bench.state.procs["ffmpeg"].kill_called is False
    assert_movie_untouched(bench)


@pytest.mark.asyncio
async def test_remove_stream_short_error_response_full_stderr_in_logs(monkeypatch, tmp_path, caplog):
    bench = remux_bench(monkeypatch, tmp_path)
    bench.state.ffmpeg_rc = 1
    bench.state.ffmpeg_writes_output = False
    # Long, multi-line stderr — must be fully logged but only summarised in API response.
    bench.state.ffmpeg_stderr = (
        b"frame=  100 fps= 0 q=-1.0 size=N/A time=00:00:00.00 bitrate=N/A speed=N/A\n"
        b"[matroska @ 0x1] Conversion failed: Invalid argument while remuxing stream 1\n"
        b"signature: deadbeef-cafef00d-1234567890abcdef\n"
    ) * 8

    with caplog.at_level("ERROR", logger="mediakeeper.opensubtitles"):
        result = await opensubtitles.remove_stream(object(), "item-1", 1)

    assert result == {"error": "ffmpeg_failed"}
    joined_logs = "\n".join(rec.getMessage() for rec in caplog.records)
    assert "Conversion failed" in joined_logs
    # The tail (last entries) of the long stderr must be in the logs
    assert "signature: deadbeef-cafef00d-1234567890abcdef" in joined_logs
    assert_movie_untouched(bench)


@pytest.mark.asyncio
async def test_remove_stream_aborts_on_insufficient_disk_space(monkeypatch, tmp_path):
    """The disk-space guard refuses the remux before copying or invoking FFmpeg."""
    bench = remux_bench(monkeypatch, tmp_path)
    monkeypatch.setattr(remux_mod.shutil, "disk_usage", lambda _path: SimpleNamespace(free=128))
    monkeypatch.setattr(shutil, "copy2", lambda *a, **k: pytest.fail("nothing may be copied"))

    result = await opensubtitles.remove_stream(object(), "item-1", 1)

    assert result == {"error": "insufficient_disk_space"}
    assert bench.state.commands == []
    assert_movie_untouched(bench)


@pytest.mark.asyncio
async def test_remove_stream_proceeds_when_disk_space_is_sufficient(monkeypatch, tmp_path):
    """The disk-space guard is non-blocking when free space exceeds the
    estimated requirement (source size * 2 + margin)."""
    bench = remux_bench(monkeypatch, tmp_path)
    monkeypatch.setattr(remux_mod.shutil, "disk_usage", lambda _path: SimpleNamespace(free=1 << 30))

    result = await opensubtitles.remove_stream(object(), "item-1", 1)

    assert result["success"] is True
    assert result["rollback_kept"] is True
    assert bench.movie_file.read_bytes() == REMUXED_BYTES
