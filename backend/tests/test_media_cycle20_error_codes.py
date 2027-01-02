"""Guard tests pinning the short error code contract on media services.

Cycle 20 replaced nine sites in ``services/tmdb.py``,
``services/media_manager/files.py``, ``api/media/_metadata.py`` and
``api/media/_browse.py`` that previously embedded either ``str(exc)``,
ffprobe stderr or raw filesystem paths into the API response. Without
these tests a future refactor could silently regress to leaking those
details and CodeQL ``py/stack-trace-exposure`` would only catch it via
the nightly scan, not at PR time.

Each test forces the failure path on a specific function (mocking the
external dependency that would normally raise or produce the leak) and
asserts:

1. the returned ``error`` field is the short code,
2. no fragment of the synthetic ``_LEAK_MARKER`` ends up in the response
   payload.
"""
from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


_LEAK_MARKER = "/secret/path"


# services/tmdb.py


@pytest.fixture
def _tmdb_key(monkeypatch):
    import services.tmdb as tmdb_service

    monkeypatch.setenv("TMDB_API_KEY", "test-key")
    tmdb_service.invalidate_tmdb_key_cache()
    yield
    tmdb_service.invalidate_tmdb_key_cache()


@pytest.mark.asyncio
async def test_search_tmdb_returns_short_code_on_exception(_tmdb_key):
    import services.tmdb as tmdb_service

    fake_client = AsyncMock()
    fake_client.get = AsyncMock(side_effect=RuntimeError(f"{_LEAK_MARKER} boom"))
    with patch("services.tmdb.get_external_client", return_value=fake_client):
        result = await tmdb_service._search_tmdb("movie", "x")

    assert result == {"error": "tmdb_search_failed"}
    assert _LEAK_MARKER not in str(result)


@pytest.mark.asyncio
async def test_get_tv_seasons_returns_short_code_on_exception(_tmdb_key):
    import services.tmdb as tmdb_service

    fake_client = AsyncMock()
    fake_client.get = AsyncMock(side_effect=RuntimeError(f"{_LEAK_MARKER} boom"))
    with patch("services.tmdb.get_external_client", return_value=fake_client):
        result = await tmdb_service.get_tv_seasons(1)

    assert result == {"error": "tmdb_seasons_failed"}
    assert _LEAK_MARKER not in str(result)


@pytest.mark.asyncio
async def test_get_season_episodes_returns_short_code_on_exception(_tmdb_key):
    import services.tmdb as tmdb_service

    fake_client = AsyncMock()
    fake_client.get = AsyncMock(side_effect=RuntimeError(f"{_LEAK_MARKER} boom"))
    with patch("services.tmdb.get_external_client", return_value=fake_client):
        result = await tmdb_service.get_season_episodes(1, 1)

    assert result == {"error": "tmdb_episodes_failed"}
    assert _LEAK_MARKER not in str(result)


@pytest.mark.asyncio
async def test_get_media_detail_returns_short_code_on_exception(_tmdb_key):
    import services.tmdb as tmdb_service

    fake_client = AsyncMock()
    fake_client.get = AsyncMock(side_effect=RuntimeError(f"{_LEAK_MARKER} boom"))
    with patch("services.tmdb.get_external_client", return_value=fake_client):
        result = await tmdb_service.get_media_detail("movie", 1)

    assert result == {"error": "tmdb_detail_failed"}
    assert _LEAK_MARKER not in str(result)


# services/media_manager/files.py


@pytest.mark.asyncio
async def test_list_files_unknown_folder_returns_short_code():
    from services.media_manager.files import list_files

    result = await list_files("nonexistent_folder_xyz")

    assert result == {"error": "unknown_folder"}


