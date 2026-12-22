"""Rollback copies of the track removal: how long they live, what the purge may touch."""
import os
import time
from pathlib import Path

import pytest

from services import opensubtitles
from services.opensubtitles import _remux as remux_mod
from services.opensubtitles import rollback_retention

from _remux_fakes import (
    ORIGINAL_BYTES,
    REMUXED_BYTES,
    assert_no_path_leak,
    remux_bench,
    rollback_artifacts,
)

NINETY_DAYS_S = 90 * 24 * 3600


def _aged(path: Path, content: bytes) -> Path:
    """A file last written ninety days ago, three times the retention."""
    path.write_bytes(content)
    long_ago = time.time() - NINETY_DAYS_S
    os.utime(path, (long_ago, long_ago))
    return path


@pytest.mark.asyncio
async def test_remove_stream_purges_old_rollbacks_after_success(monkeypatch, tmp_path):
    """Successful remux opportunistically purges aged rollback siblings.

    An aged rollback in the same directory must be removed; a fresh
    rollback (the one just produced by the current remux) must be kept; an
    unrelated dotfile that happens to look similar must never be touched.
    """
    bench = remux_bench(monkeypatch, tmp_path)
    stale = _aged(bench.movie_dir / ".other.rollback-aaaaaaaaaaaa.mkv", b"stale-rollback")
    # Not a strict rollback artifact: the nonce is too short.
    lookalike = _aged(bench.movie_dir / ".note.rollback-short.txt", b"unrelated")
    sibling = _aged(bench.movie_dir / "other.mkv", b"other-media")

    result = await opensubtitles.remove_stream(object(), "item-1", 1)

    assert result["success"] is True
    assert not stale.exists()
    assert lookalike.exists()
    assert sibling.read_bytes() == b"other-media"
    assert [r.read_bytes() for r in rollback_artifacts(bench.movie_dir)] == [ORIGINAL_BYTES]


def test_purge_rollback_artifacts_removes_only_aged_strict_matches(tmp_path: Path):
    """Direct unit test of the retention helper — no remux flow involved."""
    fresh = tmp_path / ".movie.rollback-1234567890ab.mkv"
    fresh.write_bytes(b"fresh")
    aged = _aged(tmp_path / ".movie.rollback-cafebabecafe.mkv", b"aged")
    # Files that must NEVER be deleted by the helper:
    media = _aged(tmp_path / "movie.mkv", b"media")
    bad_nonce = _aged(tmp_path / ".movie.rollback-not-hex-here.mkv", b"bad")
    backup_zip = _aged(tmp_path / "mediakeeper_backup_20260101_010101.zip", b"app-backup")

    removed = rollback_retention.purge_rollback_artifacts(tmp_path)

    assert removed == 1
    assert not aged.exists()
    assert fresh.exists()
    assert media.exists()
    assert bad_nonce.exists()
    assert backup_zip.exists()


