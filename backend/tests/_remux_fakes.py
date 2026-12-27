"""A movie in a media folder, its media server, and fake ffmpeg / ffprobe.

The movie is a text file, one track per line (``audio eng Commentary``), that the
fakes read and write as the real tools do a container: what is left on the disk
says which tracks were removed.
"""
from __future__ import annotations

import asyncio
import json
import os
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

from _subtitle_fakes import _FakeProc, _FakeResponse

from services import opensubtitles
from services.opensubtitles import existing, paths, remove

TRACKS = ["video", "audio eng", "audio ger", "audio fre", "subtitle eng", "subtitle fre Full"]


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
        # What happens to the disk while ffmpeg works.
        self.during_ffmpeg = lambda: None
        # What ffprobe adds to its answer: called with it, and whether ffmpeg wrote the file.
        self.also_probed = lambda answer, remuxed: None
        self.ffprobe_rc: int = 0
        self.ffprobe_stderr: bytes = b""
        # The program whose next call times out ("ffmpeg" / "ffprobe").
        self.times_out: str | None = None
        self.refresh_calls: list[str] = []
        self.procs: dict[str, _TrackingFakeProc] = {}

    @property
    def binaries(self) -> list[str]:
        return [cmd[0] for cmd in self.commands]


def read_tracks(path: Path) -> list[str]:
    return path.read_text(errors="replace").split("\n")


def _write_tracks(path: Path, tracks: list[str]) -> None:
    path.write_text("\n".join(tracks), newline="\n")


def _remux(source: str, dropped: set[int], output: str) -> None:
    """``-map 0`` keeps every track, ``-map -0:N`` leaves out the N-th of the source."""
    _write_tracks(Path(output), [t for i, t in enumerate(read_tracks(Path(source))) if i not in dropped])


def _probe(path: str) -> dict:
    streams = []
    for index, track in enumerate(read_tracks(Path(path))):
        codec_type, language, title = (*track.split(" ", 2), "", "")[:3]
        tags = {key: value for key, value in (("language", language), ("title", title)) if value}
        streams.append({"index": index, "codec_type": codec_type, "tags": tags})
    return {"streams": streams, "chapters": []}


def install_subprocess_fakes(monkeypatch, state: RemuxState) -> None:
    async def fake_create_subprocess_exec(*cmd, **kwargs):
        state.commands.append(list(cmd))
        binary = cmd[0]
        if binary == "ffmpeg":
            if state.ffmpeg_rc == 0 and state.times_out != "ffmpeg":
                _remux(cmd[2], {int(arg[3:]) for arg in cmd if arg.startswith("-0:")}, cmd[-1])
            state.during_ffmpeg()
            proc = _TrackingFakeProc(stderr=state.ffmpeg_stderr, returncode=state.ffmpeg_rc)
        else:
            answer = _probe(cmd[-1])
            state.also_probed(answer, ".remux-" in cmd[-1])
            proc = _TrackingFakeProc(
                stdout=json.dumps(answer).encode(), stderr=state.ffprobe_stderr, returncode=state.ffprobe_rc,
            )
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


def shown(*indices: int, tracks: list[str] | None = None) -> list[dict]:
    """These tracks as a screen that read the file sends them back."""
    listed = []
    for index in indices:
        codec_type, language, title = (*(tracks or TRACKS)[index].split(" ", 2), "", "")[:3]
        listed.append({"index": index, "type": codec_type, "language": language or "?", "title": title})
    return listed


class RemuxBench(SimpleNamespace):
    """One movie known to the media server, with everything the remux needs faked."""

    state: RemuxState
    movie: Path
    size: int
    source: dict  # what the media server says of the movie

    async def remove(self, *indices: int, **kwargs) -> dict:
        """Ask for these tracks of the movie, as listed before anything happened to it."""
        return await opensubtitles.remove_streams(
            AsyncMock(), "item-1", kwargs.get("streams") or shown(*indices), kwargs.get("size", self.size),
            accept_region_loss=kwargs.get("accept_region_loss", False),
        )

    def read_again(self) -> None:
        """The media server reads the movie as it is now: it keeps saying its old size until then."""
        self.source["Size"] = self.movie.stat().st_size

    @property
    def rollbacks(self) -> list[Path]:
        return [c for c in self.movie.parent.iterdir() if c.name.startswith(".movie.rollback-")]

    def assert_only(self, content: list[str]) -> None:
        """The movie holds these tracks, nothing is left beside it, no refresh was asked."""
        assert {c.name: read_tracks(c) for c in self.movie.parent.iterdir()} == {"movie.mkv": content}
        assert self.state.refresh_calls == []


def serve_movie(monkeypatch, media_root: Path, movie: Path, refresh_calls: list[str]) -> dict:
    """A media server that knows one movie, by a path of its own and the size it has now."""
    source = {"Path": f"/media/{movie.relative_to(media_root).as_posix()}", "Size": movie.stat().st_size}

    async def fake_cfg(_db):
        return ("http://emby.test", "token")

    async def fake_get_categories(_db):
        return [{"key": "films", "label": "Films", "path": str(media_root)}]

    class FakeClient:
        async def get(self, url, params=None, headers=None, timeout=None):
            return _FakeResponse(200, {"MediaSources": [source]})

        async def post(self, url, headers=None, timeout=None):
            refresh_calls.append(url)
            return _FakeResponse(204, {})

    monkeypatch.delenv("MEDIAKEEPER_PATH_ROOTS", raising=False)
    monkeypatch.setattr("services.emby._get_emby_config", fake_cfg)
    monkeypatch.setattr("services.media_manager.get_categories", fake_get_categories)
    monkeypatch.setattr(paths, "_rewritten", {})
    for module in (existing, remove):
        monkeypatch.setattr(module, "get_internal_client", lambda: FakeClient())
    return source


def remux_bench(monkeypatch, tmp_path: Path) -> RemuxBench:
    media_root = tmp_path / "local-media"
    movie = media_root / "Films" / "movie.mkv"
    movie.parent.mkdir(parents=True)
    _write_tracks(movie, TRACKS)
    state = RemuxState()
    source = serve_movie(monkeypatch, media_root, movie, state.refresh_calls)
    install_subprocess_fakes(monkeypatch, state)
    wait_for_readers(monkeypatch)
    return RemuxBench(state=state, movie=movie, size=movie.stat().st_size, source=source)