@pytest.mark.asyncio
async def test_list_files_permission_denied_returns_short_code(monkeypatch, tmp_path):
    from services.media_manager import files as files_module

    media_dir = tmp_path / "movies"
    media_dir.mkdir()

    monkeypatch.setattr(files_module, "MEDIA_FOLDERS", {"movies": str(media_dir)})
    # Bypass the path-confinement sanitiser since tmp_path lives outside
    # the real configured media roots — return the resolved Path directly.
    monkeypatch.setattr(
        files_module, "_ensure_within_media_roots",
        lambda _candidate: media_dir,
    )

    def _raise_permission(self, *args, **kwargs):
        raise PermissionError(f"{_LEAK_MARKER} permission boom")

    monkeypatch.setattr(Path, "iterdir", _raise_permission)

    result = await files_module.list_files("movies")

    assert result == {"error": "permission_denied"}
    assert _LEAK_MARKER not in str(result)


@pytest.mark.asyncio
async def test_list_files_generic_failure_returns_short_code(monkeypatch, tmp_path):
    from services.media_manager import files as files_module

    media_dir = tmp_path / "movies"
    media_dir.mkdir()

    monkeypatch.setattr(files_module, "MEDIA_FOLDERS", {"movies": str(media_dir)})
    monkeypatch.setattr(
        files_module, "_ensure_within_media_roots",
        lambda _candidate: media_dir,
    )

    def _raise_generic(self, *args, **kwargs):
        raise RuntimeError(f"{_LEAK_MARKER} generic boom")

    monkeypatch.setattr(Path, "iterdir", _raise_generic)

    result = await files_module.list_files("movies")

    assert result == {"error": "list_failed"}
    assert _LEAK_MARKER not in str(result)


# api/media/_metadata.py — _run_ffprobe


class _FakeProc:
    """Minimal stand-in for asyncio.subprocess.Process."""

    def __init__(self, stdout: bytes, stderr: bytes, returncode: int = 0):
        self._stdout = stdout
        self._stderr = stderr
        self.returncode = returncode

    async def communicate(self):
        return self._stdout, self._stderr


@pytest.mark.asyncio
async def test_run_ffprobe_empty_output_returns_short_code(monkeypatch):
    from api.media import _metadata

    async def _fake_create(*_args, **_kwargs):
        return _FakeProc(stdout=b"", stderr=f"{_LEAK_MARKER} ffprobe boom".encode())

    monkeypatch.setattr(asyncio, "create_subprocess_exec", _fake_create)

    data, err = await _metadata._run_ffprobe("/fake/path.mkv")

    assert data is None
    assert err == "ffprobe_empty_output"
    assert _LEAK_MARKER not in str((data, err))


@pytest.mark.asyncio
async def test_run_ffprobe_timeout_returns_short_code(monkeypatch):
    from api.media import _metadata

    class _Stuck(_FakeProc):
        is_killed = False

        async def communicate(self):
            await asyncio.sleep(30)

        def kill(self):
            self.is_killed = True

        async def wait(self):
            return 0

    stuck = _Stuck(b"", b"")

    async def _fake_create(*_args, **_kwargs):
        return stuck

    monkeypatch.setattr(asyncio, "create_subprocess_exec", _fake_create)
    monkeypatch.setattr(_metadata, "_FFPROBE_TIMEOUT_S", 0.01)

    data, err = await _metadata._run_ffprobe("/fake/path.mkv")

    assert data is None
    assert err == "ffprobe_timeout"
    # Left alone, it would go on until the disk answers, one more at each click.
    assert stuck.is_killed


@pytest.mark.asyncio
async def test_run_ffprobe_refused_file_is_not_an_empty_one(monkeypatch):
    """Of a file it cannot read, ffprobe prints "{}" all the same: its exit code tells."""
    from api.media import _metadata

    async def _fake_create(*_args, **_kwargs):
        return _FakeProc(stdout=b"{}", stderr=b"", returncode=1)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", _fake_create)

    assert await _metadata._run_ffprobe("/fake/path.mkv") == (None, "ffprobe_failed")


@pytest.mark.asyncio
async def test_run_ffprobe_json_parse_returns_short_code(monkeypatch):
    from api.media import _metadata

    async def _fake_create(*_args, **_kwargs):
        return _FakeProc(stdout=b"not valid json", stderr=b"")

    monkeypatch.setattr(asyncio, "create_subprocess_exec", _fake_create)

    data, err = await _metadata._run_ffprobe("/fake/path.mkv")

    assert data is None
    assert err == "ffprobe_json_parse_failed"


