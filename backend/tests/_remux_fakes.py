"""A movie in a media folder, its media server, and fake ffmpeg / ffprobe."""
from __future__ import annotations

import asyncio
import os
import time
from pathlib import Path
from types import SimpleNamespace

from _subtitle_fakes import _FakeProc, _FakeResponse

from services.opensubtitles import remove as remove_mod

ORIGINAL_BYTES = b"original-bytes"
REMUXED_BYTES = b"fake-remuxed-bytes"

VIDEO = {"Index": 0, "Type": "Video"}
AUDIO_ENG = {"Index": 1, "Type": "Audio", "Language": "eng", "IsExternal": False}


class _TrackingFakeProc(_FakeProc):
    """FakeProc with kill()/wait() instrumentation for timeout tests."""

    kill_called = False
    wait_called = False

    def kill(self) -> None:
        self.kill_called = True

    async def wait(self) -> int:
        self.wait_called = True
        return self.returncode


class RemuxState:
    def __init__(self) -> None:
        self.commands: list[list[str]] = []
        self.ffmpeg_rc: int = 0
        self.ffmpeg_stderr: bytes = b""
        self.ffmpeg_writes_output: bool = True
        self.ffprobe_rc: int = 0
        self.ffprobe_stderr: bytes = b""
        # The program whose next call times out ("ffmpeg" / "ffprobe").
        self.times_out: str | None = None
        self.refresh_calls: list[str] = []
        self.procs: dict[str, _TrackingFakeProc] = {}

    @property
    def binaries(self) -> list[str]:
        return [cmd[0] for cmd in self.commands]


def _write_remuxed(output: str) -> None:
    Path(output).write_bytes(REMUXED_BYTES)


def install_subprocess_fakes(monkeypatch, state: RemuxState) -> None:
    async def fake_create_subprocess_exec(*cmd, **kwargs):
        state.commands.append(list(cmd))
        binary = cmd[0]
        if binary == "ffmpeg":
            if state.ffmpeg_writes_output and state.times_out != "ffmpeg":
                _write_remuxed(cmd[-1])
            proc = _TrackingFakeProc(stderr=state.ffmpeg_stderr, returncode=state.ffmpeg_rc)
        else:
            proc = _TrackingFakeProc(stderr=state.ffprobe_stderr, returncode=state.ffprobe_rc)
        state.procs[binary] = proc
        return proc

    real_wait_for = asyncio.wait_for

    async def fake_wait_for(coro, timeout):
        # Fires once, so the wait() that follows the kill() completes normally.
        if state.commands and state.commands[-1][0] == state.times_out:
            state.times_out = None
            coro.close()
            raise asyncio.TimeoutError()
        return await real_wait_for(coro, timeout)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_create_subprocess_exec)
    monkeypatch.setattr(asyncio, "wait_for", fake_wait_for)


def wait_for_readers(monkeypatch) -> None:
    """Windows refuses to replace a file another program is reading (an indexer,
    an antivirus): on a busy machine that lasts an instant, so try again."""
    real_replace = os.replace

    def patient_replace(src, dst, **kwargs):
        deadline = time.monotonic() + 5
        while True:
            try:
                return real_replace(src, dst, **kwargs)
            except PermissionError:
                if time.monotonic() > deadline:
                    raise
                time.sleep(0.02)

    monkeypatch.setattr(os, "replace", patient_replace)


def remux_bench(monkeypatch, tmp_path: Path, media_streams: list[dict] | None = None) -> SimpleNamespace:
    """One movie known to the media server, with everything the remux needs faked."""
    media_root = tmp_path / "local-media"
    movie_dir = media_root / "Films"
    movie_dir.mkdir(parents=True)
    movie_file = movie_dir / "movie.mkv"
    movie_file.write_bytes(ORIGINAL_BYTES)
    state = RemuxState()

    async def fake_cfg(_db):
        return ("http://emby.test", "token")

    async def fake_get_categories(_db):
        return [{"key": "films", "label": "Films", "path": str(media_root)}]

    class FakeClient:
        async def get(self, url, params=None, headers=None, timeout=None):
            return _FakeResponse(200, {
                "MediaSources": [{
                    "Path": "/media/Films/movie.mkv",
                    "MediaStreams": media_streams or [VIDEO, AUDIO_ENG],
                }],
            })

        async def post(self, url, headers=None, timeout=None):
            state.refresh_calls.append(url)
            return _FakeResponse(204, {})

    monkeypatch.delenv("MEDIAKEEPER_PATH_ROOTS", raising=False)
    monkeypatch.setattr("services.emby._get_emby_config", fake_cfg)
    monkeypatch.setattr("services.media_manager.get_categories", fake_get_categories)
    monkeypatch.setattr(remove_mod, "get_internal_client", lambda: FakeClient())
    install_subprocess_fakes(monkeypatch, state)
    wait_for_readers(monkeypatch)
    return SimpleNamespace(state=state, movie_file=movie_file, movie_dir=movie_dir)


def tmp_leftovers(movie_dir: Path) -> list[Path]:
    return [c for c in movie_dir.iterdir() if c.name.startswith(".movie.remux-")]


def rollback_artifacts(movie_dir: Path) -> list[Path]:
    return [c for c in movie_dir.iterdir() if c.name.startswith(".movie.rollback-")]


def assert_movie_untouched(bench: SimpleNamespace) -> None:
    """The source is intact, nothing is left beside it, the media server was not called."""
    assert bench.movie_file.read_bytes() == ORIGINAL_BYTES
    assert tmp_leftovers(bench.movie_dir) == []
    assert rollback_artifacts(bench.movie_dir) == []
    assert bench.state.refresh_calls == []


def assert_no_path_leak(result: dict, movie_dir: Path) -> None:
    """An API answer never carries the server-side location of the rollback."""
    for value in result.values():
        if isinstance(value, str):
            assert "rollback-" not in value
            assert str(movie_dir) not in value
