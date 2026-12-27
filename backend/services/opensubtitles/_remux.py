"""The safe remux: tracks leave a file only if it still is the one that was shown.

Kept private (leading underscore) and separated from the public orchestration
layer in :mod:`services.opensubtitles.remove`; the child processes live in
:mod:`._ffmpeg` and the comparison of tracks in :mod:`._tracks`.
"""
import asyncio
import os
import shutil
import uuid
from pathlib import Path

from constants.subtitle_errors import LOCAL_FILE_NOT_FOUND
from services.media_manager._claims import claim, in_use

from ._constants import logger
from ._ffmpeg import RemuxError, copy_without, probe_streams
from ._matroska import lost_by_ffmpeg
from ._tracks import find_moved_track, flags_of, what_else_changed
from .rollback_retention import purge_rollback_artifacts

# Free space margin requested on top of "source size * 2" before starting
# a remux. The factor 2 covers the rollback copy + the FFmpeg tmp output
# living alongside the source on the same filesystem; the margin absorbs
# small container overhead and FFmpeg muxer growth.
_REMUX_DISK_MARGIN_BYTES = 64 * 1024 * 1024


def _cleanup_path(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except Exception as exc:  # noqa: BLE001 -- best-effort cleanup, never block the caller
        logger.debug("[opensubtitles] Cleanup failed for %s: %s", path, exc)


def _check_remux_disk_space(source: Path) -> str | None:
    """Refuse the remux up-front if the filesystem clearly cannot host the
    rollback copy + the FFmpeg tmp output beside the source.

    Returns ``None`` when there is enough free space (or when the check itself
    cannot run, in which case we fall back to letting FFmpeg fail loudly later
    rather than block a legitimate operation on an unusual filesystem).
    Returns the short error code ``insufficient_disk_space`` when free space is
    measured and known to be too low.
    """
    try:
        size = source.stat().st_size
        usage = shutil.disk_usage(str(source.parent))
    except OSError as exc:
        logger.debug(
            "[opensubtitles] Disk usage check skipped for %s: %s",
            source.parent, exc,
        )
        return None
    required = size * 2 + _REMUX_DISK_MARGIN_BYTES
    if usage.free < required:
        logger.error(
            "[opensubtitles] Insufficient disk space for remux: free=%s required=%s source_size=%s",
            usage.free, required, size,
        )
        return "insufficient_disk_space"
    return None


def _version(source: Path) -> tuple[int, int, int] | None:
    """What tells one version of a file from the next, ``None`` once it is gone."""
    try:
        info = source.stat()
    except OSError:
        return None
    return info.st_ino, info.st_size, info.st_mtime_ns


async def _copy_aside(source: Path, rollback_path: Path) -> None:
    """Copy *source* before FFmpeg runs: without it, nothing is attempted."""
    try:
        await asyncio.to_thread(shutil.copy2, str(source), str(rollback_path))
    except Exception as exc:
        logger.error("[opensubtitles] Rollback copy failed for %s: %s", source, exc)
        raise RemuxError("backup_failed") from exc

    # ``shutil.copy2`` preserves the source mtime, which would lie about when
    # the rollback was actually produced. The retention purge buckets rollbacks
    # by mtime, so an old media file would otherwise yield a "born aged"
    # rollback that the next opportunistic sweep deletes immediately. Reset
    # the rollback's atime/mtime to "now" so retention is anchored to the
    # rollback creation, not to the source's last write.
    try:
        await asyncio.to_thread(os.utime, str(rollback_path), None)
    except OSError as exc:
        # Best-effort: failing to touch the timestamps does not invalidate the
        # rollback bytes. The retention helper will then fall back to whatever
        # the filesystem reports.
        logger.debug(
            "[opensubtitles] Failed to refresh rollback mtime for %s: %s",
            rollback_path, exc,
        )


async def _purge_old_rollbacks(rollback_path: Path) -> None:
    """Opportunistic, best-effort retention purge of the rollbacks beside this one.

    Defence in depth: the rollback just produced is excluded even if the
    earlier ``os.utime`` succeeded. ``shutil.copy2`` preserved the source
    mtime, and the touch may silently fail on some filesystems (FAT, RO
    mount, restrictive SMB): the safety net promised to the caller must not
    depend on it.
    """
    try:
        await asyncio.to_thread(
            purge_rollback_artifacts, rollback_path.parent, exclude_paths={rollback_path},
        )
    except Exception as exc:  # noqa: BLE001 -- purge must never fail the remux
        logger.debug(
            "[opensubtitles] Rollback retention purge skipped for %s: %s",
            rollback_path.parent, exc,
        )


async def _safe_remux(
    source: Path, streams: list[dict], file_size: int, *, accept_region_loss: bool = False,
) -> tuple[RemuxError | None, Path | None]:
    """Take *streams* out of *source*, or leave it exactly as it was.

    ``streams`` are the tracks as the screen showed them (``index``, ``type``,
    ``language``, ``title``) and ``file_size`` the size the file had then.
    ``accept_region_loss``: the administrator was told that « fr-CA » becomes « fre ».

    Returns a ``(error, rollback_path)`` tuple. On success ``error`` is ``None``
    and ``rollback_path`` points at the copy of the original, kept beside it.
    On failure ``error`` bears a short technical code and nothing is left behind.
    """
    # Another removal, a move, a rename or a deletion works on this file or its folder.
    if in_use(source):
        return RemuxError("file_busy"), None
    with claim(source):
        try:
            return None, await _remux(source, streams, file_size, accept_region_loss=accept_region_loss)
        except RemuxError as exc:
            return exc, None
        except Exception:  # noqa: BLE001 -- last resort, the source was not replaced
            logger.exception("[opensubtitles] Remux unexpected error for %s", source)
            return RemuxError("remux_error"), None


async def _remux(source: Path, streams: list[dict], file_size: int, *, accept_region_loss: bool) -> Path:
    version = _version(source)
    if version is None:
        raise RemuxError(LOCAL_FILE_NOT_FOUND)
    _, size, _ = version
    # Numbers read on another version of the file may now be those of other tracks.
    if size != file_size:
        logger.warning("[opensubtitles] Not the size shown, nothing removed from %s", source)
        raise RemuxError("file_changed")
    disk_error = _check_remux_disk_space(source)
    if disk_error is not None:
        raise RemuxError(disk_error)

    before = await probe_streams(source)
    moved = find_moved_track(streams, before)
    if moved is not None:
        logger.warning("[opensubtitles] Track %s is not the one shown in %s", moved["index"], source)
        raise RemuxError("stream_changed")
    dropped = sorted({track["index"] for track in streams})
    lost = await asyncio.to_thread(lost_by_ffmpeg, source, before, dropped)
    if lost is not None and not (lost.regions and accept_region_loss):
        logger.warning("[opensubtitles] ffmpeg would lose %s, nothing removed from %s", lost.what, source)
        raise RemuxError("remux_region_lost" if lost.regions else "remux_incomplete", lost.regions)
    first_kept = next((s for s in before.get("streams", []) if s.get("index") not in dropped), {})

    # Same directory → same filesystem, so that the replacement is atomic.
    nonce = uuid.uuid4().hex[:12]
    tmp_path = source.parent / f".{source.stem}.remux-{nonce}{source.suffix}"
    rollback_path = source.parent / f".{source.stem}.rollback-{nonce}{source.suffix}"
    replaced = False
    try:
        await _copy_aside(source, rollback_path)
        await copy_without(source, dropped, tmp_path, flags_of(first_kept))
        changed = what_else_changed(before, await probe_streams(tmp_path), dropped)
        if changed is not None:
            logger.error("[opensubtitles] The remux also changed %s, left as it was: %s", changed, source)
            raise RemuxError("remux_incomplete")
        # No await from here to the replacement: a file that took this place
        # meanwhile (new version, move) must not be overwritten.
        if _version(source) != version:
            logger.warning("[opensubtitles] Changed during the remux, left as it is: %s", source)
            raise RemuxError("file_changed")
        try:
            os.replace(tmp_path, source)
        except OSError as exc:
            logger.error("[opensubtitles] os.replace failed for %s: %s", source, exc)
            raise RemuxError("replace_failed") from exc
        replaced = True
    finally:
        _cleanup_path(tmp_path)
        # The source was not replaced: its copy would only waste disk.
        if not replaced:
            _cleanup_path(rollback_path)

    logger.info("[opensubtitles] Rollback artifact kept for %s at %s", source, rollback_path)
    await _purge_old_rollbacks(rollback_path)
    return rollback_path