@pytest.mark.asyncio
async def test_run_ffprobe_generic_failure_returns_short_code(monkeypatch):
    from api.media import _metadata

    async def _raise_generic(*_args, **_kwargs):
        raise RuntimeError(f"{_LEAK_MARKER} create boom")

    monkeypatch.setattr(asyncio, "create_subprocess_exec", _raise_generic)

    data, err = await _metadata._run_ffprobe("/fake/path.mkv")

    assert data is None
    assert err == "ffprobe_failed"
    assert _LEAK_MARKER not in str((data, err))


# api/media/_browse.py — get_rootpath


@pytest.mark.asyncio
async def test_get_rootpath_unknown_category_returns_short_code():
    from api.media._browse import get_rootpath

    fake_user = MagicMock()
    result = await get_rootpath("nonexistent_xyz", _=fake_user)

    assert result == {"error": "unknown_category"}


# api/media/_metadata.py — get_file_metadata


@pytest.mark.asyncio
async def test_get_file_metadata_path_not_allowed_returns_short_code(monkeypatch):
    from api.media import _metadata

    # Force the sanitiser to refuse the path so we hit the path_not_allowed branch.
    monkeypatch.setattr(_metadata, "_ensure_within_media_roots", lambda _path: None)

    fake_user = MagicMock()
    leaky_path = f"{_LEAK_MARKER}/movie.mkv"
    result = await _metadata.get_file_metadata(leaky_path, _=fake_user)

    assert result == {"error": "path_not_allowed"}
    assert _LEAK_MARKER not in str(result)


# Anti-regression path-injection guards (cycle 20.b)


@pytest.mark.asyncio
async def test_list_files_path_traversal_subpath_rejected(monkeypatch, tmp_path):
    """Subpath with `../` traversal escaping the media root must be refused."""
    from services.media_manager import _paths as paths_module
    from services.media_manager import files as files_module

    media_dir = tmp_path / "movies"
    media_dir.mkdir()
    fake_folders = {"movies": str(media_dir)}
    # The sanitiser reads MEDIA_FOLDERS from the _paths module via _media_roots(),
    # so both bindings must be patched for the helper to see the tmp root.
    monkeypatch.setattr(files_module, "MEDIA_FOLDERS", fake_folders)
    monkeypatch.setattr(paths_module, "MEDIA_FOLDERS", fake_folders)

    result = await files_module.list_files("movies", subpath="../../../etc/passwd")

    assert result == {"error": "path_not_allowed"}


@pytest.mark.asyncio
async def test_get_file_metadata_absolute_path_outside_roots_rejected(monkeypatch, tmp_path):
    """Absolute path outside configured media roots must be refused."""
    from api.media import _metadata
    from services.media_manager import _paths as paths_module

    media_dir = tmp_path / "movies"
    media_dir.mkdir()
    monkeypatch.setattr(paths_module, "MEDIA_FOLDERS", {"movies": str(media_dir)})

    fake_user = MagicMock()
    # /etc/passwd resolves outside the tmp_path media root → the realpath
    # barrier guard rejects → helper returns None → route returns path_not_allowed.
    result = await _metadata.get_file_metadata("/etc/passwd", _=fake_user)

    assert result == {"error": "path_not_allowed"}


@pytest.mark.asyncio
async def test_get_file_metadata_path_traversal_rejected(monkeypatch, tmp_path):
    """Traversal sequence inside an otherwise-rooted path must be refused after resolution."""
    from api.media import _metadata
    from services.media_manager import _paths as paths_module

    media_dir = tmp_path / "movies"
    media_dir.mkdir()
    monkeypatch.setattr(paths_module, "MEDIA_FOLDERS", {"movies": str(media_dir)})

    fake_user = MagicMock()
    traversal_path = str(media_dir / ".." / ".." / ".." / "etc" / "passwd")
    result = await _metadata.get_file_metadata(traversal_path, _=fake_user)

    assert result == {"error": "path_not_allowed"}