def test_purge_rollback_artifacts_swallows_oserror(monkeypatch, tmp_path: Path):
    """Helper must never raise: an iterdir / unlink failure stays internal."""
    target = _aged(tmp_path / ".movie.rollback-aaaaaaaaaaaa.mkv", b"x")
    real_unlink = Path.unlink

    def _boom(self, *args, **kwargs):
        if self == target:
            raise OSError("simulated permission denied")
        return real_unlink(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", _boom)

    # No exception bubbles up; the file remains because unlink failed.
    assert rollback_retention.purge_rollback_artifacts(tmp_path) == 0
    assert target.exists()


@pytest.mark.asyncio
async def test_remux_rollback_mtime_anchored_to_creation_not_source(monkeypatch, tmp_path):
    """A successful remux of a media file whose mtime is 90 days old must NOT
    produce a rollback that the opportunistic retention sweep then deletes.

    ``shutil.copy2`` preserves the source mtime, so without an explicit touch
    the freshly-created rollback inherits a 90-day-old mtime and gets purged
    immediately by the post-success retention call. The fix refreshes the
    rollback's atime/mtime to "now" right after the copy.

    The same flow must still purge an unrelated rollback that was genuinely
    aged (preexisting in the same directory, mtime older than retention).
    """
    bench = remux_bench(monkeypatch, tmp_path)
    _aged(bench.movie_file, ORIGINAL_BYTES)
    preexisting_old = _aged(bench.movie_dir / ".vintage.rollback-deadbeefdead.mkv", b"vintage-rollback")

    result = await opensubtitles.remove_stream(object(), "item-1", 1)

    assert result["success"] is True
    assert result["rollback_kept"] is True
    assert_no_path_leak(result, bench.movie_dir)
    assert not preexisting_old.exists()
    [rollback] = rollback_artifacts(bench.movie_dir)
    assert rollback.read_bytes() == ORIGINAL_BYTES
    # Anchored to "now", with a generous window for CI clock skew / slow runners.
    assert abs(time.time() - rollback.stat().st_mtime) < 300
    assert bench.movie_file.read_bytes() == REMUXED_BYTES


@pytest.mark.asyncio
async def test_remux_rollback_survives_purge_when_utime_fails(monkeypatch, tmp_path):
    """The current remux's rollback must survive the post-success retention
    sweep even when the ``os.utime`` mtime refresh fails.

    Without the explicit ``exclude_paths`` contract, a 90-day-old source would
    yield a rollback whose mtime ``shutil.copy2`` copied as-is, and the very
    next ``purge_rollback_artifacts`` call (made by the same remux flow)
    would delete it before any operator could use it. The remux flow always
    passes the rollback it just produced — so the safety net does not depend
    on ``os.utime`` succeeding.
    """
    bench = remux_bench(monkeypatch, tmp_path)
    _aged(bench.movie_file, ORIGINAL_BYTES)
    preexisting_old = _aged(bench.movie_dir / ".vintage.rollback-deadbeefdead.mkv", b"vintage-rollback")

    # Fail at the ``asyncio.to_thread`` boundary instead of patching
    # ``os.utime`` globally: ``shutil.copy2`` calls it too, and that copy must
    # remain real for this test to exercise the intended fallback.
    real_to_thread = remux_mod.asyncio.to_thread

    async def _to_thread_with_utime_failure(func, *args, **kwargs):
        if func is remux_mod.os.utime and Path(args[0]).name.startswith(".movie.rollback-"):
            raise OSError("simulated utime failure")
        return await real_to_thread(func, *args, **kwargs)

    monkeypatch.setattr(remux_mod.asyncio, "to_thread", _to_thread_with_utime_failure)

    result = await opensubtitles.remove_stream(object(), "item-1", 1)

    assert result["success"] is True
    assert result["rollback_kept"] is True
    assert_no_path_leak(result, bench.movie_dir)
    [rollback] = rollback_artifacts(bench.movie_dir)
    assert rollback.read_bytes() == ORIGINAL_BYTES
    # The touch failed, so its mtime is still the source's: only the exclusion
    # kept it on disk.
    assert time.time() - rollback.stat().st_mtime > NINETY_DAYS_S - 3600
    assert not preexisting_old.exists()
    assert bench.movie_file.read_bytes() == REMUXED_BYTES


def test_purge_rollback_artifacts_honours_exclude_paths(tmp_path: Path):
    """An aged rollback that would normally be purged stays on disk when its
    path is listed in the exclusion set, while peer aged rollbacks are still
    cleaned up. Comparison must be done on resolved paths so callers can pass
    any equivalent form (relative, with ``.`` segments, etc.)."""
    aged = _aged(tmp_path / ".movie.rollback-1234567890ab.mkv", b"aged")
    protected = _aged(tmp_path / ".movie.rollback-cafebabecafe.mkv", b"protected")
    # A non-canonical form (extra ``.`` segment), not the raw string.
    weird_form = tmp_path / "." / protected.name

    removed = rollback_retention.purge_rollback_artifacts(tmp_path, exclude_paths={weird_form})

    assert removed == 1
    assert not aged.exists()
    assert protected.read_bytes() == b"protected"
