"""FFmpeg and ffprobe as child processes: killed on timeout, their errors logged."""
import asyncio
import json
from pathlib import Path

from ._constants import logger

_FFMPEG_TIMEOUT_S = 300
_FFPROBE_TIMEOUT_S = 30


class RemuxError(Exception):
    """A remux that stops, named by the short code the client may see.

    ``regions``: the full language tags it would shorten, when that is all it would lose."""

    def __init__(self, code: str, regions: tuple[str, ...] = ()):
        super().__init__(code)
        self.code = code
        self.regions = regions


async def _run_subprocess(cmd: list[str], timeout: int) -> tuple[int, bytes, bytes]:
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        # Always reap the child: a timed-out FFmpeg/ffprobe must not survive
        # the call. We kill, then wait (best-effort guarded) before re-raising.
        try:
            proc.kill()
        except ProcessLookupError:
            pass
        except Exception as exc:  # noqa: BLE001 -- best-effort, never mask the timeout
            logger.debug("[opensubtitles] proc.kill() failed for %s: %s", cmd[0], exc)
        try:
            await asyncio.wait_for(proc.wait(), timeout=5)
        except (asyncio.TimeoutError, Exception) as exc:  # noqa: BLE001
            logger.debug("[opensubtitles] proc.wait() after kill failed for %s: %s", cmd[0], exc)
        raise

    rc = proc.returncode
    if rc is None:
        # communicate() returned without setting returncode: treat as failure
        # rather than a silent success.
        return 1, stdout or b"", stderr or b""
    return rc, stdout or b"", stderr or b""


async def _run_tool(cmd: list[str], timeout: int) -> bytes:
    """The output of a tool, its last argument being the file it is about."""
    tool = cmd[0]
    try:
        rc, stdout, stderr = await _run_subprocess(cmd, timeout)
    except asyncio.TimeoutError as exc:
        logger.error("[opensubtitles] %s timeout (>%ss) for %s", tool, timeout, cmd[-1])
        raise RemuxError(f"{tool}_timeout") from exc
    if rc != 0:
        logger.error(
            "[opensubtitles] %s failed (rc=%s) for %s\nstderr:\n%s",
            tool, rc, cmd[-1], stderr.decode(errors="replace"),
        )
        raise RemuxError(f"{tool}_failed")
    return stdout


async def copy_without(source: Path, dropped: list[int], output: Path, first_flags: set[str]) -> None:
    """Copy *source* to *output* without the streams numbered *dropped*.

    One command whatever their number: ``-map -0:N`` counts the streams of the
    source, whereas a second command would count those of the file already cut.
    *first_flags* are those of the first stream kept, given back as they are.
    """
    left_out = [arg for index in dropped for arg in ("-map", f"-0:{index}")]
    await _run_tool(
        [
            "ffmpeg", "-i", str(source), "-map", "0", *left_out, "-c", "copy",
            # Without any -disposition, ffmpeg marks a track of each type as the
            # default one: subtitles nobody chose would then show up.
            "-disposition:0", "+".join(sorted(first_flags)) or "0",
            # An MP4 only keeps its Dolby Vision description with this.
            "-strict", "unofficial",
            # A source it can no longer read is otherwise a film that ends there, and a success.
            "-xerror",
            "-y", str(output),
        ],
        _FFMPEG_TIMEOUT_S,
    )


async def probe_streams(path: Path) -> dict:
    """What ffprobe reads of the streams, chapters and length of *path*, a file it can open."""
    stdout = await _run_tool(
        ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", "-show_chapters", str(path)],
        _FFPROBE_TIMEOUT_S,
    )
    try:
        return json.loads(stdout)
    except ValueError as exc:
        logger.error("[opensubtitles] ffprobe answer unreadable for %s", path)
        raise RemuxError("ffprobe_failed") from exc
